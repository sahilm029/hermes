from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
import time
import uuid


# --- Enums ---
# These restrict fields to only valid values.
# CacheTier tells us which cache layer served the request (or if none did).
# ComplexityTier tells us how hard the query is (set by the Classifier).
# RouteTier tells us which LLM tier handled the request.

class CacheTier(Enum):
    L0_EXACT = "L0_EXACT"
    L1_FINGERPRINT = "L1_FINGERPRINT"
    L2_SEMANTIC = "L2_SEMANTIC"
    MISS = "MISS"


class ComplexityTier(Enum):
    SIMPLE = "SIMPLE"
    MEDIUM = "MEDIUM"
    COMPLEX = "COMPLEX"


class RouteTier(Enum):
    TIER1 = "TIER1"    # Groq free — Llama 3 8B — zero cost
    TIER2 = "TIER2"    # Gemini Flash / GPT-3.5 — cheap
    TIER3 = "TIER3"    # GPT-4o / Claude Sonnet — expensive, used sparingly


# --- PromptZones ---
# The Gate splits every incoming prompt into three zones before any ML runs.
# The Compressor is ONLY allowed to touch conversation_history.
# system_directives and current_query are immutable after Gate sets them.

@dataclass
class PromptZones:
    system_directives: List[str] = field(default_factory=list)
    conversation_history: List[str] = field(default_factory=list)
    current_query: str = ""


# --- HermesRequestObject (HRO) ---
# This is the central data structure of the entire system.
# Every incoming request is immediately converted into an HRO.
# Every stage reads from it and writes its output back to it.
# Stages never talk to each other directly — only through the HRO.
# This is the Intermediate Representation (IR) from compiler design.

@dataclass
class HermesRequestObject:

    # Identity — set by Gate on arrival
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)

    # Prompt data — set by Gate
    raw_prompt: str = ""
    normalized_prompt: str = ""
    prompt_zones: PromptZones = field(default_factory=PromptZones)
    token_count_original: int = 0
    token_count_final: int = 0

    # Embeddings — computed once by Semantic Cache, reused by all later stages
    # This is a list of 384 floats produced by sentence-transformers
    # Computing embeddings is expensive (~15ms) so we never compute twice
    embedding: List[float] = field(default_factory=list)

    # Stage outputs — each stage owns exactly one section
    cache_tier: CacheTier = CacheTier.MISS
    cache_similarity_score: float = 0.0
    complexity_score: float = 0.0
    complexity_tier: ComplexityTier = ComplexityTier.SIMPLE
    classifier_stage_used: int = 0       # 1=rules, 2=DistilBERT, 3=exemplar
    compression_ratio: float = 1.0       # 1.0 = no compression, 0.6 = 40% compressed
    route_decision: RouteTier = RouteTier.TIER1
    router_confidence: float = 0.0

    # Budget — Gate assigns this based on request source channel
    # Every stage checks remaining budget before running
    # If budget would be exceeded, stage marks itself SKIPPED and exits
    latency_budget_ms: int = 800
    latency_actual_ms: float = 0.0

    # Quality and feedback — set by Feedback Kernel after response returns
    quality_score: float = 0.0
    quality_scorer_confidence: float = 0.0
    quality_signals: List[str] = field(default_factory=list)

    # Cost tracking — every rupee attributed to its source
    cost_actual_usd: float = 0.0
    cost_counterfactual_usd: float = 0.0   # what it would have cost unoptimized
    cost_saved_usd: float = 0.0

    # Attribution — which feature and which user triggered this request
    source_feature: str = ""
    source_user_id: str = ""

    # Response
    response: str = ""
    response_cached: bool = False

    def to_dict(self) -> dict:
        """
        Serializes the HRO to a plain dictionary.
        Used when the Gate (Go) hands off to the Pipeline (Python) over HTTP.
        Two separate processes cannot share objects in memory — JSON is the bridge.
        """
        return {
            "request_id": self.request_id,
            "timestamp": self.timestamp,
            "raw_prompt": self.raw_prompt,
            "normalized_prompt": self.normalized_prompt,
            "cache_tier": self.cache_tier.value,
            "complexity_tier": self.complexity_tier.value,
            "route_decision": self.route_decision.value,
            "token_count_original": self.token_count_original,
            "token_count_final": self.token_count_final,
            "compression_ratio": self.compression_ratio,
            "cost_actual_usd": self.cost_actual_usd,
            "cost_saved_usd": self.cost_saved_usd,
            "latency_actual_ms": self.latency_actual_ms,
            "response": self.response,
            "response_cached": self.response_cached,
            "quality_score": self.quality_score,
            "source_feature": self.source_feature,
            "source_user_id": self.source_user_id,
        }

    def __repr__(self) -> str:
        """
        What prints when you do print(hro) during debugging.
        Shows only what matters: ID, which cache layer, which tier, money saved.
        """
        return (
            f"HRO(id={self.request_id[:8]}... "
            f"cache={self.cache_tier.value} "
            f"route={self.route_decision.value} "
            f"saved=${self.cost_saved_usd:.4f})"
        )