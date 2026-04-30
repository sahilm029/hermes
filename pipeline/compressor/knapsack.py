from typing import List, Tuple

"""
Knapsack approach to Prompt Compression.

The formal prompt compression problem is modeled as a 0-1 knapsack problem:
  maximize:   sum of relevance_scores[i] for selected sentences
  subject to: sum of token_counts[i] for selected sentences <= token_budget
  constraint: selected_i in {0, 1} (each sentence is either kept or dropped)

Exact 0-1 knapsack is NP-hard. However, in the context of prompt compression,
a greedy approximation is extremely fast and near-optimal in practice. 
By sorting sentences according to their "value density" (relevance per token)
and greedily picking the highest density items until the budget is exhausted,
we achieve O(n log n) performance suitable for real-time API interception.
"""

def compute_token_budget(total_tokens: int) -> int:
    """
    Determines the maximum allowed tokens after compression.
    Targets a 40% reduction (keeps 60% of tokens).
    Never compresses below 50 tokens to preserve baseline coherence.
    
    Args:
        total_tokens: Original number of tokens in the conversation history.
        
    Returns:
        Allowed token budget (int).
    """
    budget = int(total_tokens * 0.6)
    return max(budget, 50)

def rank_sentences(
    sentences: List[str],
    relevance_scores: List[float],
    token_counts: List[int]
) -> List[Tuple[int, float]]:
    """
    Ranks sentences by their value density (relevance score per token).
    
    Args:
        sentences: List of source sentences.
        relevance_scores: Cosine similarity of each sentence to the current query.
        token_counts: Number of tokens in each sentence.
        
    Returns:
        A list of tuples (original_index, ratio), sorted descending by ratio.
    """
    ranked_items = []
    
    for i in range(len(sentences)):
        # Calculate ratio, using max(..., 1) to prevent division by zero
        # for sentences evaluated at 0 tokens (e.g., whitespace).
        ratio = relevance_scores[i] / max(token_counts[i], 1)
        ranked_items.append((i, ratio))
        
    # Sort descending by value density ratio
    ranked_items.sort(key=lambda item: item[1], reverse=True)
    return ranked_items

def greedy_knapsack(
    sentences: List[str],
    relevance_scores: List[float],
    token_counts: List[int],
    token_budget: int
) -> List[str]:
    """
    Selects a subset of sentences maximizing relevance while strictly adhering 
    to the token budget. 
    
    Complexity Analysis:
    - Time Complexity: O(n log n) primarily due to sorting the value densities.
      The selection loop and order reconstruction are O(n).
    - Space Complexity: O(n) to store indices and ratios.
    
    Args:
        sentences: Text strings to evaluate.
        relevance_scores: Associated score (like semantic similarity) per sentence.
        token_counts: Token weight/cost per sentence.
        token_budget: Maximum allowed total token sum.
        
    Returns:
        List of selected sentences, strictly maintaining their ORIGINAL ORDER 
        from the input list to preserve reading coherence.
    """
    total_tokens = sum(token_counts)
    
    # If it all fits natively, don't execute any exclusions
    if total_tokens <= token_budget:
        return sentences[:]
        
    ranked = rank_sentences(sentences, relevance_scores, token_counts)
    
    selected_indices = set()
    current_tokens_used = 0
    
    for original_idx, _ in ranked:
        t_count = token_counts[original_idx]
        
        # Sentences with zero tokens string are strictly free and always included
        if t_count == 0:
            selected_indices.add(original_idx)
        # Add to knapsack if constraint holds
        elif current_tokens_used + t_count <= token_budget:
            selected_indices.add(original_idx)
            current_tokens_used += t_count
            
    # Yield output sentences safely reconstructed in their original chronological order
    selected_sentences = [
        sentences[i] for i in range(len(sentences)) if i in selected_indices
    ]
    
    return selected_sentences
