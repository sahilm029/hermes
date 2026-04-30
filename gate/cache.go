package main

// cache.go — L0 exact cache and L1 fingerprint cache
//
// These are the two fastest cache layers — both run in the Gate (Go)
// before any Python or ML code runs.
//
// L0 — Exact hash cache
//   Key:   sha256(normalized_prompt)
//   Value: cached response string
//   Hit rate: ~20-30% of production traffic
//   Latency: <1ms (Redis in-memory lookup)
//
// L1 — Fingerprint cache
//   Key:   "fp:" + sha256(prompt_skeleton)
//   Value: template response + extracted params
//   Hit rate: additional ~15-20% of traffic
//   Latency: <1ms
//
// Together L0+L1 handle ~40-50% of all traffic
// without touching Python, ML models, or the LLM API.

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"
)

// CacheClient wraps the Redis client with Hermes-specific methods.
// Wrapping lets us swap Redis for another store later without
// changing any code that uses CacheClient — only this file changes.

type CacheClient struct {
	client *redis.Client
	ctx    context.Context
}

// NewCacheClient creates a Redis connection.
// addr is typically "localhost:6379" in development,
// "redis:6379" when running inside Docker Compose (service name as hostname).

func NewCacheClient(addr string) (*CacheClient, error) {
	client := redis.NewClient(&redis.Options{
		Addr:     addr,
		Password: "",
		DB:       0,
	})

	ctx := context.Background()

	// Ping Redis to verify the connection works
	// If Redis isn't running, we fail fast here rather than
	// failing silently on the first cache lookup
	_, err := client.Ping(ctx).Result()
	if err != nil {
		return nil, fmt.Errorf("redis connection failed: %w", err)
	}

	return &CacheClient{client: client, ctx: ctx}, nil
}

// --- L0 Exact Cache ---

// L0Set stores a response in the exact cache.
// TTL (time to live) controls how long this entry stays valid.
// After TTL expires, Redis automatically deletes the entry.
// The Gate never needs to manually clean up old entries.

func (c *CacheClient) L0Set(exactHash string, response string, ttl time.Duration) error {
	key := "l0:" + exactHash
	return c.client.Set(c.ctx, key, response, ttl).Err()
}

// CheckRateLimit implements a token bucket rate limiter in Redis.
// Returns true if the user is allowed, false if rate limited.
func (c *CacheClient) CheckRateLimit(userID string, limitPerMinute int) (bool, error) {
	key := "ratelimit:" + userID
	current, err := c.client.Incr(c.ctx, key).Result()
	if current == 1 {
		c.client.Expire(c.ctx, key, time.Minute)
	}
	return current <= int64(limitPerMinute), err
}

// L0Get retrieves a response from the exact cache.
// Returns ("", false, nil) on cache miss — not an error, just a miss.
// Returns ("", false, err) on Redis error — actual problem.
// Returns (response, true, nil) on cache hit.

func (c *CacheClient) L0Get(exactHash string) (string, bool, error) {
	key := "l0:" + exactHash
	val, err := c.client.Get(c.ctx, key).Result()

	if err == redis.Nil {
		// redis.Nil means key doesn't exist — this is a miss, not an error
		return "", false, nil
	}
	if err != nil {
		return "", false, fmt.Errorf("L0 cache get failed: %w", err)
	}

	return val, true, nil
}

// --- L1 Fingerprint Cache ---

// FingerprintEntry is what we store in Redis for L1 cache hits.
// The template is the cached response with parameter placeholders.
// Params are the extracted values from the original query that created this entry.

type FingerprintEntry struct {
	Template string          `json:"template"`
	Params   ExtractedParams `json:"params"`
}

// L1Set stores a fingerprint cache entry.

func (c *CacheClient) L1Set(fingerprint string, template string, params ExtractedParams, ttl time.Duration) error {
	entry := FingerprintEntry{
		Template: template,
		Params:   params,
	}

	data, err := json.Marshal(entry)
	if err != nil {
		return fmt.Errorf("fingerprint entry marshal failed: %w", err)
	}

	return c.client.Set(c.ctx, fingerprint, string(data), ttl).Err()
}

// L1Get retrieves a fingerprint cache entry.
// Same hit/miss/error pattern as L0Get.

func (c *CacheClient) L1Get(fingerprint string) (*FingerprintEntry, bool, error) {
	val, err := c.client.Get(c.ctx, fingerprint).Result()

	if err == redis.Nil {
		return nil, false, nil
	}
	if err != nil {
		return nil, false, fmt.Errorf("L1 cache get failed: %w", err)
	}

	var entry FingerprintEntry
	if err := json.Unmarshal([]byte(val), &entry); err != nil {
		return nil, false, fmt.Errorf("fingerprint entry unmarshal failed: %w", err)
	}

	return &entry, true, nil
}

// --- Cache TTL constants ---
// These control how long different types of responses stay cached.
// Shorter TTL = fresher data but more API calls.
// Longer TTL = more cache hits but risk of stale responses.
// These values match the domain TTLs in the spec.

const (
	TTLRepoPolicyQuery    = 24 * time.Hour        // RBI repo rate changes daily
	TTLLoanEligibility    = 7 * 24 * time.Hour    // Loan rules change weekly at most
	TTLGeneralFinance     = 30 * 24 * time.Hour   // General explanations stay fresh for a month
	TTLMathDefinition     = 365 * 24 * time.Hour  // Math doesn't change
	TTLDefault            = 24 * time.Hour         // Safe default
)