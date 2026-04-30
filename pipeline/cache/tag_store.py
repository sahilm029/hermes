import redis
from typing import List

class TagStore:
    """
    Manages tag-based cache invalidation for the semantic cache.
    When a financial fact changes (e.g., RBI updates repo rate), all cached
    responses that depend on that fact must be marked stale to ensure correctness.
    """
    
    def __init__(self, redis_url: str):
        """
        Initializes the TagStore with a Redis connection.
        Injects the Redis client dependency using the provided connection string.
        
        Args:
            redis_url: The connection string for the Redis instance.
        """
        self.redis_client = redis.from_url(redis_url, decode_responses=True)
        self.prefix = "hermes:"
        self.stale_set_key = f"{self.prefix}stale_points"

    def _get_tag_key(self, tag: str) -> str:
        """
        Helper method to format the tag key with the required "hermes:" prefix.
        This exists to avoid collision with other potential Redis users.
        """
        return f"{self.prefix}tag:{tag}"

    def add_tags(self, point_id: str, tags: list[str]) -> None:
        """
        Associates a cache point ID with a list of tags.
        This is used to remember which cached responses depend on which facts.
        Stores mapping tag -> set of point_ids in Redis using SADD.
        
        Args:
            point_id: The ID of the cached point.
            tags: A list of tags (financial facts) associated with the point.
        """
        pipeline = self.redis_client.pipeline()
        for tag in tags:
            tag_key = self._get_tag_key(tag)
            pipeline.sadd(tag_key, point_id)
        pipeline.execute()

    def get_points_for_tag(self, tag: str) -> list[str]:
        """
        Retrieves all point IDs associated with a specific tag.
        This lets the system find all cached responses that depend on a given fact.
        Returns all point_ids tagged with this tag using SMEMBERS.
        
        Args:
            tag: The tag to query.
            
        Returns:
            A list of point IDs.
        """
        tag_key = self._get_tag_key(tag)
        points = self.redis_client.smembers(tag_key)
        return list(points)

    def invalidate_tag(self, tag: str) -> int:
        """
        Marks all points with the given tag as stale.
        This is called when a financial fact changes, invalidating dependent cached responses.
        Stores stale point_ids in the Redis set "stale_points".
        
        Args:
            tag: The tag that has been invalidated.
            
        Returns:
            The number of points marked as stale.
        """
        points = self.get_points_for_tag(tag)
        if not points:
            return 0
            
        self.redis_client.sadd(self.stale_set_key, *points)
        return len(points)

    def is_stale(self, point_id: str) -> bool:
        """
        Checks if a given point ID has been marked as stale.
        This is used before returning a cached response to ensure it hasn't been invalidated.
        Checks if a point_id is in the "stale_points" set.
        
        Args:
            point_id: The ID of the cached point to check.
            
        Returns:
            True if the point is stale, False otherwise.
        """
        return self.redis_client.sismember(self.stale_set_key, point_id)

    def clear_stale(self, point_id: str) -> None:
        """
        Removes a point ID from the stale points set.
        This should be called after a stale cache entry has been refreshed or recomputed
        against the latest valid facts.
        
        Args:
            point_id: The ID of the cached point to mark as fresh.
        """
        self.redis_client.srem(self.stale_set_key, point_id)
