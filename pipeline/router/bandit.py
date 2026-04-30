import numpy as np
from collections import defaultdict
from typing import Tuple, Dict

class ThompsonSamplingRouter:
    """
    Implements Thompson Sampling — a Bayesian multi-armed bandit algorithm.
    
    Why Thompson Sampling?
    Routing represents a sequential decision problem under uncertainty. We must 
    balance exploration (trying cheaper tiers) against exploitation (using tiers 
    that historically work). Thompson Sampling handles this using Beta distributions 
    and Bayesian updating. 
    
    For every arm (a specific combination of complexity and routing tier), we 
    maintain a Beta(alpha, beta) distribution.
    - Alpha (α) = successful routings (quality score passed).
    - Beta (β) = failed routings (quality score failed).
    Prior starts at Beta(1, 1), representing a uniform, flat distribution (no belief).
    """

    def __init__(self, confidence_floor: float = 0.70):
        """
        Initializes the Bandit.
        
        Args:
            confidence_floor: The minimum confidence required from the Quality Scorer
                before we allow an update to occur. If the scorer signals conflict 
                (e.g., semantic similarity was high, but structural validators failed), 
                we abstain from learning. This prevents confidently learning wrong routing policies.
        """
        self.confidence_floor = confidence_floor
        
        # defaultdict allows automatically initializing missing keys with a fresh default Beta(1,1).
        # Key: tuple(complexity_tier, route_tier)
        # Value: dict{"alpha": float, "beta": float}
        self.distributions = defaultdict(lambda: {"alpha": 1.0, "beta": 1.0})
        
        # Hierarchy list sorted strictly by cost (cheapest to most expensive).
        self.route_tiers = ["TIER1", "TIER2", "TIER3"]

    def route(self, complexity_tier: str, query_category: str = "general") -> Tuple[str, float]:
        """
        Samples the Beta distributions corresponding to the current complexity state,
        trying to discover the most cost-effective tier capable of handling the query.
        
        Algorithm:
        1. Sample a distinct value from the Beta distribution of each tier.
        2. Look evaluating from cheapest -> most expensive.
        3. Pick the FIRST tier whose sample value clears 0.5.
        4. If none clear 0.5 (very bad luck or all historically fail), default to TIER3 
           as an un-optimized final fallback.
           
        Args:
            complexity_tier: The complexity assessed by Stage 1-3 classifiers (SIMPLE/MEDIUM/COMPLEX)
            query_category: Optional secondary axis for grouping parameters (future proofing)
            
        Returns:
            Tuple of (winning_route_tier: str, confidence_sample_value: float)
        """
        
        samples = {}
        for tier in self.route_tiers:
            # Construct dictionary mapping tuple.
            # Using just complexity_tier for now, matching core logic expectations.
            key = (complexity_tier, tier)
            dist = self.distributions[key]
            
            # Sample dynamically from current belief distribution.
            sampled_value = np.random.beta(dist["alpha"], dist["beta"])
            samples[tier] = sampled_value
            
        # Iterate in order of ascending cost
        for tier in self.route_tiers:
            if samples[tier] > 0.5:
                # First tier cheapest enough over the standard threshold threshold
                return tier, samples[tier]
                
        # Absolute fallback ensures pipeline doesn't break due to pessimistic probabilities
        fallback_tier = "TIER3"
        return fallback_tier, samples[fallback_tier]

    def update(
        self,
        complexity_tier: str,
        route_tier: str,
        quality_score: float,
        scorer_confidence: float,
        quality_threshold: float = 0.80
    ) -> None:
        """
        Performs Bayesian updating. Updates the prior beliefs based upon observed evidence 
        generated after the LLM completes inference.
        
        CRITICAL CHECK:
        Checks `scorer_confidence` against `self.confidence_floor` strictly.
        This prevents learning from hallucinated or conflicting validation signals. Let's say
        a user inputs random letters; the scorer will likely tank in confidence. If we update 
        Alpha/Beta on garbage inputs, we ruin the mathematical mapping globally.
        
        Args:
            complexity_tier: The complexity assessed prior to LLM run.
            route_tier: The tier actively routed to that returned the inferred result.
            quality_score: Final deterministic quality score of the result.
            scorer_confidence: Absolute certainty value indicating how reliable that score is.
            quality_threshold: Score needed to register as a boolean "Success" vs "Failure".
        """
        
        # 1. Guard against updating on fundamentally uncertain quality signals. 
        if scorer_confidence < self.confidence_floor:
            return  # Abstain gracefully. Do NOT pollute distributions.
            
        key = (complexity_tier, route_tier)
        
        # 2. Increment appropriate parameters based on empirical evidence
        # α (alpha) increments on success (moves peak mapping closer to 1.0)
        # β (beta) increments on failure (moves peak mapping closer to 0.0)
        if quality_score >= quality_threshold:
            self.distributions[key]["alpha"] += 1.0
        else:
            self.distributions[key]["beta"] += 1.0

    def get_distribution(self, complexity_tier: str, route_tier: str) -> Dict[str, float]:
        """
        Returns parameters defining the distribution and the current expected value.
        Expected value of a Beta distribution represents pure alpha / (alpha + beta).
        """
        key = (complexity_tier, route_tier)
        dist = self.distributions[key]
        
        alpha = dist["alpha"]
        beta = dist["beta"]
        expected_value = alpha / (alpha + beta)
        
        return {
            "alpha": alpha,
            "beta": beta,
            "expected_value": expected_value
        }

    def stats(self) -> Dict[str, Dict[str, float]]:
        """
        Aggregates statistical layouts of all arms inside the Bandit.
        Used primarily for Dashboard observability, showing which tiers
        the system prefers for distinct complexities at any given time.
        """
        stats_out = {}
        for key, dist in self.distributions.items():
            comp_tier, r_tier = key
            
            alpha = dist["alpha"]
            beta = dist["beta"]
            expected_value = alpha / (alpha + beta)
            
            # Format nicely as string keys `SIMPLE_TIER1`
            str_key = f"{comp_tier}_{r_tier}"
            stats_out[str_key] = {
                "alpha": alpha,
                "beta": beta,
                "expected": round(expected_value, 4)
            }
            
        return stats_out
