import numpy as np
import tiktoken
from sentence_transformers import SentenceTransformer

from hro import HermesRequestObject
from compressor.knapsack import greedy_knapsack, compute_token_budget, rank_sentences


class Compressor:
    """
    Prompt compression stage running prior to LLM routing.
    Operates using a 0-1 greedy knapsack algorithm targeting the `conversation_history`.
    """
    def __init__(self):
        # Load the precise tokenizer used by standard LLMs (like OpenAI/Llama variants)
        self.encoder = tiktoken.get_encoding("cl100k_base")
        
        # Load embedding model to determine semantic relevance of history prior to dropping it
        # Note: Reuses the exact same model architecture as the semantic cache but instantiated locally
        self.embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        self._ready = True

    def count_tokens(self, text) -> int:
        """
        Determines exactly how many tokens a piece of text consumes.
        """
        if not text:
            return 0
        if isinstance(text, list):
            text = "\n".join(str(s) for s in text if s is not None)
        elif not isinstance(text, str):
            text = str(text)
        return len(self.encoder.encode(text))

    def compress(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Compresses the `conversation_history` zone while strictly ensuring that the
        `system_directives` and `current_query` remain COMPLETELY UNTOUCHED.
        
        Uses semantic relevance (cosine similarity) mapped sequentially to a 
        budgeted knapsack algorithm to maximize context retrieval under restricted token parameters.
        """
        # Safety: ensure all zones are never None
        if hro.prompt_zones is None:
            from hro import PromptZones
            hro.prompt_zones = PromptZones()
        
        if hro.prompt_zones.conversation_history is None:
            hro.prompt_zones.conversation_history = []
        
        if hro.prompt_zones.system_directives is None:
            hro.prompt_zones.system_directives = []
        
        if hro.prompt_zones.current_query is None:
            hro.prompt_zones.current_query = ""

        # Safely convert all history entries to strings
        # Entries could be dicts, None, or other types depending on 
        # how the HRO was constructed
        safe_history = [
            str(entry) for entry in hro.prompt_zones.conversation_history 
            if entry is not None
        ]
        hro.prompt_zones.conversation_history = safe_history

        # Read the segmented zones. 
        # CRITICAL PROTECTION: sys_dir and cur_query are extracted here and NEVER passed to the knapsack
        sys_dir = hro.prompt_zones.system_directives
        conv_hist = hro.prompt_zones.conversation_history
        cur_query = hro.prompt_zones.current_query

        # 1. Provide an original token count baseline across ALL zones
        sys_tokens = self.count_tokens(sys_dir)
        cur_query_tokens = self.count_tokens(cur_query)
        hist_tokens_list = [self.count_tokens(sentence) for sentence in conv_hist]
        hist_total_tokens = sum(hist_tokens_list)
        
        hro.token_count_original = sys_tokens + hist_total_tokens + cur_query_tokens
        
        # 2. Fast exit if there's nothing to compress in the history
        if not conv_hist or hist_total_tokens == 0:
            hro.token_count_final = hro.token_count_original
            hro.compression_ratio = 1.0
            return hro

        # 3. Retrieve or establish Query Embedding
        if not hro.embedding:
            # If previous stages bypassed embedding, embed exactly the active user query
            hro.embedding = self.embedder.encode(cur_query).tolist()
            
        q_emb = np.array(hro.embedding)
        q_norm = np.linalg.norm(q_emb)
        if q_norm == 0:
            q_norm = 1.0 # Guard against division by zero

        # 4. Embed history sentences and calculate Cosine Relevance relative to the Current Query
        relevance_scores = []
        hist_embeddings = self.embedder.encode(conv_hist)
        for i, h_emb in enumerate(hist_embeddings):
            h_norm = np.linalg.norm(h_emb)
            if h_norm == 0:
                relevance_scores.append(0.0)
            else:
                sim = np.dot(h_emb, q_emb) / (h_norm * q_norm)
                relevance_scores.append(float(sim))

        # 5. Token metrics were aggregated earlier in hist_tokens_list
        # 6. Apply budget calculations dynamically 
        token_budget = compute_token_budget(hist_total_tokens)

        # 7. Knapsack: maximize relevance within token budget cleanly
        selected_history = greedy_knapsack(
            sentences=conv_hist,
            relevance_scores=relevance_scores,
            token_counts=hist_tokens_list,
            token_budget=token_budget
        )

        # 8. Override the history directly into the segmented PromptZones
        # ONLY the history receives update; the system and query scopes remain pure.
        hro.prompt_zones.conversation_history = selected_history
        
        # 9. Aggregate final token count safely post-compression
        final_hist_tokens = sum(self.count_tokens(sentence) for sentence in selected_history)
        hro.token_count_final = sys_tokens + final_hist_tokens + cur_query_tokens
        
        # 10. Record how effectively the reduction operated for Dashboard Tracking
        # Default safety wrapper to 1.0 to prevent zero division
        if hro.token_count_original > 0:
            hro.compression_ratio = hro.token_count_final / hro.token_count_original
        else:
            hro.compression_ratio = 1.0

        return hro

    def is_ready(self) -> bool:
        """
        Validates model initialization properly bootstrapped.
        """
        return self._ready

if __name__ == "__main__":
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
    from hro import HermesRequestObject, PromptZones
    
    print("Testing Compressor self-test...")
    
    comp = Compressor()
    hro = HermesRequestObject()
    hro.raw_prompt = "What is EMI?"
    hro.prompt_zones = PromptZones(
        system_directives=["You are a finance assistant."],
        conversation_history=[
            "user: What is a home loan?",
            "assistant: A home loan is a secured loan for property purchase.",
            "user: What is the interest rate?",
            "assistant: Home loan rates in India range from 8.5% to 10.5%.",
            "user: What documents are needed?",
            "assistant: You need income proof, identity proof, property documents.",
        ],
        current_query="What is EMI?"
    )
    
    original_directives = hro.prompt_zones.system_directives.copy()
    original_query = hro.prompt_zones.current_query
    
    result = comp.compress(hro)
    
    # Critical safety checks
    assert result.prompt_zones.system_directives == original_directives, \
        "CRITICAL FAIL: system_directives were modified"
    assert result.prompt_zones.current_query == original_query, \
        "CRITICAL FAIL: current_query was modified"
    assert 0.0 < result.compression_ratio <= 1.0, \
        f"FAIL: compression_ratio out of range: {result.compression_ratio}"
    
    print(f"  Original tokens: {result.token_count_original}")
    print(f"  Final tokens: {result.token_count_final}")
    print(f"  Compression ratio: {result.compression_ratio:.2f}")
    print(f"  System directives: PROTECTED (unchanged)")
    print(f"  Current query: PROTECTED (unchanged)")
    print("  ALL SELF-TESTS PASSED")
