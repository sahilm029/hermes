package main

// fingerprint.go — Structural fingerprint cache (L1)
//
// The exact hash cache (L0) handles identical queries.
// The fingerprint cache (L1) handles structurally identical queries
// with different parameters.
//
// Example:
// "What is the EMI on 10 lakh for 5 years at 8%?"
// "What is the EMI on 15 lakh for 3 years at 9%?"
//
// These are different queries — different hash, L0 miss.
// But they are the SAME question pattern with different numbers.
// The fingerprint strips the numbers and hashes the skeleton.
// Both queries produce the fingerprint: "what is the emi on for at"
// That fingerprint hits the cache — we return a template and inject params.
//
// This is the same concept as a prepared statement in SQL:
// SELECT * FROM loans WHERE amount = ? AND tenure = ?
// The query structure is cached, parameters are filled in at runtime.

import (
	"crypto/sha256"
	"fmt"
	"regexp"
	"strings"
)

// These regex patterns identify the parts of a prompt that are
// parameters (numbers, amounts, percentages, durations) vs
// the structural skeleton (the actual question being asked).

var (
	// Matches numbers with optional commas, decimal points, lakhs notation
	// Examples: 10, 10.5, 10,00,000, 10L, 10 lakh
	numberPattern = regexp.MustCompile(
		`\b\d+(?:[,\.]\d+)*(?:\s*(?:lakh|crore|k|l|cr))?\b`,
	)

	// Matches percentage values
	// Examples: 8%, 8.5%, 8.75 percent
	percentPattern = regexp.MustCompile(
		`\b\d+(?:\.\d+)?(?:\s*(?:%|percent|per cent))\b`,
	)

	// Matches duration expressions
	// Examples: 5 years, 60 months, 2 year, 36 month
	durationPattern = regexp.MustCompile(
		`\b\d+\s*(?:year|years|month|months|yr|yrs|mo)\b`,
	)
)

// ExtractedParams holds the parameter values found in a prompt.
// These are stored alongside the fingerprint in Redis so we can
// inject them back into the template response.

type ExtractedParams struct {
	Numbers   []string `json:"numbers"`
	Percents  []string `json:"percents"`
	Durations []string `json:"durations"`
}

// ComputeFingerprint strips all parameters from the normalized prompt
// and returns a hash of the skeleton, plus the extracted parameters.
//
// "what is the emi on 10 lakh for 5 years at 8%" becomes:
// skeleton: "what is the emi on for at"
// params: {numbers: ["10 lakh"], durations: ["5 years"], percents: ["8%"]}
// fingerprint: sha256("what is the emi on for at")

func ComputeFingerprint(normalizedPrompt string) (string, ExtractedParams) {
	params := ExtractedParams{}

	// Extract parameters before stripping them
	params.Percents = percentPattern.FindAllString(normalizedPrompt, -1)
	params.Durations = durationPattern.FindAllString(normalizedPrompt, -1)

	// Strip in order: percentages first, then durations, then plain numbers
	// Order matters — strip more specific patterns before generic number pattern
	skeleton := percentPattern.ReplaceAllString(normalizedPrompt, "")
	skeleton = durationPattern.ReplaceAllString(skeleton, "")
	params.Numbers = numberPattern.FindAllString(skeleton, -1)
	skeleton = numberPattern.ReplaceAllString(skeleton, "")

	// Clean up extra whitespace left by removals
	skeleton = strings.Join(strings.Fields(skeleton), " ")
	skeleton = strings.TrimSpace(skeleton)

	// Hash the skeleton
	hash := sha256.Sum256([]byte(skeleton))
	fingerprint := fmt.Sprintf("fp:%x", hash)

	return fingerprint, params
}