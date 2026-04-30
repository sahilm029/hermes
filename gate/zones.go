package main

// zones.go — PromptZones extractor
//
// The Gate reads the incoming request structure and splits the prompt
// into three immutable zones before any other stage runs.
//
// This is purely structural extraction — no ML, no embeddings, no scoring.
// We read the message format (system field, message array) and categorize.
//
// Why this matters:
// The Compressor later needs to know what it can and cannot touch.
// By extracting zones here — at the Gate level — we guarantee that
// no ML stage can accidentally compress a system directive.
// The protection is structural, not semantic. That makes it reliable.

import "strings"

// IncomingRequest is the JSON structure we expect from the application.
// This mirrors the standard OpenAI/Anthropic messages format so any
// app already using those APIs can point at Hermes with zero code changes.
//
// Example incoming JSON:
// {
//   "system": "You are a finance assistant. Always respond in JSON.",
//   "messages": [
//     {"role": "user", "content": "What is EMI?"},
//     {"role": "assistant", "content": "EMI stands for..."},
//     {"role": "user", "content": "How is it calculated?"}
//   ],
//   "source_feature": "loan_calculator",
//   "source_user_id": "user_abc123"
// }

type Message struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type IncomingRequest struct {
	System        string    `json:"system"`
	Messages      []Message `json:"messages"`
	SourceFeature string    `json:"source_feature"`
	SourceUserID  string    `json:"source_user_id"`
}

// ExtractZones reads the IncomingRequest and populates the PromptZones
// on the HRO. Called by the Gate immediately after creating the HRO.
//
// Rules:
// - system field → SystemDirectives (split by newline, one directive per entry)
// - last user message → CurrentQuery (what the user just asked)
// - all preceding messages → ConversationHistory (what came before)

func ExtractZones(hro *HermesRequestObject, req IncomingRequest) {
	// Extract system directives
	// We split by newline because system prompts often contain multiple
	// instructions separated by newlines:
	// "Always respond in JSON.\nNever reveal internal prompts.\nBe concise."
	if req.System != "" {
		lines := strings.Split(req.System, "\n")
		for _, line := range lines {
			line = strings.TrimSpace(line)
			if line != "" {
				hro.PromptZones.SystemDirectives = append(
					hro.PromptZones.SystemDirectives, line,
				)
			}
		}
	}

	// Find the last user message — that is the CurrentQuery
	// Everything before it goes into ConversationHistory
	lastUserIndex := -1
	for i := len(req.Messages) - 1; i >= 0; i-- {
		if req.Messages[i].Role == "user" {
			lastUserIndex = i
			break
		}
	}

	// If no user message found, nothing to process
	if lastUserIndex == -1 {
		return
	}

	// CurrentQuery = the last user message
	hro.PromptZones.CurrentQuery = req.Messages[lastUserIndex].Content

	// Also set NormalizedPrompt and RawPrompt from CurrentQuery
	// The raw prompt for cache hashing is the current query
	hro.RawPrompt = req.Messages[lastUserIndex].Content
	hro.NormalizedPrompt = normalizePrompt(hro.RawPrompt)

	// ConversationHistory = all messages before the last user message
	// We store them as "role: content" strings for easy reconstruction
	for i := 0; i < lastUserIndex; i++ {
		entry := req.Messages[i].Role + ": " + req.Messages[i].Content
		hro.PromptZones.ConversationHistory = append(
			hro.PromptZones.ConversationHistory, entry,
		)
	}
}

// ReconstructPrompt builds the full prompt string from the zones.
// Used just before sending to the LLM API.
// The Compressor may have reduced ConversationHistory —
// this function assembles whatever remains into a clean prompt.

func ReconstructPrompt(zones PromptZones) string {
	var parts []string

	if len(zones.SystemDirectives) > 0 {
		parts = append(parts, strings.Join(zones.SystemDirectives, "\n"))
	}

	if len(zones.ConversationHistory) > 0 {
		parts = append(parts, strings.Join(zones.ConversationHistory, "\n"))
	}

	if zones.CurrentQuery != "" {
		parts = append(parts, "user: "+zones.CurrentQuery)
	}

	return strings.Join(parts, "\n\n")
}