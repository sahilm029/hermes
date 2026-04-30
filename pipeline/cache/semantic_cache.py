import time
import uuid
from typing import List, Dict

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from sentence_transformers import SentenceTransformer

from hro import HermesRequestObject, CacheTier
from cache.tag_store import TagStore

def mask_sensitive_data(text: str) -> str:
    import re
    # Mask 16-digit card numbers
    text = re.sub(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b', 
                  '**** **** **** ****', text)
    # Mask Aadhaar (12 digits in groups of 4)
    text = re.sub(r'\b\d{4}\s\d{4}\s\d{4}\b', '**** **** ****', text)
    # Mask PAN (AAAAA0000A format)
    text = re.sub(r'\b[A-Z]{5}\d{4}[A-Z]\b', 'XXXXX0000X', text)
    # Mask phone numbers
    text = re.sub(r'\b[6-9]\d{9}\b', '**********', text)
    return text

class SemanticCache:
    """
    Layer 2 (L2) Semantic Cache.
    Runs after L0 (exact match) and L1 (fingerprint match) cache misses.
    Embeds the user's query into a 384-dimensional vector and searches Qdrant
    for semantically similar previous responses. If a sufficiently similar match
    is found, returns it to avoid expensive LLM API calls.
    """

    def __init__(self, qdrant_url: str, collection_name: str, redis_url: str):
        """
        Initializes the Semantic Cache logic.

        Args:
            qdrant_url: Connection string for Qdrant vector DB.
            collection_name: Name of the Qdrant collection to operate on.
            redis_url: Connection string for Redis (used by TagStore).
        """
        self.collection_name = collection_name
        self.base_threshold = 0.85
        self.hit_count = 0
        self.miss_count = 0

        # 1. Load the sentence-transformers model on CPU
        # all-MiniLM-L6-v2 produces 384-dimensional vectors, optimized for fast CPU inference.
        self.model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")

        # 2. Initialize QdrantClient
        self.qdrant = QdrantClient(url=qdrant_url)

        # 3. Create Qdrant collection if it does not exist
        try:
            self.qdrant.get_collection(collection_name=self.collection_name)
        except Exception:
            # If get_collection raises an exception, the collection usually does not exist.
            # Create a 384-dimensional vector collection using Cosine distance.
            if not self.qdrant.collection_exists(self.collection_name):
                self.qdrant.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE),
                )

        # 4. Initialize TagStore for stale checking
        self.tag_store = TagStore(redis_url=redis_url)

    def lookup(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Looks up a query in the semantic cache.
        If a similar query is found and is not stale, populates the HRO with the cached response
        and marks the cache tier as L2_SEMANTIC.
        """
        hro.normalized_prompt = mask_sensitive_data(hro.normalized_prompt)
        
        # 1. Embed the normalized prompt
        # encode() returns a numpy array. We convert to list[float] for storage.
        embedding = self.model.encode(hro.normalized_prompt).tolist()
        
        # 2. Store the embedding in HRO for reuse downstream
        hro.embedding = embedding

        # 3. Search Qdrant top-3 nearest neighbors
        search_result = self.qdrant.search(
            collection_name=self.collection_name,
            query_vector=embedding,
            limit=3
        )

        # If no results found in collection
        if not search_result:
            self.miss_count += 1
            return hro

        best_match = search_result[0]
        score = best_match.score
        point_id = str(best_match.id)

        # 4. Compute dynamic threshold
        # Strict for calculations/numbers, loose for conceptual explanations.
        threshold = self.base_threshold
        norm_prompt_lower = hro.normalized_prompt.lower()
        
        if any(term in norm_prompt_lower for term in ["calculate", "emi", "%"]):
            threshold += 0.05
        if any(term in norm_prompt_lower for term in ["what is", "define", "explain"]):
            threshold -= 0.08

        # 5. Check top result similarity score against dynamic threshold
        if score >= threshold:
            # 6. If hit: check if the matched point is stale (invalidated by financial fact updates)
            if self.tag_store.is_stale(point_id):
                # Stale points are treated as cache misses so they can be recomputed.
                self.miss_count += 1
                return hro

            # 7. Valid hit: populate HRO
            hro.cache_tier = CacheTier.L2_SEMANTIC
            hro.cache_similarity_score = score
            if best_match.payload:
                hro.response = best_match.payload.get("response", "")
            
            self.hit_count += 1
        else:
            # Similarity wasn't high enough
            self.miss_count += 1

        # 8. Return hro in all cases
        return hro

    def write(self, hro: HermesRequestObject, fact_tags: List[str]) -> None:
        """
        Writes a newly generated LLM response into the Qdrant semantic cache.
        Also registers the dependencies (fact_tags) in TagStore to enable later invalidation.
        """
        # Ensure we have an embedding and a response to cache
        if not hro.embedding or not hro.response:
            return

        point_id = str(uuid.uuid4())
        
        safe_prompt = mask_sensitive_data(hro.normalized_prompt)

        # Store in Qdrant
        payload = {
            "response": hro.response,
            "fact_tags": fact_tags,
            "written_at": time.time(),
            "normalized_prompt": safe_prompt
        }

        self.qdrant.upsert(
            collection_name=self.collection_name,
            points=[
                PointStruct(
                    id=point_id,
                    vector=hro.embedding,
                    payload=payload
                )
            ]
        )

        # Record mapping in TagStore to track dependencies
        if fact_tags:
            self.tag_store.add_tags(point_id, fact_tags)

    def extract_fact_tags(self, response: str) -> List[str]:
        """
        Analyzes an LLM response and extracts financial entities it depends on.
        This provides a basic mechanism to label caches with the specific facts
        they contain, supporting targeted invalidation later.
        """
        tags = set()
        resp_lower = response.lower()

        if "repo rate" in resp_lower:
            tags.add("repo_rate")
        if "rbi" in resp_lower:
            tags.add("rbi_policy")
        if "emi" in resp_lower:
            tags.add("emi_calculation")
        if "cibil" in resp_lower:
            tags.add("cibil_score")
        if "inflation" in resp_lower:
            tags.add("inflation")

        return list(tags)

    def is_ready(self) -> bool:
        """
        Checks if the Semantic Cache is fully initialized and the embedding model is loaded.
        """
        return hasattr(self, "model") and self.model is not None

    def stats(self) -> Dict[str, float]:
        """
        Returns runtime statistics for monitoring hit rates and size of the semantic cache.
        """
        try:
            collection_info = self.qdrant.get_collection(self.collection_name)
            col_size = collection_info.points_count
        except Exception:
            col_size = 0

        return {
            "hit_count": self.hit_count,
            "miss_count": self.miss_count,
            "collection_size": col_size
        }