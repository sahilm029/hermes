# main.py — Python Pipeline Entry Point
#
# This is the FastAPI server that receives HROs from the Gate (Go)
# after L0 and L1 cache misses.
#
# The pipeline runs four stages in sequence:
#   1. Semantic Cache (L2) — vector similarity search in Qdrant
#   2. Classifier — determines query complexity (SIMPLE/MEDIUM/COMPLEX)
#   3. Compressor — reduces token count in conversation_history
#   4. Router — selects cheapest LLM tier that can handle this query
#
# After the LLM responds, the Feedback Kernel runs:
#   5. Quality Scorer — evaluates response quality
#   6. Cache Writer — stores response in Qdrant with fact tags
#   7. Thompson Sampling update — improves routing decisions over time
#   8. PID Controller — adapts semantic cache threshold
#   9. Cost Attribution — records cost savings
#
# Each stage reads from the HRO and writes its output back to the HRO.
# Stages never call each other directly.
# This file is the only orchestrator.

import logging
import time
import os
import sys

# Force load .env immediately — before any other import
from dotenv import load_dotenv
_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.env')
load_dotenv(_env_path, override=True)

# Verify keys loaded
_groq_key = os.getenv('GROQ_API_KEY', '')
_gemini_key = os.getenv('GEMINI_API_KEY', '')
print(f"[STARTUP] GROQ key loaded: {bool(_groq_key)}, starts with: {_groq_key[:8] if _groq_key else 'EMPTY'}")
print(f"[STARTUP] GEMINI key loaded: {bool(_gemini_key)}")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from hro import HermesRequestObject, CacheTier, ComplexityTier, RouteTier, PromptZones

# Configure logging
# FORMAT: timestamp | level | message
# This format makes logs easy to grep and parse
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

# --- FastAPI app ---
app = FastAPI(
    title="Hermes Pipeline",
    description="LLM optimization pipeline — semantic cache, classifier, compressor, router",
    version="1.0.0",
)

# Allow the Gate (running on a different port) to call this service
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)


# --- Stage imports ---
# Each stage is imported from its own module.
# Right now these are stubs — we fill them in week by week.
# Importing them here means the pipeline fails fast on startup
# if any stage module has a syntax error.

# Week 2: Semantic Cache
from cache.semantic_cache import SemanticCache

# Week 3: Classifier
from classifier.classifier import Classifier

# Week 4: Compressor
from compressor.compressor import Compressor

# Week 5: Router
from router.router import Router

# Week 6: Feedback Kernel (imported inline in process() to avoid circular imports)

# Stage 0: Prompt Injection Detector
from injection.detector import PromptInjectionDetector


# --- Stage initialization ---
# Stages are initialized once at startup, not per request.
# Loading a ML model (DistilBERT, sentence-transformers) takes seconds.
# We do it once and reuse the loaded model for every request.
# This is called the "warm" state — models loaded, connections open.

class RequestTracker:
    def __init__(self):
        self.total_requests = 0
        self.hit_count = 0
        self.cost_saved_total = 0.0
        self.cost_actual_total = 0.0
        self.quality_scores = []
        self.latency_list = []
        self.tier_counts = {"TIER1": 0, "TIER2": 0, "TIER3": 0}
        self.cache_tier_counts = {"L0_EXACT": 0, "L1_FINGERPRINT": 0, "L2_SEMANTIC": 0, "MISS": 0}
        self.cost_history_data = []

    def record(self, hro):
        self.total_requests += 1
        if hro.cache_tier != CacheTier.MISS:
            self.hit_count += 1
            
        self.cost_saved_total += hro.cost_saved_usd
        self.cost_actual_total += hro.cost_actual_usd
        
        if hro.quality_score > 0:
            self.quality_scores.append(hro.quality_score)
        
        if hro.latency_actual_ms <= 5000:
            self.latency_list.append(hro.latency_actual_ms)
            
        self.tier_counts[hro.route_decision.value] = self.tier_counts.get(hro.route_decision.value, 0) + 1
        self.cache_tier_counts[hro.cache_tier.value] = self.cache_tier_counts.get(hro.cache_tier.value, 0) + 1
        
        unoptimized = self.cost_actual_total + self.cost_saved_total
        optimized = self.cost_actual_total
        
        self.cost_history_data.append({
            "request_num": self.total_requests,
            "optimized": optimized,
            "unoptimized": unoptimized
        })
        if len(self.cost_history_data) > 100:
            self.cost_history_data.pop(0)

    def get_stats(self):
        return {
            "cache_hit_rate": self.hit_count / self.total_requests if self.total_requests > 0 else 0.0,
            "total_requests": self.total_requests,
            "total_cost_saved_usd": self.cost_saved_total,
            "total_cost_actual_usd": self.cost_actual_total,
            "avg_quality_score": sum(self.quality_scores) / len(self.quality_scores) if self.quality_scores else 1.0,
            "avg_latency_ms": sum(self.latency_list) / len(self.latency_list) if self.latency_list else 0.0,
            "tier_distribution": self.tier_counts,
            "cache_tier_distribution": self.cache_tier_counts,
            "cost_history": self.cost_history_data,
        }

tracker = RequestTracker()

log.info("Initializing pipeline stages...")

detector = PromptInjectionDetector()

semantic_cache = SemanticCache(
    qdrant_url=os.getenv("QDRANT_URL", "http://localhost:6333"),
    collection_name="hermes_cache",
    redis_url=f"redis://{os.getenv('REDIS_ADDR', 'localhost:6379')}",
)

classifier = Classifier()

compressor = Compressor()

router = Router(
    groq_api_key=os.getenv("GROQ_API_KEY", ""),
    gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
    openai_api_key=os.getenv("OPENAI_API_KEY", ""),
)

log.info("All pipeline stages initialized")


# --- Routes ---

@app.post("/process")
async def process(hro_dict: dict):
    """
    Main pipeline endpoint. Called by the Gate on every L0/L1 cache miss.

    Receives: HRO as JSON dict from the Gate
    Returns:  Completed HRO as JSON dict with response filled in

    The Gate deserializes the returned JSON back into its Go HRO struct.
    """
    start_time = time.time()

    # Reconstruct HRO from the dict the Gate sent us
    hro = hro_from_dict(hro_dict)
    log.info(f"Received {hro}")

    try:
        # --- Stage 0: Security & Prompt Injection ---
        detection = detector.detect(hro.raw_prompt)
        
        if detection.risk.name == "MALICIOUS":
            hro.response = "Error: Prompt blocked by security policies."
            hro.latency_actual_ms = (time.time() - start_time) * 1000
            log.warning(f"Blocked malicious prompt: rules={detection.triggered_rules}")
            return hro.to_dict()
        elif detection.risk.name == "SUSPICIOUS":
            hro.quality_signals.append(f"security_flag_rules={','.join(detection.triggered_rules)}")
            log.info(f"Flagged suspicious prompt: rules={detection.triggered_rules}")

        # --- Stage 1: Semantic Cache (L2) ---
        # Embeds the query and searches Qdrant for similar cached responses.
        # If similarity score exceeds the dynamic threshold, return cached response.
        # Side effect: stores the embedding in hro.embedding for reuse by later stages.
        hro = semantic_cache.lookup(hro)

        if hro.cache_tier == CacheTier.L2_SEMANTIC:
            # Cache hit — skip all remaining stages
            hro.latency_actual_ms = (time.time() - start_time) * 1000
            estimated_tokens = (len(hro.normalized_prompt) + len(hro.response)) / 4.0
            hro.cost_saved_usd = estimated_tokens * (0.015 / 1000.0)
            log.info(f"[L2 HIT] {hro} latency={hro.latency_actual_ms:.0f}ms")
            tracker.record(hro)
            return hro.to_dict()

        # --- Stage 2: Classifier ---
        # Determines query complexity: SIMPLE, MEDIUM, or COMPLEX.
        # Uses a cascade: rules → DistilBERT → exemplar similarity.
        # Reuses hro.embedding — no recomputation.
        hro = classifier.classify(hro)
        log.info(
            f"Classified as {hro.complexity_tier.value} "
            f"(stage {hro.classifier_stage_used}, "
            f"score={hro.complexity_score:.2f})"
        )

        # --- Stage 3: Compressor ---
        # Reduces token count in conversation_history only.
        # Never touches system_directives or current_query.
        # Uses greedy knapsack optimization.
        hro = compressor.compress(hro)
        log.info(
            f"Compressed: {hro.token_count_original} → {hro.token_count_final} tokens "
            f"(ratio={hro.compression_ratio:.2f})"
        )

        # --- Stage 4: Router ---
        # Selects the cheapest LLM tier that can handle this complexity.
        # Uses Thompson Sampling to learn optimal routing over time.
        # Makes the actual LLM API call and fills in hro.response.
        hro = router.route_and_call(hro)
        log.info(
            f"Routed to {hro.route_decision.value} "
            f"(confidence={hro.router_confidence:.2f})"
        )

        # --- Stage 5: Feedback Kernel ---
        # Runs after response is received.
        # Scores quality, updates Thompson Sampling, adjusts PID threshold,
        # writes to semantic cache, attributes cost.
        hro = run_feedback_kernel(hro)
        
        hro.latency_actual_ms = (time.time() - start_time) * 1000
        estimated_tokens = (len(hro.normalized_prompt) + len(hro.response)) / 4.0
        hro.cost_saved_usd = estimated_tokens * (0.015 / 1000.0)
        tracker.record(hro)

    except Exception as e:
        # If any stage fails, log the error with the request ID for tracing
        # and re-raise so the Gate receives a 500 and can handle it
        log.error(f"Pipeline failed for request {hro.request_id[:8]}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    log.info(f"[COMPLETE] {hro} latency={hro.latency_actual_ms:.0f}ms")

    return hro.to_dict()


@app.get("/health")
async def health():
    """
    Health check endpoint.
    Returns 200 if the pipeline is running and all stages are initialized.
    """
    return {
        "status": "healthy",
        "service": "hermes-pipeline",
        "stages": {
            "semantic_cache": semantic_cache.is_ready(),
            "classifier": classifier.is_ready(),
            "compressor": compressor.is_ready(),
            "router": router.is_ready(),
        }
    }


@app.get("/stats")
async def stats():
    """
    Pipeline statistics for the dashboard.
    Returns current state of all stages.
    """
    stats_data = tracker.get_stats()
    stats_data.update({
        "semantic_cache": semantic_cache.stats(),
        "classifier": classifier.stats(),
        "router": router.stats(),
    })
    return stats_data


@app.post("/record")
async def record_hit(hro_dict: dict):
    """
    Endpoint for the Go Gate to asynchronously report L0 and L1 cache hits
    so the dashboard stats can track them properly.
    """
    try:
        hro = hro_from_dict(hro_dict)
        tracker.record(hro)
        return {"status": "recorded"}
    except Exception as e:
        log.error(f"Failed to record hit from gate: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# --- Helper functions ---

def hro_from_dict(data: dict) -> HermesRequestObject:
    """
    Reconstructs a Python HRO from the JSON dict sent by the Go Gate.

    The Gate serializes its Go HRO struct to JSON.
    This function deserializes that JSON back into a Python HRO dataclass.

    Field names match exactly between Go (snake_case json tags) and Python.
    """
    zones_data = data.get("prompt_zones", {})
    prompt_zones = PromptZones(
        system_directives=zones_data.get("system_directives", []),
        conversation_history=zones_data.get("conversation_history", []),
        current_query=zones_data.get("current_query", ""),
    )

    return HermesRequestObject(
        request_id=data.get("request_id", ""),
        timestamp=data.get("timestamp", 0.0),
        raw_prompt=data.get("raw_prompt", ""),
        normalized_prompt=data.get("normalized_prompt", ""),
        prompt_zones=prompt_zones,
        token_count_original=data.get("token_count_original", 0),
        token_count_final=data.get("token_count_final", 0),
        latency_budget_ms=data.get("latency_budget_ms", 800),
        source_feature=data.get("source_feature", ""),
        source_user_id=data.get("source_user_id", ""),
        cache_tier=CacheTier(data.get("cache_tier", "MISS")),
        complexity_tier=ComplexityTier(data.get("complexity_tier", "SIMPLE")),
        route_decision=RouteTier(data.get("route_decision", "TIER1")),
    )


def run_feedback_kernel(hro: HermesRequestObject) -> HermesRequestObject:
    """
    Feedback Kernel — runs after every successful LLM response.
    Built fully in Week 6. This stub logs and returns for now.
    """
    from feedback.feedback import FeedbackKernel
    kernel = FeedbackKernel(semantic_cache=semantic_cache, router=router)
    return kernel.run(hro)


# --- Entry point ---

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PIPELINE_PORT", "8000")),
        reload=True,
        log_level="info",
    )