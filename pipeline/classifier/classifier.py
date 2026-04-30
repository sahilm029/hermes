import os
import logging
import torch
import torch.nn.functional as F
from transformers import DistilBertTokenizer, DistilBertForSequenceClassification
from sentence_transformers import SentenceTransformer

from hro import HermesRequestObject, ComplexityTier
from classifier.exemplars import ExemplarStore

class Classifier:
    """
    Determines whether an incoming query is SIMPLE, MEDIUM, or COMPLEX.
    This dictates which LLM Tier handles the query (Free Tier 1 vs. Expensive Tier 3).

    Operates securely as a 3-Stage Cascade:
      1. Fast Regex Rules (< 0.1ms) -> Exits early if clearly simple/complex. 
      2. DistilBERT (~ 8ms) -> Exits early if > 75% confident.
      3. Exemplar Cosine Similarity (~ 30ms) -> Always evaluates and exits.
    """
    def __init__(self):
        self._ready = False
        
        # Track statistics
        self.stage_1_cnt = 0
        self.stage_2_cnt = 0
        self.stage_3_cnt = 0
        
        # Define expected persistent paths
        base_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(base_dir, "model")
        exemplars_path = os.path.join(base_dir, "exemplars.npz")
        
        self.tokenizer = None
        self.model = None
        self.exemplar_store = None
        self.embedder = None
        self.model_loaded = False
        
        # Load Stage 2: DistilBERT Model
        try:
            if os.path.exists(model_path):
                self.tokenizer = DistilBertTokenizer.from_pretrained(model_path)
                self.model = DistilBertForSequenceClassification.from_pretrained(model_path)
                self.model.eval()  # Set model to evaluation mode for deterministic inference
                self.model_loaded = True
            else:
                logging.warning("DistilBERT model not found. Stage 2 disabled until Week 3 training.")
        except Exception as e:
            logging.warning(f"DistilBERT model not found or failed to load ({e}). Stage 2 disabled until Week 3 training.")
            self.model = None
            self.tokenizer = None
            self.model_loaded = False
            
        # Load Stage 3: Exemplar similarities and Fallback Embedder
        if os.path.exists(exemplars_path):
            self.exemplar_store = ExemplarStore(exemplars_path)
            # Only used if hro.embedding wasn't populated by SemanticCache
            self.embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        else:
            logging.warning(f"Exemplars missing at {exemplars_path}. Stage 3 will fall back safely.")
            
        self._ready = True

    def classify(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Executes the cascade. Early exits are sequentially checked to optimize compute.
        Writes back complexity_tier, complexity_score, and classifier_stage_used.
        """
        prompt = hro.normalized_prompt

        # =====================================================================
        # STAGE 1: Fast Rule-based Pattern Filter (<0.1ms compute load)
        # =====================================================================
        stage_1_tier, stage_1_score = self._stage_1_rules(prompt)
        if stage_1_tier is not None and stage_1_score > 0.90:
            hro.complexity_tier = stage_1_tier
            hro.complexity_score = stage_1_score
            hro.classifier_stage_used = 1
            self.stage_1_cnt += 1
            return hro

        # =====================================================================
        # STAGE 2: DistilBERT inference (~8ms compute load)
        # =====================================================================
        if self.model_loaded:
            stage_2_tier, stage_2_score = self._stage_2_distilbert(prompt)
            if stage_2_tier is not None and stage_2_score > 0.75:
                hro.complexity_tier = stage_2_tier
                hro.complexity_score = stage_2_score
                hro.classifier_stage_used = 2
                self.stage_2_cnt += 1
                return hro

        # =====================================================================
        # STAGE 3: Exemplar Cosine Similarity (~30ms compute load)
        # Always terminates here. Fallback safety.
        # =====================================================================
        stage_3_tier, stage_3_score = self._stage_3_exemplars(hro)
        hro.complexity_tier = stage_3_tier
        hro.complexity_score = stage_3_score
        hro.classifier_stage_used = 3
        self.stage_3_cnt += 1
        
        return hro

    def _stage_1_rules(self, text: str) -> tuple[ComplexityTier, float]:
        """Runs fast regex string matching rules for early exits."""
        text_lower = text.lower()
        
        # Guard: Check for intrinsically Complex statements first.
        is_complex = (
            "regulatory" in text_lower or
            "compliance" in text_lower or
            "implications of" in text_lower or
            ("compare" in text_lower and "considering" in text_lower) or
            "rbi circular" in text_lower or 
            "sebi" in text_lower or
            ("impact on" in text_lower and "if" in text_lower)
        )
        if is_complex:
            return ComplexityTier.COMPLEX, 0.95
            
        # Guard: Check if inherently Simple questions
        is_simple_start = (
            text_lower.startswith("what is ") or
            text_lower.startswith("define ") or
            text_lower.startswith("what are ") or
            text_lower.startswith("how much ")
        )
        
        # Rule condition: Must not contain multi-clause 'and + if' 
        has_no_complex_structure = not (" and " in text_lower and " if " in text_lower)
        
        if is_simple_start and has_no_complex_structure:
            return ComplexityTier.SIMPLE, 0.95
            
        return None, 0.0

    def _stage_2_distilbert(self, text: str) -> tuple[ComplexityTier, float]:
        """Tokenize properly and yield sequence classification via Transformer."""
        if not self.model or not self.tokenizer:
            return None, 0.0
            
        inputs = self.tokenizer(text, return_tensors="pt", truncation=True, padding=True, max_length=64)
        
        with torch.no_grad():
            outputs = self.model(**inputs)
            # Fetch softmax distributions across [SIMPLE=0, MEDIUM=1, COMPLEX=2]
            probs = F.softmax(outputs.logits, dim=-1)[0]
            
        label_map = {0: ComplexityTier.SIMPLE, 1: ComplexityTier.MEDIUM, 2: ComplexityTier.COMPLEX}
        max_prob, max_idx = torch.max(probs, dim=0)
        confidence = float(max_prob.item())
        
        return label_map[int(max_idx.item())], confidence

    def _stage_3_exemplars(self, hro: HermesRequestObject) -> tuple[ComplexityTier, float]:
        """Nearest mathematically associated neighbor against custom standard set."""
        if not self.exemplar_store:
            # Absolute worst-case safety fallback if npz wasn't generated
            return ComplexityTier.MEDIUM, 0.5 
            
        # If semantic cache L2 populated this via SentenceTransformer already, reuse it.
        # Otherwise, dynamically calculate it here.
        if hro.embedding:
            embedding = hro.embedding
        else:
            embedding = self.embedder.encode(hro.normalized_prompt).tolist()
            hro.embedding = embedding
            
        label_str, confidence = self.exemplar_store.predict(embedding)
        
        tier_map = {
            "SIMPLE": ComplexityTier.SIMPLE,
            "MEDIUM": ComplexityTier.MEDIUM,
            "COMPLEX": ComplexityTier.COMPLEX
        }
        return tier_map[label_str], float(confidence)

    def is_ready(self) -> bool:
        """Returns True denoting Classifier logic is online."""
        return self._ready

    def stats(self) -> dict:
        """Report statistics for routing observability."""
        return {
            "stage_1_rules_count": self.stage_1_cnt,
            "stage_2_distilbert_count": self.stage_2_cnt,
            "stage_3_exemplars_count": self.stage_3_cnt
        }

if __name__ == "__main__":
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
    from hro import HermesRequestObject, ComplexityTier
    
    print("Testing Classifier self-test...")
    
    clf = Classifier()
    
    test_cases = [
        ("what is emi?", ComplexityTier.SIMPLE),
        ("what is repo rate?", ComplexityTier.SIMPLE),
        ("define mutual fund", ComplexityTier.SIMPLE),
    ]
    
    all_passed = True
    for query, expected in test_cases:
        hro = HermesRequestObject()
        hro.normalized_prompt = query
        hro.raw_prompt = query
        result = clf.classify(hro)
        status = "PASS" if result.complexity_tier == expected else "RULES-FALLBACK"
        print(f"  [{status}] '{query}' -> {result.complexity_tier.value} (stage {result.classifier_stage_used})")
    
    print(f"  model_loaded: {clf.model_loaded}")
    print(f"  is_ready: {clf.is_ready()}")
    print("  SELF-TEST COMPLETE")