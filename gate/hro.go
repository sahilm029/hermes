package main

// This file defines the Go version of the HermesRequestObject.
// The Gate (Go) creates the HRO, fills in the first fields,
// runs L0 and L1 cache checks, then serializes it to JSON
// and hands it off to the Python pipeline over HTTP.
//
// The Python pipeline deserializes it, runs all ML stages,
// and returns the completed HRO as JSON.
//
// Go and Python cannot share memory — JSON over HTTP is the bridge.

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"github.com/google/uuid"
)

// --- Type definitions ---
// Go uses typed strings for enums — safer than plain strings,
// still serializes to JSON cleanly.

type CacheTier string
type ComplexityTier string
type RouteTier string

const (
	// CacheTier values
	CacheTierExact       CacheTier = "L0_EXACT"
	CacheTierFingerprint CacheTier = "L1_FINGERPRINT"
	CacheTierSemantic    CacheTier = "L2_SEMANTIC"
	CacheTierMiss        CacheTier = "MISS"

	// ComplexityTier values
	ComplexitySimple  ComplexityTier = "SIMPLE"
	ComplexityMedium  ComplexityTier = "MEDIUM"
	ComplexityComplex ComplexityTier = "COMPLEX"

	// RouteTier values
	RouteTier1 RouteTier = "TIER1" // Groq free — Llama 3 8B
	RouteTier2 RouteTier = "TIER2" // Gemini Flash / GPT-3.5
	RouteTier3 RouteTier = "TIER3" // GPT-4o / Claude Sonnet
)

// PromptZones holds the three structural zones of every prompt.
// The Gate extracts these by reading message structure — no ML involved.
// JSON tags (the `json:"..."` parts) control how fields serialize to JSON.
// "system_directives" in JSON maps to SystemDirectives in Go.

type PromptZones struct {
	SystemDirectives    []string `json:"system_directives"`
	ConversationHistory []string `json:"conversation_history"`
	CurrentQuery        string   `json:"current_query"`
}

// HermesRequestObject is the central data structure.
// Every field has a json tag so it serializes correctly when
// we send it to the Python pipeline over HTTP.
// Fields are grouped by which stage owns them — same as the Python version.

type HermesRequestObject struct {
	// Identity — set by Gate
	RequestID string  `json:"request_id"`
	Timestamp float64 `json:"timestamp"`

	// Prompt data — set by Gate
	RawPrompt        string      `json:"raw_prompt"`
	NormalizedPrompt string      `json:"normalized_prompt"`
	PromptZones      PromptZones `json:"prompt_zones"`
	TokenCountOrig   int         `json:"token_count_original"`
	TokenCountFinal  int         `json:"token_count_final"`

	// Cache — set by Gate (L0/L1) and Semantic Cache (L2)
	CacheTier            CacheTier `json:"cache_tier"`
	CacheSimilarityScore float64   `json:"cache_similarity_score"`

	// Classifier — set by Python Classifier stage
	ComplexityScore    float64        `json:"complexity_score"`
	ComplexityTier     ComplexityTier `json:"complexity_tier"`
	ClassifierStageUsed int           `json:"classifier_stage_used"`

	// Compressor — set by Python Compressor stage
	CompressionRatio float64 `json:"compression_ratio"`

	// Router — set by Python Router stage
	RouteDecision   RouteTier `json:"route_decision"`
	RouterConfidence float64  `json:"router_confidence"`

	// Budget — Gate sets this, every stage checks it
	LatencyBudgetMs int     `json:"latency_budget_ms"`
	LatencyActualMs float64 `json:"latency_actual_ms"`

	// Quality — set by Feedback Kernel
	QualityScore           float64  `json:"quality_score"`
	QualityScorerConfidence float64 `json:"quality_scorer_confidence"`
	QualitySignals         []string `json:"quality_signals"`

	// Cost tracking
	CostActualUSD        float64 `json:"cost_actual_usd"`
	CostCounterfactualUSD float64 `json:"cost_counterfactual_usd"`
	CostSavedUSD         float64 `json:"cost_saved_usd"`

	// Attribution
	SourceFeature string `json:"source_feature"`
	SourceUserID  string `json:"source_user_id"`

	// Response
	Response      string `json:"response"`
	ResponseCached bool  `json:"response_cached"`
}

// NewHRO creates a fresh HRO with default values.
// This is Go's equivalent of Python's dataclass default_factory.
// Called by the Gate the moment a request arrives — before anything else.

func NewHRO(rawPrompt string, sourceFeature string, sourceUserID string) HermesRequestObject {
	return HermesRequestObject{
		RequestID:        uuid.New().String(),
		Timestamp:        float64(time.Now().UnixNano()) / 1e9,
		RawPrompt:        rawPrompt,
		NormalizedPrompt: normalizePrompt(rawPrompt),
		PromptZones:      PromptZones{},
		CacheTier:        CacheTierMiss,
		ComplexityTier:   ComplexitySimple,
		RouteDecision:    RouteTier1,
		CompressionRatio: 1.0,
		LatencyBudgetMs:  800,
		SourceFeature:    sourceFeature,
		SourceUserID:     sourceUserID,
	}
}

// normalizePrompt cleans the raw input for consistent cache key generation.
// "What is EMI?" and "what is emi?" should hit the same cache entry.
// "  what   is   emi  " should also hit the same entry.
// This runs in the Gate before any cache lookup.

func normalizePrompt(raw string) string {
	// Lowercase everything
	normalized := strings.ToLower(raw)
	// Collapse multiple spaces into one
	normalized = strings.Join(strings.Fields(normalized), " ")
	// Trim leading and trailing whitespace
	normalized = strings.TrimSpace(normalized)
	return normalized
}

// ComputeExactHash generates the SHA-256 hash of the normalized prompt.
// This is the key for L0 exact cache lookups in Redis.
// SHA-256 is collision-resistant — two different prompts will not
// produce the same hash. Same prompt always produces the same hash.

func (h *HermesRequestObject) ComputeExactHash() string {
	hash := sha256.Sum256([]byte(h.NormalizedPrompt))
	return fmt.Sprintf("%x", hash)
}

// ToJSON serializes the HRO to JSON bytes.
// Used when the Gate hands off to the Python pipeline over HTTP.
// If serialization fails, we return an error — Go's explicit error handling.

func (h *HermesRequestObject) ToJSON() ([]byte, error) {
	return json.Marshal(h)
}

// Summary returns a short human-readable description for logging.
// Same purpose as Python's __repr__ — useful when debugging.

func (h *HermesRequestObject) Summary() string {
	return fmt.Sprintf(
		"HRO(id=%s... cache=%s route=%s saved=$%.4f)",
		h.RequestID[:8],
		h.CacheTier,
		h.RouteDecision,
		h.CostSavedUSD,
	)
}