package main

// main.go — The Gate
//
// The Gate is the entry point for every single request that enters Hermes.
// It is an HTTP proxy — applications send requests to Hermes instead of
// directly to the LLM API. Hermes optimizes and forwards.
//
// Request lifecycle inside the Gate:
// 1. Receive incoming request, parse JSON
// 2. Create HRO, extract PromptZones
// 3. Check L0 exact cache (Redis) — return immediately on hit
// 4. Check L1 fingerprint cache (Redis) — return immediately on hit
// 5. On miss: assign latency budget, forward HRO to Python pipeline
// 6. Python pipeline returns completed HRO with response
// 7. Write response to L0 and L1 cache for future requests
// 8. Return response to application
//
// The Gate never calls the LLM API directly.
// The Python pipeline handles everything after L1 miss.
//
// Why Go for the Gate and not Python?
// The Gate runs on every request — including the ~50% that hit L0/L1 cache.
// For those requests, the Gate must complete in under 2ms.
// Go compiles to native machine code with no interpreter overhead.
// Python's GIL and interpreter cannot reliably guarantee sub-2ms latency.
// The Gate is the hot path. Hot paths need compiled languages.

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"time"

        "github.com/joho/godotenv"
)

type Config struct {
        GatePort        string // Port this Gate listens on
        RedisAddr       string // Redis connection address
        PipelineURL     string // URL of the Python pipeline service
        DefaultBudgetMs int    // Default latency budget in milliseconds
}

func loadConfig() Config {
	return Config{
		GatePort:        getEnv("GATE_PORT", "8080"),
		RedisAddr:       getEnv("REDIS_ADDR", "localhost:6379"),
		PipelineURL:     getEnv("PIPELINE_URL", "http://localhost:8000"),
		DefaultBudgetMs: 800,
	}
}

func getEnv(key, defaultVal string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return defaultVal
}

// Gate holds the dependencies the HTTP handlers need.
// This pattern — putting dependencies in a struct and attaching
// handlers as methods — is idiomatic Go. It avoids global variables
// and makes the code testable (you can inject mock dependencies in tests).

type Gate struct {
	config Config
	cache  *CacheClient
}

func NewGate(config Config, cache *CacheClient) *Gate {
	return &Gate{
		config: config,
		cache:  cache,
	}
}

// --- HTTP Handlers ---

// HandleChat is the main handler. Every request from the application
// hits this endpoint. It implements the full L0 → L1 → Pipeline flow.

func (g *Gate) HandleChat(w http.ResponseWriter, r *http.Request) {
	startTime := time.Now()

	// Only accept POST requests
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	// Parse the incoming request body
	body, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, "failed to read request body", http.StatusBadRequest)
		return
	}
	defer r.Body.Close()

	var req IncomingRequest
	if err := json.Unmarshal(body, &req); err != nil {
		http.Error(w, "invalid JSON", http.StatusBadRequest)
		return
	}

	// Validate — must have at least one message
	if len(req.Messages) == 0 {
		http.Error(w, "messages array is empty", http.StatusBadRequest)
		return
	}

	allowed, _ := g.cache.CheckRateLimit(req.SourceUserID, 60)
	if !allowed {
		http.Error(w, "rate limit exceeded", 429)
		return
	}

	// Step 1 — Create HRO with identity fields
	hro := NewHRO("", req.SourceFeature, req.SourceUserID)

	// Step 2 — Extract PromptZones and populate prompt fields
	ExtractZones(&hro, req)

	// Step 3 — Assign latency budget based on request source
	// X-Request-Type header lets the application declare what kind of request this is
	// Synchronous UI requests get tight budgets, background jobs get loose budgets
	hro.LatencyBudgetMs = g.assignLatencyBudget(r.Header.Get("X-Request-Type"))

	// Step 4 — L0 exact cache check
	exactHash := hro.ComputeExactHash()
	if response, hit, err := g.cache.L0Get(exactHash); hit && err == nil {
		hro.CacheTier = CacheTierExact
		hro.Response = response
		hro.ResponseCached = true
                estimatedTokens := float64(len(hro.NormalizedPrompt) + len(hro.Response)) / 4.0
                hro.CostSavedUSD = estimatedTokens * (0.015 / 1000.0)
		hro.LatencyActualMs = float64(time.Since(startTime).Milliseconds())

		log.Printf("[L0 HIT] %s latency=%.0fms", hro.Summary(), hro.LatencyActualMs)
		g.writeResponse(w, hro)
		g.notifyPipeline(hro)
		return
	}

	// Step 5 — L1 fingerprint cache check
	fingerprint, params := ComputeFingerprint(hro.NormalizedPrompt)
	if entry, hit, err := g.cache.L1Get(fingerprint); hit && err == nil {
		hro.CacheTier = CacheTierFingerprint
		// For now return the template directly
		// In a future iteration this injects the new params into the template
		hro.Response = entry.Template
		hro.ResponseCached = true
                estimatedTokens := float64(len(hro.NormalizedPrompt) + len(hro.Response)) / 4.0
                hro.CostSavedUSD = estimatedTokens * (0.015 / 1000.0)
		hro.LatencyActualMs = float64(time.Since(startTime).Milliseconds())

		log.Printf("[L1 HIT] %s latency=%.0fms params=%v",
			hro.Summary(), hro.LatencyActualMs, params)
		g.writeResponse(w, hro)
		g.notifyPipeline(hro)
		return
	}

	// Step 6 — Cache miss — forward to Python pipeline
	log.Printf("[MISS] %s forwarding to pipeline", hro.Summary())

	completedHRO, err := g.forwardToPipeline(hro)
	if err != nil {
		// Pipeline failed — log it and return error to application
		log.Printf("[ERROR] pipeline failed for %s: %v", hro.RequestID[:8], err)
		http.Error(w, "pipeline error", http.StatusInternalServerError)
		return
	}

	// Step 7 — Write successful response to cache for future requests
	if completedHRO.Response != "" && !completedHRO.ResponseCached {
		ttl := g.selectTTL(completedHRO)
		_ = g.cache.L0Set(exactHash, completedHRO.Response, ttl)
		_ = g.cache.L1Set(fingerprint, completedHRO.Response, params, ttl)
	}

	completedHRO.LatencyActualMs = float64(time.Since(startTime).Milliseconds())
	log.Printf("[COMPLETE] %s latency=%.0fms", completedHRO.Summary(), completedHRO.LatencyActualMs)

	// Step 8 — Return response to application
	g.writeResponse(w, *completedHRO)
}

// HandleHealth is a simple health check endpoint.
// Used by Docker, load balancers, and CI/CD to verify the Gate is alive.
// Convention: GET /health returns 200 OK when everything is fine.

func (g *Gate) HandleHealth(w http.ResponseWriter, r *http.Request) {
	// Check Redis is reachable
	ctx, cancel := context.WithTimeout(context.Background(), 500*time.Millisecond)
	defer cancel()

	_, err := g.cache.client.Ping(ctx).Result()
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		json.NewEncoder(w).Encode(map[string]string{
			"status": "unhealthy",
			"reason": "redis unreachable",
		})
		return
	}

	w.WriteHeader(http.StatusOK)
	json.NewEncoder(w).Encode(map[string]string{
		"status":  "healthy",
		"service": "hermes-gate",
	})
}

// HandleStats returns basic cache statistics.
// Useful for debugging and for the dashboard in Week 7.

func (g *Gate) HandleStats(w http.ResponseWriter, r *http.Request) {
	ctx := context.Background()

	// Count L0 keys (exact cache entries)
	l0Count, _ := g.cache.client.DBSize(ctx).Result()

	stats := map[string]interface{}{
		"l0_keys":   l0Count,
		"timestamp": time.Now().Unix(),
	}

	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(stats)
}

// --- Helper methods ---

// assignLatencyBudget returns the appropriate budget in milliseconds
// based on the type of request. The application declares this via header.

func (g *Gate) assignLatencyBudget(requestType string) int {
	switch requestType {
	case "sync":
		return 15000 // Synchronous UI request — user is waiting, but LLM takes time
	case "stream":
		return 15000 // Streaming request — first token matters most
	case "batch":
		return 30000 // Background job — latency less critical
	default:
		return 15000
	}
}

// selectTTL picks the appropriate cache TTL based on what we know
// about the completed HRO. In Week 6 the classifier will provide
// the query category — for now we use the default TTL.

func (g *Gate) selectTTL(hro *HermesRequestObject) time.Duration {
	// TODO Week 6: use hro.QueryCategory to select domain-specific TTL
	// For now, everything gets the default TTL
	return TTLDefault
}

// forwardToPipeline serializes the HRO to JSON, sends it to the
// Python pipeline via HTTP POST, and deserializes the response.
//
// This is the boundary between Go and Python.
// Everything before this call is Go. Everything after is Python's work.

func (g *Gate) forwardToPipeline(hro HermesRequestObject) (*HermesRequestObject, error) {
	// Serialize HRO to JSON
	hroJSON, err := hro.ToJSON()
	if err != nil {
		return nil, fmt.Errorf("HRO serialization failed: %w", err)
	}

	// Create HTTP request to Python pipeline
	// The pipeline listens on /process and expects an HRO JSON body
	pipelineURL := g.config.PipelineURL + "/process"
	req, err := http.NewRequest(http.MethodPost, pipelineURL, bytes.NewBuffer(hroJSON))
	if err != nil {
		return nil, fmt.Errorf("pipeline request creation failed: %w", err)
	}
	req.Header.Set("Content-Type", "application/json")

	// Send with timeout — the latency budget is the timeout
	// If Python takes longer than the budget, we cancel and return an error
	client := &http.Client{
		Timeout: time.Duration(hro.LatencyBudgetMs) * time.Millisecond,
	}

	resp, err := client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("pipeline HTTP call failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("pipeline returned non-200 status: %d", resp.StatusCode)
	}

	// Deserialize pipeline response back to HRO
	body, _ := io.ReadAll(resp.Body)
	var completedHRO *HermesRequestObject
	if err := json.Unmarshal(body, &completedHRO); err != nil {
		return nil, fmt.Errorf("failed to parse pipeline response: %w", err)
	}

	return completedHRO, nil
}

// notifyPipeline asynchronously fires a simple POST request to /record to let stats know
// an L0 or L1 hit just happened and bypassed processing.
func (g *Gate) notifyPipeline(hro HermesRequestObject) {
	go func() {
		hroJSON, err := hro.ToJSON()
		if err != nil {
			return
		}
		pipelineURL := g.config.PipelineURL + "/record"
		req, err := http.NewRequest(http.MethodPost, pipelineURL, bytes.NewBuffer(hroJSON))
		if err != nil {
			return
		}
		req.Header.Set("Content-Type", "application/json")
		client := &http.Client{Timeout: 500 * time.Millisecond}
		resp, err := client.Do(req)
		if err == nil {
			resp.Body.Close()
		}
	}()
}

// writeResponse serializes the HRO and writes it to the HTTP response.
// The application receives a JSON object containing the response text
// and metadata about how it was processed.

func (g *Gate) writeResponse(w http.ResponseWriter, hro HermesRequestObject) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("X-Hermes-Cache-Tier", string(hro.CacheTier))
	w.Header().Set("X-Hermes-Request-ID", hro.RequestID)
	w.Header().Set("X-Hermes-Latency-Ms", fmt.Sprintf("%.0f", hro.LatencyActualMs))

	// Return a clean response to the application
	// The full HRO dict has fields the application doesn't need
	// We return only what matters to the caller
	response := map[string]interface{}{
		"response":        hro.Response,
		"request_id":      hro.RequestID,
		"cached":          hro.ResponseCached,
		"cache_tier":      hro.CacheTier,
		"latency_ms":      hro.LatencyActualMs,
		"cost_saved_usd":  hro.CostSavedUSD,
	}

	json.NewEncoder(w).Encode(response)
}

// --- Entry point ---

func main() {
	godotenv.Load("../.env")
	config := loadConfig()

	log.Printf("Hermes Gate starting...")
	log.Printf("Redis: %s", config.RedisAddr)
	log.Printf("Pipeline: %s", config.PipelineURL)

	// Connect to Redis — fail fast if Redis is not reachable
	// The Gate cannot function without its cache layer
	cache, err := NewCacheClient(config.RedisAddr)
	if err != nil {
		log.Fatalf("Failed to connect to Redis: %v", err)
	}
	log.Printf("Redis connected")

	// Create the Gate
	gate := NewGate(config, cache)

	// Register routes
	mux := http.NewServeMux()
	mux.HandleFunc("/chat", AuthMiddleware(gate.HandleChat, cache))
	mux.HandleFunc("/health", gate.HandleHealth)
	mux.HandleFunc("/stats", gate.HandleStats)

	// Start the server
	addr := ":" + config.GatePort
	log.Printf("Gate listening on %s", addr)

	server := &http.Server{
		Addr:         addr,
		Handler:      mux,
		ReadTimeout:  10 * time.Second,
		WriteTimeout: 10 * time.Second,
	}

	if err := server.ListenAndServe(); err != nil {
		log.Fatalf("Gate server failed: %v", err)
	}
}
