# HERMES — Complete Progress, Planning & Resumption Document
# Version: Post Week 7
# Last updated: After Dashboard integration, CI/CD, and Benchmark implementation

---

## WEEK 7 COMPLETED
- Initialized Next.js frontend with split-screen cost metrics.
- Built split screen demo to demonstrate live savings versus baseline.
- Connected the UI with `pipeline/main` stats.
- Created GitHub Actions CI/CD to catch regressions early.
- Finalized manual and automated (`tests/benchmark_regression.py`) testing plans.

### Demo Script (3 minutes)

**Minute 1 — The problem:**
"Every developer building on LLM APIs pays for redundancy.
I'll show you exactly how much."
Open the split screen. Let unoptimized cost climb for 30 seconds.

**Minute 2 — Hermes in action:**
Send 5 queries through FinanceBot.
Show cache hit rate climbing.
Show cost curve flattening.
"The second time someone asks what EMI is — zero API cost."

**Minute 3 — The numbers:**
Point to the metrics panel.
"60% cache hit rate. 55% cost reduction. 89% answer quality maintained.
One Docker container. One command to install."

## HOW TO USE THIS DOCUMENT
If you are a new Claude/Copilot session reading this:
- This is a real student project being built step by step
- Everything in "COMPLETED" sections is already written and working
- Do not suggest rewriting completed code unless there is a bug
- Follow the architecture decisions exactly — they are final and teacher-reviewed
- When writing new code: full files only, with comments explaining every decision
- The student understands what they build — explain concepts, don't just dump code

---

## PROJECT IDENTITY

**Name:** Hermes
**What it is:** An LLM inference optimization proxy that reduces API costs 
by 55-65% through semantic caching, intelligent routing, and prompt compression.
**Location:** D:\hermes\ (Windows machine)
**Student:** 3rd year Computer Engineering, India
**Hardware:** i3 10th gen, 8GB RAM
**Budget:** Zero — everything free or free-tier
**Timeline:** 8 weeks
**Goal:** Internship showcase at Indian fintech company

**One line description:**
Hermes sits between your application and the LLM API. Instead of every 
request hitting the expensive API, Hermes checks caches, compresses prompts, 
routes to cheaper models, and learns which optimizations work best over time.

---

## CORE ARCHITECTURE (READ THIS FIRST)

### The Compiler Analogy
Hermes is designed like a compiler. A compiler takes source code through 
multiple optimization passes, each operating on a shared Intermediate 
Representation (IR). Hermes does the same with LLM requests.
```
Compiler:          Hermes equivalent:
Source code    →   Raw user prompt
IR             →   HermesRequestObject (HRO)
Opt passes     →   Cache, Classifier, Compressor, Router stages
Machine code   →   Optimized LLM API call
```

### The HRO (HermesRequestObject)
- Central data structure. Created when request arrives. Passed through every stage.
- Every stage reads from HRO and writes output back to HRO.
- Stages NEVER call each other directly. Only communicate through HRO.
- Exists in two forms: Python dataclass (pipeline/hro.py) and Go struct (gate/hro.go)
- They are identical in structure. JSON over HTTP is the bridge between them.

### PromptZones (critical safety feature)
Every prompt is split into three zones by the Gate BEFORE any ML runs:
- `system_directives` → NEVER touched by compressor (e.g. "Always respond in JSON")
- `conversation_history` → ONLY thing compressor operates on
- `current_query` → NEVER touched by compressor (what user just asked)

### The Two Services
```
Service 1: Gate (Go, port 8080)
- Receives all incoming requests
- Runs L0 exact cache check (Redis SHA-256 hash lookup)
- Runs L1 fingerprint cache check (Redis structural pattern match)
- On miss: serializes HRO to JSON, POSTs to Python pipeline
- On return: writes to cache, returns response to application

Service 2: Pipeline (Python/FastAPI, port 8000)
- Receives HRO JSON from Gate on cache miss
- Runs L2 Semantic Cache (Qdrant vector search)
- Runs Classifier (complexity: SIMPLE/MEDIUM/COMPLEX)
- Runs Compressor (reduces conversation_history tokens)
- Runs Router (picks cheapest LLM tier, makes API call)
- Runs Feedback Kernel (quality score, cache write, PID update)
- Returns completed HRO JSON to Gate
```

### Three LLM Tiers
```
Tier 1: Groq free API — Llama 3 8B — $0.00 — simple queries
Tier 2: Gemini Flash / GPT-3.5 — ~$0.002/1K tokens — medium queries  
Tier 3: GPT-4o / Claude Sonnet — ~$0.015/1K tokens — complex queries only
```

### Infrastructure (Docker)
```
Redis  — port 6379 — L0 exact cache + L1 fingerprint cache
Qdrant — port 6333 — L2 semantic vector cache
```

---

## FOLDER STRUCTURE (COMPLETE)
```
D:\hermes\
├── docker-compose.yml          ✅ DONE — Redis + Qdrant
├── .env.example                (fill with API keys later)
├── README.md                   (Week 8)
├── gate\
│   ├── main.go                 ✅ DONE — HTTP server, full Gate logic
│   ├── hro.go                  ✅ DONE — Go HRO struct + helpers
│   ├── cache.go                ✅ DONE — L0/L1 Redis operations
│   ├── fingerprint.go          ✅ DONE — structural fingerprint computation
│   ├── zones.go                ✅ DONE — PromptZones extraction
│   ├── go.mod                  ✅ DONE
│   └── go.sum                  ✅ DONE
├── pipeline\
│   ├── main.py                 ✅ DONE — FastAPI server, pipeline orchestrator
│   ├── hro.py                  ✅ DONE — Python HRO dataclass + enums
│   ├── requirements.txt        ✅ DONE — all dependencies installed
│   ├── cache\
│   │   └── semantic_cache.py   ⬜ STUB → Week 2
│   ├── classifier\
│   │   └── classifier.py       ⬜ STUB → Week 3
│   ├── compressor\
│   │   └── compressor.py       ⬜ STUB → Week 4
│   ├── router\
│   │   └── router.py           ⬜ STUB → Week 5
│   └── feedback\
│       └── feedback.py         ⬜ STUB → Week 6
├── data\
│   ├── queries\                ⬜ Week 3 — 500 labeled finance queries go here
│   └── benchmarks\             ⬜ Week 4+7 — benchmark query sets
├── tests\
│   ├── unit\                   ⬜ Week 7
│   └── integration\            ⬜ Week 7
└── docs\
    ├── PROGRESS.md             ← this file
    └── Hermes_Complete_Specification.md
```

---

## HOW TO START EVERYTHING

Every time you sit down to work, run these in order:
```powershell
# Terminal 1 — Start infrastructure (Redis + Qdrant)
cd D:\hermes
docker compose up -d

# Verify both running
docker compose ps

# Terminal 2 — Start Gate (Go)
cd D:\hermes\gate
go run .
# Should print: Gate listening on :8080

# Terminal 3 — Start Pipeline (Python)
cd D:\hermes\pipeline
python main.py
# Should print: Uvicorn running on http://0.0.0.0:8000

# Verify health
curl http://localhost:8080/health
curl http://localhost:8000/health
```

---

## COMPLETED WORK

### ✅ WEEK 1 — Gate + HRO + Infrastructure

**What was built:**
1. `pipeline/hro.py` — Python HRO with all enums (CacheTier, ComplexityTier, 
   RouteTier), PromptZones dataclass, full HermesRequestObject dataclass, 
   to_dict() for JSON serialization, __repr__ for debugging

2. `gate/hro.go` — Go version of HRO, struct with JSON tags matching Python 
   field names exactly, NewHRO() constructor, normalizePrompt() (lowercase + 
   collapse whitespace), ComputeExactHash() (SHA-256 of normalized prompt), 
   ToJSON(), Summary()

3. `gate/zones.go` — IncomingRequest struct (matches OpenAI message format), 
   Message struct, ExtractZones() (reads system field → system_directives, 
   last user message → current_query, all before → conversation_history), 
   ReconstructPrompt() (assembles zones back into full prompt string)

4. `gate/fingerprint.go` — ComputeFingerprint() using regex to strip numbers/
   percentages/durations from prompt, hash the skeleton, return fingerprint + 
   ExtractedParams. Example: "EMI on 10 lakh for 5 years" → skeleton: 
   "emi on for" → fingerprint hash + params{numbers:["10 lakh"], 
   durations:["5 years"]}

5. `gate/cache.go` — CacheClient wrapping Redis client, L0Get/L0Set for exact 
   cache, L1Get/L1Set for fingerprint cache, TTL constants (repo rate: 24h, 
   loan rules: 7 days, general finance: 30 days, math: 365 days)

6. `gate/main.go` — Full HTTP server on :8080, Config struct loaded from env 
   vars, Gate struct holding dependencies, HandleChat (full L0→L1→pipeline 
   flow), HandleHealth (checks Redis reachability), HandleStats, 
   assignLatencyBudget (sync:800ms, stream:2000ms, batch:5000ms), 
   forwardToPipeline (serializes HRO, POSTs to :8000/process, deserializes 
   response), writeResponse (sets X-Hermes-* headers)

7. `pipeline/main.py` — FastAPI server on :8000, stage initialization at 
   startup (not per request), /process endpoint (receives HRO dict, runs all 
   stages, returns completed HRO dict), /health, /stats, hro_from_dict() 
   (reconstructs Python HRO from Go's JSON), run_feedback_kernel()

8. `pipeline/requirements.txt` — fastapi, uvicorn, httpx, litellm, 
   qdrant-client, sentence-transformers, transformers, torch, numpy, 
   pydantic, tiktoken

9. All stage stubs (semantic_cache.py, classifier.py, compressor.py, 
   router.py, feedback.py) — each has correct class structure with stub 
   methods that return harmless defaults so pipeline runs end-to-end

10. `docker-compose.yml` — Redis 7 alpine on :6379 with AOF persistence, 
    Qdrant latest on :6333 with volume persistence

**Verified working:**
- Gate starts, connects to Redis, listens on :8080
- Pipeline starts, all stubs load, listens on :8000  
- Full end-to-end: POST to :8080/chat → Gate L0 miss → L1 miss → 
  forward to :8000/process → all stubs run → response returns to Gate → 
  response to client
- Test result showed: cache_tier:MISS, complexity_tier:SIMPLE, 
  token_count:5, cost_saved:0.002, quality_score:0.9

**Week 1 checkpoint status: PASSED ✅**

---

## REMAINING WEEKS — DETAILED PLAN

---

### ⬜ WEEK 2 — Semantic Cache (L2)

**File to build:** `pipeline/cache/semantic_cache.py`

**What it does:**
The semantic cache is Layer 2 — after L0 exact hash and L1 fingerprint miss.
It embeds the query into a 384-dimensional vector and searches Qdrant for 
similar cached responses. If similarity exceeds the dynamic threshold, 
it returns the cached response without calling the LLM.

This handles queries that are semantically identical but worded differently:
"What is EMI?" and "Can you explain what EMI means?" → same embedding region
→ same cached response → zero API call.

**Key concepts to understand before coding:**
- Embeddings: a sentence is converted to a list of 384 floats by the 
  sentence-transformers model. Similar sentences produce similar vectors.
- Cosine similarity: measures the angle between two vectors. 1.0 = identical 
  direction = semantically same. 0.0 = unrelated.
- ANN (Approximate Nearest Neighbor): Qdrant finds the most similar vectors 
  fast using HNSW index. Not exact search — approximate, but fast enough.
- Dynamic threshold: not a fixed number. Calculated per query as:
  threshold = base(0.85) + category_modifier + recency_modifier - load_modifier
  Calculation queries get tighter threshold (can't return wrong numbers).
  Factual queries get looser threshold (paraphrase is fine).
- Tag invalidation: when RBI changes repo rate, all cached responses tagged 
  "repo_rate" are marked stale. Cache coherence for financial facts.

**Exact steps:**
1. Initialize sentence-transformers model (all-MiniLM-L6-v2) at startup
2. Create Qdrant collection "hermes_cache" with 384 dimensions if not exists
3. lookup(hro): embed query → store in hro.embedding → search Qdrant top-3
4. Apply dynamic threshold to top result similarity score
5. Check fact_tags freshness on cache hit
6. On hit: fill hro.response, set hro.cache_tier = L2_SEMANTIC, return
7. On miss: return hro unchanged (embedding already stored for reuse)
8. write(hro, fact_tags): after LLM responds, store in Qdrant with tags

**New file needed:** `pipeline/cache/tag_store.py`
- Simple Redis-based tag → [point_ids] mapping
- invalidate_by_tag(tag): marks all points with that tag as stale

**Test for Week 2:**
Send same query twice. Second request should return cache_tier: L2_SEMANTIC.
Send "What is EMI?" then "Can you explain EMI?". Second should hit L2 cache.

**Checkpoint:** Semantic cache hit for near-duplicate queries in <20ms.
Tag invalidation correctly marks entries stale.

---

### ⬜ WEEK 3 — Classifier Cascade

**File to build:** `pipeline/classifier/classifier.py`

**What it does:**
Determines whether a query is SIMPLE, MEDIUM, or COMPLEX.
This decision controls which LLM tier handles the query.
SIMPLE → Tier 1 (Groq free). COMPLEX → Tier 3 (GPT-4o).

Uses a three-stage cascade with early exit:
- Stage 1: Rule-based filter (<0.1ms, covers ~40% of queries)
  Regex patterns. If pattern matches with >90% confidence → classify and exit.
- Stage 2: DistilBERT classifier (~8ms, covers ~45% of remainder)
  Fine-tuned on 500 manually labeled finance queries.
  If confidence >75% → classify and exit.
- Stage 3: Exemplar similarity (~30ms, covers remaining ~15%)
  Cosine similarity between query embedding (from HRO, already computed)
  and 90 labeled exemplar embeddings (30 per tier).
  Always produces a decision — no fallthrough.

Average latency = (0.40 × 0.1) + (0.45 × 8) + (0.15 × 30) = ~8ms

**Key concept:** Early exit cascade. Most queries are simple and caught by
cheap rules. Only hard queries pay the cost of the ML model. Same principle
as short-circuit evaluation in programming.

**Exact steps:**
1. Create data/queries/ with 500 labeled queries CSV file
   Format: query, label (SIMPLE/MEDIUM/COMPLEX)
   Finance domain examples for each tier:
   SIMPLE: "What is EMI?", "Define repo rate", "What is CIBIL score?"
   MEDIUM: "Compare fixed vs floating rate home loans"
   COMPLEX: "What are RBI guidelines on NPA classification for MSMEs?"
2. Write rule patterns for Stage 1 (regex for simple and complex patterns)
3. Fine-tune DistilBERT on the 500 queries for Stage 2
4. Generate exemplar embeddings for Stage 3
5. Wire all three stages with early exit logic

**New files needed:**
- `data/queries/finance_queries.csv` — 500 labeled queries
- `pipeline/classifier/train.py` — DistilBERT fine-tuning script
- `pipeline/classifier/exemplars.py` — exemplar embedding generation

**Checkpoint:** >85% accuracy on held-out test set. <5ms average latency.
Write a labeling_definition.md explaining what makes a query SIMPLE vs COMPLEX.

---

### ⬜ WEEK 4 — Prompt Compressor

**File to build:** `pipeline/compressor/compressor.py`

**What it does:**
Reduces the token count of conversation_history to save API costs.
NEVER touches system_directives or current_query (PromptZones protection).

Formally this is the 0-1 knapsack problem:
- maximize: sum of relevance scores of selected sentences
- subject to: sum of token counts ≤ token budget
- constraint: selected[i] ∈ {0, 1}

Solved with greedy approximation: sort sentences by relevance/token ratio,
select greedily until budget exhausted. O(n log n). Near-optimal in practice.

Relevance is cosine similarity between each sentence embedding and 
hro.embedding (the current query embedding — already computed, not recomputed).

**Key concept:** The knapsack problem. NP-hard exactly, but greedy 
approximation is fast and good enough. Same tradeoff compilers make — 
perfect optimization is undecidable, practical approximations work well.

**Exact steps:**
1. Implement greedy_knapsack(sentences, relevance_scores, token_budget)
2. Implement compress(hro): extract history sentences, embed each, 
   compute relevance to hro.embedding, run knapsack, reconstruct
3. Verify: system_directives and current_query are never touched
4. Benchmark: run 200 queries, vary compression ratio 0.5→1.0, 
   measure quality at each ratio, produce Pareto frontier graph
5. Compare against LLMLingua (Microsoft open source compressor)

**New files needed:**
- `pipeline/compressor/knapsack.py` — greedy knapsack implementation
- `data/benchmarks/compression_benchmark.csv` — 200 query benchmark
- `docs/pareto_frontier.png` — Pareto frontier graph output

**Checkpoint:** >35% token reduction with <3% quality degradation.
Protected zones verified untouched across 200 test cases.

---

### ⬜ WEEK 5 — Router + Thompson Sampling Bandit

**File to build:** `pipeline/router/router.py`

**What it does:**
Two jobs in one stage:
1. ROUTE: decide which LLM tier (1/2/3) handles this query
2. CALL: make the actual LLM API call via LiteLLM, fill hro.response

Routing uses Thompson Sampling — a Bayesian multi-armed bandit algorithm.
For each (complexity_tier, query_category) → tier combination, maintains
Beta(alpha, beta) distribution:
- alpha = times this routing produced acceptable quality
- beta = times this routing produced unacceptable quality

To route: sample from each tier's distribution, pick cheapest tier 
whose sample exceeds quality threshold.
To update (in feedback kernel): if quality good → alpha += 1, else beta += 1.
CRITICAL: Only update if quality_scorer_confidence >= 0.70 (confidence floor).
Uncertain quality signals must not update routing policy.

Also connects the dynamic threshold from Week 2:
High system load → loosen semantic cache threshold → more cache hits → 
fewer API calls → reduced cost under load.

**Key concept:** Exploration vs exploitation tradeoff. Thompson Sampling
balances trying cheaper tiers (exploration) against using tiers that 
already work (exploitation). Bayesian updating — prior belief updated
by observed evidence. Mathematically sound, third-year level probability.

**LiteLLM:** Unified interface for all LLM providers. One call format works 
for Groq, Gemini, GPT-4o, Claude. Swapping providers = changing one config line.

**Exact steps:**
1. Set up Groq free account at console.groq.com, get API key
2. Add GROQ_API_KEY to .env file (copy .env.example to .env)
3. Implement ThompsonSamplingRouter class with Beta distributions
4. Implement route(hro) → RouteTier using sampling
5. Implement update(hro) gated by confidence floor
6. Integrate LiteLLM for actual API calls
7. Implement fallback: if Tier 1 rate limited → try Tier 2 → Tier 3

**New files needed:**
- `.env` — real API keys (never commit this to git, already in .gitignore)
- `pipeline/router/bandit.py` — Thompson Sampling implementation

**Checkpoint:** Router correctly routes 1000 test queries. Bandit shows 
measurable improvement after 200 queries. Dynamic threshold connected.

---

### ⬜ WEEK 6 — Feedback Kernel

**File to build:** `pipeline/feedback/feedback.py`

**What it does:**
Runs after every LLM response. Four jobs:
1. Quality Scorer — evaluates response quality using three signals
2. Cache Writer — stores response in Qdrant with fact tags
3. Thompson Sampling update — improves routing (gated by confidence)
4. PID Controller — adapts semantic cache threshold to maintain hit rate
5. Cost Attribution — records cost saved to source_feature and source_user_id

**Quality Scorer — three signals, weighted:**
- Signal 1: Semantic relevance (weight 0.35) — cosine similarity between 
  query embedding and response embedding. Weakness: fluent but wrong answers 
  can score high.
- Signal 2: Structural validators (weight 0.45) — rule-based checks per query 
  type. EMI queries must contain numbers and rupee symbols. Regulatory queries 
  must mention RBI/SEBI. Factual queries must be >10 words and not start with 
  "I don't know".
- Signal 3: Refusal detection (weight 0.20) — detects "I don't know", 
  "I cannot", "As an AI" → always low quality.

Scorer confidence = 1 - variance across signals. When signals agree → high 
confidence. When signals conflict → low confidence → bandit does NOT update.

**PID Controller:**
Maintains cache hit rate at target (60%). Traffic patterns disturb it.
PID corrects: P term responds to current error, I term responds to sustained 
error, D term anticipates rapid changes. Adjusts similarity threshold up/down.
Lower threshold = more cache hits. Higher threshold = stricter matching.
```
error = target_hit_rate(0.60) - current_hit_rate
threshold -= kp*error + ki*integral + kd*derivative
threshold = clip(threshold, 0.70, 0.95)
```

**Key concept:** Control theory. PID controllers are used in thermostats, 
autopilots, industrial processes. Applying one to cache threshold adaptation 
is the novel contribution. "Cache hit rate is a system state I want to 
maintain at a target value. Traffic disturbs it. PID corrects it."

**Exact steps:**
1. Implement MultiSignalQualityScorer with all three signals
2. Implement CacheThresholdPID with kp=0.05, ki=0.01, kd=0.02
3. Implement CostAttributionEngine — DuckDB table, per feature/user tracking
4. Implement FeedbackKernel.run(hro) wiring all four jobs
5. Run 24-hour simulated traffic, verify PID stabilizes hit rate

**New files needed:**
- `pipeline/feedback/pid_controller.py` — PID implementation
- `pipeline/feedback/quality_scorer.py` — multi-signal scorer
- `pipeline/feedback/cost_attribution.py` — DuckDB cost tracking

**Checkpoint:** PID stabilizes hit rate after simulated traffic spike.
Cost attribution correctly tags every cost to source feature.

---

### ⬜ WEEK 7 — Demo App + CI/CD + Dashboard

**What gets built:**
1. FinanceBot — Next.js app in dashboard/ folder
   - Real finance Q&A interface for Indian users
   - Calls Hermes Gate at :8080 instead of LLM directly
   - Topics: EMI calculator, loan eligibility, mutual funds, CIBIL, tax saving
   - Must use real user traffic — not synthetic data for demo

2. Live Dashboard — split screen showing cost savings in real time
   - Left: unoptimized track (direct API calls, cost climbs linearly)
   - Right: Hermes track (cost curve flattens as cache warms)
   - Five live metrics: cache hit rate, cost reduction %, avg latency 
     reduction, answer quality score, model distribution (Tier 1/2/3 %)

3. GitHub Actions CI/CD pipeline
   - Runs on every push
   - Go Gate tests + latency test (p99 <2ms or FAIL)
   - Python unit tests
   - Integration tests (full pipeline)
   - Benchmark regression (cache hit <55% → FAIL, cost reduction <50% → FAIL,
     quality <0.87 → FAIL)
   - Docker build verification

4. 1000-query benchmark suite in data/benchmarks/
   - 25% exact duplicates (tests L0)
   - 35% semantic near-duplicates (tests L2)  
   - 20% structurally similar different params (tests L1)
   - 20% genuinely novel (tests full optimizer pipeline)

**New files needed:**
- `dashboard/` — full Next.js app
- `.github/workflows/ci.yml` — GitHub Actions pipeline
- `data/benchmarks/benchmark_1000.csv` — 1000 query benchmark
- `tests/unit/` — unit tests for each stage
- `tests/integration/test_pipeline.py` — end-to-end integration test
- `tests/benchmark_regression.py` — CI benchmark regression test

**Checkpoint:** Full demo running. All metrics live. CI green. 
Demo rehearsed under 3 minutes.

---

### ⬜ WEEK 8 — Documentation

**What gets built:**
- README.md written as a technical paper, not a tutorial
- Architecture Decision Records in docs/ — one per major decision
- Competitive analysis section
- "Complete stranger can clone, run one command, Hermes running in <10 min"
- All CI tests green on clean clone

---

## KEY NUMBERS TO MEMORIZE (for interviews and demo)
```
Cache hit rate target:     60-65% after warm-up
Cost reduction target:     55-65%
Latency reduction:         75-82% average
Answer quality:            ≥0.89 (vs 0.91 baseline, max 2% degradation)
Model distribution:        ~40% Tier1, ~35% Tier2, ~25% Tier3

Gate latency:              <2ms (L0/L1 cache hit)
Semantic cache latency:    <20ms (L2 hit)
Classifier avg latency:    ~8ms
Embedding model:           all-MiniLM-L6-v2, 384 dims, ~80MB RAM, ~15ms CPU

RAM budget (safe):         ~3.8GB used of 8GB
No local LLM running.      All inference is API-based.

At 100,000 queries/month:
Without Hermes:            ~₹14,000/month
With Hermes:               ~₹5,200/month  
Monthly saving:            ~₹8,800
```

---

## FINANCE KNOWLEDGE NEEDED (only what's in the project)

### EMI (Equated Monthly Installment)
Formula: EMI = P × r × (1+r)^n / ((1+r)^n - 1)
Where P = principal, r = monthly interest rate, n = number of months
Why cached responses must be fresh: EMI depends on current interest rates
which change when RBI changes repo rate.

### Repo Rate
- Set by RBI (Reserve Bank of India) 
- Rate at which RBI lends to commercial banks
- When repo rate rises → bank loan rates rise → EMIs go up
- Changes ~6 times per year at RBI Monetary Policy Committee meetings
- Why it matters for Hermes: cached responses about loan rates become 
  stale when repo rate changes → tag-based cache invalidation

### CIBIL Score
- Credit score in India, range 300-900
- Above 750 = good for home loan approval
- Used in loan eligibility queries in FinanceBot

### Mutual Funds
- Pool of money from many investors, managed by fund manager
- NAV (Net Asset Value) = price per unit, changes daily
- SIP (Systematic Investment Plan) = fixed monthly investment
- Equity funds = invest in stocks (higher risk/return)
- Debt funds = invest in bonds (lower risk/return)

### Tax Saving Instruments (Section 80C)
- PPF (Public Provident Fund): 15 year lock-in, government backed
- ELSS (Equity Linked Saving Scheme): 3 year lock-in, market linked
- NPS (National Pension System): retirement focused, partial lock-in

---

## INTERVIEW DEFENSE — QUICK ANSWERS

Q: Why Go for the Gate and not Python?
A: The Gate runs on every single request including the ~50% that hit L0/L1 
cache. For those requests it must complete in under 2ms. Go compiles to 
native machine code with no interpreter overhead and no GC pauses on the 
hot path. Python's interpreter cannot reliably guarantee sub-2ms latency. 
Same reasoning as using C for OS kernels — control where control matters most.

Q: What is the difference between L0, L1, and L2 cache?
A: L0 is exact SHA-256 hash match — identical queries. L1 is structural 
fingerprint — same question pattern with different numbers, like SQL prepared 
statements. L2 is semantic similarity — same meaning, different words, using 
vector embeddings and Qdrant ANN search. Each layer handles progressively 
more varied forms of redundancy.

Q: Why PromptZones?
A: Without zones, the compressor uses semantic scoring to decide what to 
keep. A system directive like "Always respond in JSON" might score as 
irrelevant to a specific query and get dropped. Then the LLM stops returning 
JSON and the application breaks. PromptZones prevents this structurally — 
system directives are extracted at the Gate level by reading message format, 
before any ML runs. The compressor never sees them.

Q: How is this different from GPTCache?
A: GPTCache is one stage of Hermes — just the semantic cache layer. Hermes 
adds four more stages: classifier cascade for routing, prompt compressor with 
protected zones, Thompson Sampling router that learns optimal tier selection, 
and feedback kernel with PID-controlled threshold adaptation. GPTCache uses 
static threshold. Hermes adapts its threshold using a PID controller.

Q: Why Thompson Sampling for routing?
A: Routing is a sequential decision problem under uncertainty. I need to 
balance exploring cheaper tiers against exploiting tiers that work. Thompson 
Sampling handles this using Beta distributions and Bayesian updating — 
mathematically sound, within third-year probability syllabus, learns 
continuously without labeled training data.

Q: Why a PID controller for cache threshold?
A: Cache hit rate is a system state I want to maintain at a target value. 
Traffic patterns disturb it away from that target. A PID controller is the 
classical tool for maintaining target state under disturbance — same math 
used in thermostats and aircraft autopilots. I applied it to cache threshold 
adaptation. Implemented in 50 lines of Python.

Q: What happens if quality scorer is wrong?
A: If scorer is inaccurate, Thompson Sampling learns wrong routing policies 
confidently. Fix is two-part: multi-signal scorer where no single signal 
dominates, and a confidence floor — if signals conflict (semantic similarity 
high but structural validators fail), scorer reports low confidence and 
bandit does NOT update. Abstaining from learning when uncertain is more 
sophisticated than learning from wrong data.

Q: Why tag-based cache invalidation?
A: Without it, when RBI changes repo rate, every cached response referencing 
repo rate silently returns stale data forever. Tag-based invalidation solves 
this at write time — tag the facts a response depends on when caching, 
invalidate by tag when facts change. This is cache coherence — same principle 
that keeps CPU cache layers consistent — applied to financial knowledge.

---

## WHAT TO TELL CLAUDE IN A NEW SESSION

Paste this entire document and say:

"I am building the Hermes project. Read this PROGRESS.md carefully.
Week 1 is complete and verified working. I need to build Week 2 next:
the Semantic Cache in pipeline/cache/semantic_cache.py.
Write the complete file with full comments. Also write 
pipeline/cache/tag_store.py for tag-based invalidation.
Explain what embeddings are, what cosine similarity is, and what 
Qdrant is before giving the code."