import os
import json
import time
import requests
import jwt
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

GATE_URL = "http://localhost:8080/chat"
JWT_SECRET = os.getenv("JWT_SECRET", "your-secret-here")

def generate_token():
    payload = {"sub": "benchmark_user"}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def send_query(query: str, token: str, user_id: str = "benchmark_user"):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"
    }
    payload = {
        "messages": [{"role": "user", "content": query}],
        "source_feature": "benchmark",
        "source_user_id": user_id
    }
    
    start_time = time.time()
    try:
        response = requests.post(GATE_URL, json=payload, headers=headers, timeout=30)
        end_time = time.time()
        
        if response.status_code != 200:
            print(f"Error: {response.status_code} - {response.text}")
            return None
            
        data = response.json()
        
        # Check if the cache tier comes back in headers or body
        cache_tier = response.headers.get("X-Hermes-Cache-Tier", data.get("cache_tier", "UNKNOWN"))
        latency_ms = response.headers.get("X-Hermes-Latency-Ms", (end_time - start_time) * 1000)
        cost_saved_usd = data.get("cost_saved_usd", 0.0)
        response_text = data.get("response", "")
        
        return {
            "query": query,
            "cache_tier": cache_tier,
            "latency_ms": float(latency_ms),
            "cost_saved_usd": float(cost_saved_usd),
            "response_length": len(response_text)
        }
    except Exception as e:
        print(f"Request failed: {e}")
        return None

def main():
    queries = []
    
    # 250 queries: "What is EMI?" (tests L0)
    queries.extend(["What is EMI?"] * 250)
    
    # 250 queries: variations of EMI question (tests L2)
    l2_variations = [
        "Explain EMI",
        "What does EMI mean?",
        "Define EMI",
        "What is equated monthly installment?"
    ]
    queries.extend([l2_variations[i % len(l2_variations)] for i in range(250)])
    
    # 250 queries: EMI calculation with different params (tests L1)
    X_vals = [10, 20, 30, 40, 50]
    Y_vals = [5, 10, 15, 20]
    Z_vals = [8, 8.5, 9, 9.5, 10]
    l1_queries = []
    idx = 0
    while len(l1_queries) < 250:
        x = X_vals[(idx // (len(Y_vals) * len(Z_vals))) % len(X_vals)]
        y = Y_vals[(idx // len(Z_vals)) % len(Y_vals)]
        z = Z_vals[idx % len(Z_vals)]
        l1_queries.append(f"Calculate EMI on {x} lakh for {y} years at {z}%")
        idx += 1
    queries.extend(l1_queries)
    
    # 250 queries: diverse finance questions
    diverse_questions = [
        "What is repo rate?", "What is CIBIL score?",
        "What is SIP?", "What is PPF?", "What is ELSS?",
        "What is NPS?", "What is mutual fund?", "What is NAV?",
        "What is home loan?", "What is personal loan?"
    ]
    queries.extend([diverse_questions[i % len(diverse_questions)] for i in range(250)])
    
    token = generate_token()
    results = []
    
    print(f"Starting benchmark with {len(queries)} queries...")
    
    for i, q in enumerate(queries):
        if i > 0 and i % 100 == 0:
            print(f"Processed {i}/{len(queries)} queries...")
            time.sleep(1.0) # sleep briefly to help rate-limits
        
        result = send_query(q, token, user_id=f"benchmark_user_{i % 50}")
        if result:
            results.append(result)
        time.sleep(0.01) # space requests slightly
            
    print(f"Completed {len(results)}/{len(queries)} queries.")
    
    if not results:
        print("No successful results. Exiting.")
        exit(1)
        
    # Process results
    total_queries = len(results)
    
    l0_hits = sum(1 for r in results if r["cache_tier"] == "L0_EXACT")
    l1_hits = sum(1 for r in results if r["cache_tier"] == "L1_FINGERPRINT")
    l2_hits = sum(1 for r in results if r["cache_tier"] == "L2_SEMANTIC")
    misses = sum(1 for r in results if r["cache_tier"] == "MISS")
    
    total_hits = l0_hits + l1_hits + l2_hits
    hit_rate = (total_hits / total_queries) * 100 if total_queries > 0 else 0
    total_cost_saved = sum(r["cost_saved_usd"] for r in results)
    
    all_latencies = [r["latency_ms"] for r in results]
    hit_latencies = [r["latency_ms"] for r in results if r["cache_tier"] != "MISS"]
    miss_latencies = [r["latency_ms"] for r in results if r["cache_tier"] == "MISS"]
    
    avg_latency_all = sum(all_latencies) / len(all_latencies) if all_latencies else 0
    avg_latency_hits = sum(hit_latencies) / len(hit_latencies) if hit_latencies else 0
    avg_latency_misses = sum(miss_latencies) / len(miss_latencies) if miss_latencies else 0
    
    latency_reduction = 0
    if avg_latency_misses > 0:
        latency_reduction = ((avg_latency_misses - avg_latency_all) / avg_latency_misses) * 100
        
    print("\n" + "="*50)
    print(f"Total queries: {total_queries}")
    print(f"L0 hits: {l0_hits} ({(l0_hits/total_queries)*100:.1f}%)")
    print(f"L1 hits: {l1_hits} ({(l1_hits/total_queries)*100:.1f}%)")
    print(f"L2 hits: {l2_hits} ({(l2_hits/total_queries)*100:.1f}%)")
    print(f"Cache misses: {misses} ({(misses/total_queries)*100:.1f}%)")
    print(f"Total cache hit rate: {hit_rate:.1f}%")
    print(f"Total cost saved: ${total_cost_saved:.4f}")
    print(f"Avg latency all requests: {avg_latency_all:.1f}ms")
    print(f"Avg latency cache hits: {avg_latency_hits:.1f}ms")
    print(f"Avg latency cache misses: {avg_latency_misses:.1f}ms")
    print(f"Latency reduction: {latency_reduction:.1f}%")
    print("="*50)
    
    # PASS/FAIL thresholds
    #  Cache hit rate > 40% — PASS/FAIL
    #  Avg hit latency < 100ms — PASS/FAIL
    #  Total cost saved > $0 — PASS/FAIL
    
    passed = True
    
    print("\nThreshold checks:")
    if hit_rate > 40:
        print(f"  [PASS] Cache hit rate > 40% ({hit_rate:.1f}%)")
    else:
        print(f"  [FAIL] Cache hit rate > 40% ({hit_rate:.1f}%)")
        passed = False
        
    if avg_latency_hits < 100:
        print(f"  [PASS] Avg hit latency < 100ms ({avg_latency_hits:.1f}ms)")
    else:
        print(f"  [FAIL] Avg hit latency < 100ms ({avg_latency_hits:.1f}ms)")
        passed = False
        
    if total_cost_saved > 0:
        print(f"  [PASS] Total cost saved > $0 (${total_cost_saved:.4f})")
    else:
        print(f"  [FAIL] Total cost saved > $0 (${total_cost_saved:.4f})")
        passed = False
        
    # Save results
    os.makedirs(os.path.join(os.path.dirname(__file__), "..", "data", "benchmarks"), exist_ok=True)
    out_file = os.path.join(os.path.dirname(__file__), "..", "data", "benchmarks", "benchmark_results.json")
    
    with open(out_file, "w") as f:
        json.dump({
            "summary": {
                "total_queries": total_queries,
                "l0_hits": l0_hits,
                "l1_hits": l1_hits,
                "l2_hits": l2_hits,
                "misses": misses,
                "hit_rate": hit_rate,
                "cost_saved_usd": total_cost_saved,
                "avg_latency_all": avg_latency_all,
                "avg_latency_hits": avg_latency_hits,
                "avg_latency_misses": avg_latency_misses,
                "latency_reduction": latency_reduction
            },
            "results": results
        }, f, indent=2)
        
    print(f"\nResults saved to {out_file}")
    
    if not passed:
        print("\nBENCHMARK FAILED threshold checks.")
        exit(1)
    else:
        print("\nBENCHMARK PASSED all threshold checks.")
        exit(0)

if __name__ == "__main__":
    main()
