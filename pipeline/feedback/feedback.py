from hro import HermesRequestObject, CacheTier
from feedback.quality_scorer import QualityScorer
from feedback.pid_controller import CacheThresholdPID
from feedback.cost_attribution import CostAttributionEngine

class FeedbackKernel:
    """
    The orchestrator module defining post-inference learning, metrics, and tuning execution.

    The sequence explicitly matters:
    We must evaluate HOW GOOD a response was (Job 1) BEFORE deciding to store it safely (Job 2). 
    We enforce updating routing behaviors via strict probabilistic math (Job 3), re-calibrate
    the cache sensitivity structurally (Job 4), and definitively book the financial savings (Job 5).
    """

    def __init__(self, semantic_cache, router):
        self.semantic_cache = semantic_cache
        self.router = router
        
        # Sub-modules
        self.quality_scorer = QualityScorer()
        self.pid = CacheThresholdPID(target_hit_rate=0.60)
        self.cost_attribution = CostAttributionEngine()
        
        # Running statistical tallies for PID triggering
        self.request_count = 0
        self.hit_count = 0

    def run(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Runs sequentially evaluating and adapting states directly following API LLM response delivery.
        """
        # =================================================================================
        # Job 1 — Quality scoring
        # Calculate exactly how 'accurate' and 'structurally valid' the LLM text output actually was.
        # Required first, as everything trailing hinges on these outcome metrics.
        # =================================================================================
        hro = self.quality_scorer.score(hro)

        # =================================================================================
        # Job 2 — Cache write 
        # Caches explicitly check the exact quality score. We intentionally NEVER cache
        # low-quality API returns. Storing "I don't know" functionally neuters the Cache.
        # Only stores on misses (hro.response_cached implicitly checked by ensuring it's a new call).
        # =================================================================================
        # Checks if cache responded natively. If cached, `hro.route_decision` and actual API calls are usually bypassed/empty.
        is_fresh_inference = hro.cache_tier == CacheTier.MISS
        
        if hro.quality_score >= 0.80 and is_fresh_inference:
            # Analyze text and generate corresponding knowledge context tags ("repo_rate", "emi", etc).
            fact_tags = self.semantic_cache.extract_fact_tags(hro.response)
            self.semantic_cache.write(hro, fact_tags)

        # =================================================================================
        # Job 3 — Thompson Sampling update 
        # Modifies router probability (Alpha/Beta Distribution properties)
        # CRITICAL SAFETY: Only triggers update if QualityScorer is highly confident! 
        # Conflicting signals -> Low Confidence -> No Bayesian modification (Abstains safely).
        # =================================================================================
        if hro.complexity_tier and hro.route_decision:
            self.router.bandit.update(
                complexity_tier=hro.complexity_tier.name,
                route_tier=hro.route_decision.name,
                quality_score=hro.quality_score,
                scorer_confidence=hro.quality_scorer_confidence
            )

        # =================================================================================
        # Job 4 — PID controller update
        # Adapts the actual Qdrant cosine boundary checks relative to organic pipeline traffic.
        # If hits are drifting away from target baseline (0.60), adjust threshold iteratively.
        # Batch checks in chunks of 10 requests to stabilize metric volatility reliably.
        # =================================================================================
        self.request_count += 1
        if hro.cache_tier != CacheTier.MISS:
            self.hit_count += 1
            
        if self.request_count % 10 == 0:
            current_hit_rate = self.hit_count / self.request_count
            # dt=10.0 representing arbitrarily 10 processing loops
            new_threshold = self.pid.update(current_hit_rate, dt=10.0)
            
            # Reattach dynamically mapped logic bounds directly into active semantic_cache state.
            self.semantic_cache.base_threshold = new_threshold

        # =================================================================================
        # Job 5 — Cost attribution
        # Triggers offline transactional commit recording analytics via DuckDB logging execution.
        # Yields precise financial and telemetry footprints cleanly for observability dashboards.
        # =================================================================================
        self.cost_attribution.record(hro)

        return hro