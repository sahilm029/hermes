import os
import time
import uuid
import duckdb

from hro import HermesRequestObject


class CostAttributionEngine:
    """
    Records and queries cost savings attributed to specific features and users.
    
    Why DuckDB over SQLite here?
    DuckDB is a columnar, in-process analytical database.
    SQLite is row-oriented — great for point lookups (OLTP), but slow for aggregating 
    large datasets. Cost attribution is inherently analytical (OLAP) — requiring operations 
    like SUM, AVG, and GROUP BY across millions of events. A columnar engine like DuckDB 
    processes these vector aggregations exponentially faster without needing a standalone server.
    """

    def __init__(self, db_path: str = "data/hermes_costs.duckdb"):
        """
        Initializes the Cost Attribution Engine and ensures the DB structure exists.
        """
        self.db_path = db_path
        
        # Ensure the target directory for the database physically exists
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        
        # Establish connection. DuckDB naturally persists state to the file path.
        self.conn = duckdb.connect(self.db_path)
        
        # Enforce schemas matching the statistical telemetry payloads cleanly
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS cost_events (
                request_id VARCHAR,
                timestamp DOUBLE,
                source_feature VARCHAR,
                source_user_id VARCHAR,
                cache_tier VARCHAR,
                route_decision VARCHAR,
                cost_actual_usd DOUBLE,
                cost_counterfactual_usd DOUBLE,
                cost_saved_usd DOUBLE,
                token_count_original INTEGER,
                token_count_final INTEGER,
                compression_ratio DOUBLE,
                quality_score DOUBLE,
                latency_ms DOUBLE
            )
        """)

    def record(self, hro: HermesRequestObject) -> None:
        """
        Inserts a completed pipeline run into the attribution engine.
        Uses pure parameterized inputs to safeguard against SQL formatting injections.
        """
        # Safely extract enums into raw string representations
        cache_tier_str = getattr(hro, "cache_tier", "UNKNOWN")
        if hasattr(cache_tier_str, "name"):
            cache_tier_str = cache_tier_str.name
            
        route_decision_str = getattr(hro, "route_decision", "UNKNOWN")
        if hasattr(route_decision_str, "name"):
            route_decision_str = route_decision_str.name

        # Extract attributes handling any missing fallbacks for system variance
        req_id = getattr(hro, "id", str(uuid.uuid4()))
        timestamp = getattr(hro, "timestamp", time.time())
        source_feature = getattr(hro, "source_feature", "general_chat")
        source_user_id = getattr(hro, "source_user_id", "anonymous")
        latency = getattr(hro, "latency_ms", 0.0)
        
        # Parameterized query natively handles type conversions securely
        self.conn.execute(
            """
            INSERT INTO cost_events VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                req_id,
                timestamp,
                source_feature,
                source_user_id,
                cache_tier_str,
                route_decision_str,
                getattr(hro, "cost_actual_usd", 0.0),
                getattr(hro, "cost_counterfactual_usd", 0.0),
                getattr(hro, "cost_saved_usd", 0.0),
                getattr(hro, "token_count_original", 0),
                getattr(hro, "token_count_final", 0),
                getattr(hro, "compression_ratio", 1.0),
                getattr(hro, "quality_score", 0.0),
                latency
            )
        )

    def total_saved(self, source_feature: str = None) -> float:
        """
        Retrieves the aggregate sum of historically avoided LLM API costs.
        
        Args:
            source_feature: Optional. Filter savings restricted ONLY to this feature context.
            
        Returns:
            float: Precise dollar volume purely skipped.
        """
        if source_feature:
            res = self.conn.execute(
                "SELECT SUM(cost_saved_usd) FROM cost_events WHERE source_feature = ?", 
                (source_feature,)
            ).fetchone()[0]
        else:
            res = self.conn.execute(
                "SELECT SUM(cost_saved_usd) FROM cost_events"
            ).fetchone()[0]
            
        return float(res) if res is not None else 0.0

    def summary_by_feature(self) -> list[dict]:
        """
        Yields an analytical dimensional matrix querying metrics dynamically 
        grouped around the requesting features. Excellent for observing 
        which frontend components are the most optimized / most expensive.
        """
        query = """
            SELECT 
                source_feature, 
                COUNT(*) as request_count,
                SUM(cost_saved_usd) as total_saved,
                AVG(quality_score) as avg_quality,
                AVG(latency_ms) as avg_latency
            FROM cost_events 
            GROUP BY source_feature
        """
        cursor = self.conn.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        # Pack standard lists back into dict maps
        results = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return results

    def summary_by_cache_tier(self) -> list[dict]:
        """
        Yields an analytical matrix grouped purely around the Cache outcomes,
        detailing precisely which caching layer catches traffic effectively.
        """
        query = """
            SELECT 
                cache_tier,
                COUNT(*) as request_count,
                SUM(cost_saved_usd) as total_saved
            FROM cost_events
            GROUP BY cache_tier
        """
        cursor = self.conn.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        results = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return results
