# Hermes - LLM Gateway & Optimization Pipeline

Hermes is a high-performance, cost-aware LLM gateway and routing pipeline tailored for Generative AI applications (specifically tested on financial domain queries). It acts as an intelligent proxy between your application and various LLM providers (Groq, Gemini, OpenAI), ensuring optimal performance, minimum latency, and significantly reduced token costs.

## 🏗️ Architecture

The system is divided into three main components:

### 1. Gate (Go API Gateway) - Port `8080`
- High-concurrency reverse proxy serving as the entry point for all client requests.
- **Security**: Validates JSON Web Tokens (JWT) and checks rate limits.
- **L0 & L1 Cache**: High-speed exact-match caching (L0) and normalized fingerprint caching (L1) bypassing the ML pipeline entirely when possible.

### 2. Pipeline (Python/FastAPI) - Port `8000`
- **Stage 0: Prompt Injection Detection**: Uses domain-specific regex and ML rules to block malicious jailbreaks and flag suspicious behaviors before any API invocation.
- **Stage 1: Semantic Cache (L2)**: Queries are vectorized and matched against historical responses in a vector DB (Qdrant) alongside Redis tracking.
- **Stage 2: Classifier**: Assesses query complexity (Simple, Medium, Complex) dynamically using heuristic rules, followed by DistilBERT classification, followed by exemplar embeddings.
- **Stage 3: Compressor**: Automatically prunes non-essential conversational history context without affecting system commands utilizing a rigorous knapsack algorithm to minimize token payloads.
- **Stage 4: Router**: Multi-Armed Bandit model selecting the most cost-effective and competent LLM. E.g., routes simple Q&A to LLaMA 3 (Groq), medium tasks to Gemini, and highly complex logic to GPT-4o.
- **Stage 6: Feedback Loop**: Implements actual cost attribution mapping out saved finances via DuckDB and tracking answer quality iteratively with a PID controller to auto-tweak routing budgets.

### 3. Dashboard (Next.js/React) - Port `3000`
- **Live Metrics Dashboard**: Visualizes API Cache hit rate, latency, dynamic cost-savings over time, and distribution among different LLM tiers.
- **Chat Interface**: An end-to-end interface simulating a real client interfacing with the Hermes FinanceBot securely.

---

## 🚀 Getting Started

### Prerequisites
Ensure your local development environment has the following installed:
- Go 1.20+
- Python 3.10+
- Node.js 18+
- Redis (Running on `localhost:6379`)
- Qdrant (Running on `localhost:6333`)

### Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/sahilm029/hermes.git
   cd hermes
   ```

2. **Environment Setup:**
   Copy the example environment variables file and fill in your API credentials.
   ```bash
   cp .env.example .env
   ```
   *You'll need to configure parameters like `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, and set your custom `JWT_SECRET`.*

3. **Start the Python Pipeline Server:**
   ```bash
   cd pipeline
   pip install -r requirements.txt
   python main.py
   ```

4. **Start the Go API Gateway:**
   ```bash
   cd gate
   go run .
   ```

5. **Start the Next.js Dashboard:**
   ```bash
   cd dashboard
   npm install
   npm run dev
   ```

---

## 🧪 Testing and Benchmarking

This project explicitly includes continuous integration layers and rigorous benchmarks designed to emulate human-level unpredictability in prompt variation without repeating string combinations. 

To execute the robust 1000-query diversity benchmark evaluating cost-saving resilience:
```bash
cd tests
python diverse_benchmark.py
```

## 🛡️ Security Note

Hermes implements strict architectural barriers:
- The backend `pipeline` is structurally restricted and can *only* validate configurations if authenticated through the Go Gateway `gate` first. 
- You must always hit port `8080` (Gate) equipped with the correctly encrypted `Authorization: Bearer <TOKEN>` to reach the LLM network. 

---
*Developed for optimal LLM application scalability and precise resource allocation.*