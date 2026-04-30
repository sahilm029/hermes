import re
import numpy as np
from sentence_transformers import SentenceTransformer

from hro import HermesRequestObject


class QualityScorer:
    """
    Multi-Signal Quality Scorer for the Feedback Kernel.
    
    Evaluates the quality of LLM responses using three independent signals.
    No single signal dictates the absolute truth.
    - If all signals agree, confidence is High.
    - If signals conflict (e.g., Semantic Relevance is high because the model repeated the prompt,
      but Structural Validators fail because no numbers were returned for an EMI calculation),
      the variance increases, dragging the Confidence Score down.
      
    Low confidence triggers the Bandit router to skip policy updates entirely.
    Abstaining from learning bad/uncertain data is far superior to learning from garbage.
    """

    def __init__(self):
        # We again reuse the standardized MiniLM model to embed the generated responses.
        self.embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        self._ready = True

        # =========================================================================
        # Structural Validators Mapping
        # Hardcoded constraints defining what constitutes a structurally valid 
        # answer per specific query intent domain.
        # =========================================================================
        self.validators = {
            "emi_calculation": [
                # Needs numeric digits somewhere
                lambda r: bool(re.search(r'\d', r)),
                # Needs financial contextual nouns
                lambda r: any(w in r.lower() for w in ["emi", "monthly", "₹", "rupee", "rs"]),
                # Needs minimum effort text volume
                lambda r: len(r) > 20
            ],
            "factual_definition": [
                # Must be moderately detailed natively (over 10 words)
                lambda r: len(r.split()) > 10,
                # Shouldn't be an early-exit refusal
                lambda r: not r.lower().lstrip().startswith("i don't"),
                lambda r: not r.lower().lstrip().startswith("i cannot")
            ],
            "regulatory": [
                # Must reference governing body or standards
                lambda r: any(kw in r.lower() for kw in ["rbi", "sebi", "regulation", "guideline", "fema", "act "]),
                # Must be highly detailed inherently for a regulatory response
                lambda r: len(r) > 50
            ],
            "general": [
                lambda r: len(r) > 10,
                lambda r: not r.lower().lstrip().startswith("i don't")
            ]
        }

        # Constant refusal footprints
        self.refusal_phrases = [
            "i don't know", "i cannot", "as an ai", 
            "i'm not sure", "i am not able", "i am sorry"
        ]

    def _detect_query_type(self, current_query: str) -> str:
        """Heuristically detects which structural validator array applies."""
        q = current_query.lower()
        if "emi" in q or "calculate" in q:
            return "emi_calculation"
        elif any(kw in q for kw in ["rbi", "sebi", "regulation", "guideline"]):
            return "regulatory"
        elif any(kw in q for kw in ["what is", "define", "explain"]):
            return "factual_definition"
        else:
            return "general"

    def score(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Calculates holistic quality parameters returning scores natively mapped onto HRO.
        """
        response_text = hro.response
        if not response_text:
            hro.quality_score = 0.0
            hro.quality_scorer_confidence = 1.0 # Confident failure
            return hro

        query_type = self._detect_query_type(hro.prompt_zones.current_query)

        # =========================================================
        # Signal 1: Semantic Relevance (Weight: 0.35)
        # =========================================================
        # Compares semantic cosine distance between User Query <> LLM Response
        # Weakness isolated: Fluent but wrong answers ("hallucinations") often score artificially high here.
        s1_score = 0.0
        if hro.embedding:
            q_emb = np.array(hro.embedding)
            r_emb = self.embedder.encode(response_text)
            
            q_norm = np.linalg.norm(q_emb)
            r_norm = np.linalg.norm(r_emb)
            
            if q_norm > 0 and r_norm > 0:
                s1_score = float(np.dot(q_emb, r_emb) / (q_norm * r_norm))
                
        # Cosine bounds (-1 to 1) clamped safely to (0 to 1)
        s1_score = max(0.0, min(1.0, s1_score))

        # =========================================================
        # Signal 2: Structural Validators (Weight: 0.45)
        # =========================================================
        # Executes boolean structural requirements matching the determined domain array.
        passed_rules = 0
        applicable_validators = self.validators.get(query_type, self.validators["general"])
        
        for rule in applicable_validators:
            if rule(response_text):
                passed_rules += 1
                
        s2_score = passed_rules / len(applicable_validators) if applicable_validators else 0.0

        # =========================================================
        # Signal 3: Refusal Detection (Weight: 0.20)
        # =========================================================
        # Explicit penalty applied for AI non-answers / safety refusals.
        resp_lower = response_text.lower()
        has_refusal = any(phrase in resp_lower for phrase in self.refusal_phrases)
        s3_score = 0.0 if has_refusal else 1.0

        # =========================================================
        # Determine Global Outputs
        # =========================================================
        quality_val = (s1_score * 0.35) + (s2_score * 0.45) + (s3_score * 0.20)
        
        # Scorer Confidence Formulation:
        # If signals [1.0, 1.0, 1.0], variance = 0 -> confidence = 1.0
        # If signals conflict: [0.9 (semantic), 0.0 (struct), 1.0 (refuse)], variance goes up.
        # Variance scalar * 4 roughly normalizes the penalty slope, bounded via min to never drop confidence fully negative.
        signal_array = [s1_score, s2_score, s3_score]
        variance = float(np.var(signal_array))
        
        scorer_confidence = 1.0 - min(variance * 4.0, 0.90)

        # Store arrays marking specific successful telemetry properties
        successful_signals = []
        if s1_score > 0.70: successful_signals.append("semantic_relevance")
        if s2_score > 0.70: successful_signals.append("structural_validators")
        if s3_score > 0.70: successful_signals.append("refusal_detection")

        # Natively map onto Pipeline transit object
        hro.quality_score = quality_val
        hro.quality_scorer_confidence = scorer_confidence
        hro.quality_signals = successful_signals

        return hro

    def is_ready(self) -> bool:
        """Indicates system fully booted."""
        return self._ready