# Hermes Pipeline - Manual Testing Guide

## Startup
1. Start Redis and Qdrant: `docker compose up -d redis qdrant`
2. Start Pipeline: `cd pipeline && uvicorn main:app --host 0.0.0.0 --port 8000`
3. Start Gate: `cd gate && go run ./...`
4. Start Dashboard: `cd dashboard && npm run dev`

## Example Queries (20+ Tests to Run Manually)
When testing, check logs and dashboard metrics. 

### 5 Simple Queries
- What is EMI?
- Define SIP in 20 words.
- What is meant by compound interest?
- Give me the full form of HDFC.
- What does RTGS stand for?

### 5 Medium Queries
- Compare PPF vs ELSS for a 5-year investment option.
- Explain the rule of 72 with a simple example.
- If the RBI changes the repo rate, how quickly does a home loan EMI change?
- Should I buy or rent a house in Bangalore?
- Explain SIP vs lumpsum investment for 10 lakhs.

### 5 Complex Queries
- Calculate EMI on 50 lakh home loan for 20 years at 8.5%, month by month breakdown.
- Describe the impact of inflation on debt mutual funds in India.
- If I pre-close a personal loan of 10 lakhs after 2 years with a 4% penalty, how much do I save vs continuing for 5 years at 12% interest?
- Compare term life insurance vs endowment plans with strict mathematical examples for a 30-year-old.
- Describe the latest changes in long-term capital gains tax for equity and unlisted shares.

### 5 Cache Test Pairs (To Verify L0 Exact Hit)
Ask these questions twice in a row, exactly verbatim:
- What is net asset value (NAV)?
- What is the difference between simple and compound interest?
- Explain what an emergency fund is.
- Is buying a car for cash better than a car loan?
- Compare fixed deposits and recurring deposits.

## Expected Metrics After 50 Queries
- **Cache Hit Rate:** > 40% (as cache warms up)
- **Total Cost Saved:** Should climb steadily with every L0, L1, L2 hit.
- **Avg Latency:** Initial requests ~1-2 seconds (API Call), cached requests < 50ms.
- **Answer Quality Score:** Should remain > 0.85

## Troubleshooting
- To trigger tag invalidation manually, you can restart Qdrant or use the admin curl script.
- Verify logs in the python console output to ensure feedback kernels execute properly (e.g. `[L2 HIT]`, `[COMPLETE]`).
