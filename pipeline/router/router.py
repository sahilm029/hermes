import logging
import os
import litellm

from hro import HermesRequestObject, RouteTier, ComplexityTier
from router.bandit import ThompsonSamplingRouter

# Tier Pricing Constants
# We use totally free models for Hermes infrastructure execution
# TIER3 provides our baseline standard computation to determine total savings.
TIER1_COST_PER_TOKEN = 0.0          # Groq's Llama 3 8B (Free tier limits)
TIER2_COST_PER_TOKEN = 0.000002     # Gemini 1.5 Flash (Essentially free volume)
TIER3_COST_PER_TOKEN = 0.000015     # Groq's Llama 3 70B (Used as reference $0.015/1k equivalent standard)


class Router:
    """
    Final Optimization Execute stage.
    1. Selects the most optimal model securely via Thompson Sampling (Bandit Router).
    2. Builds the protected contextual prompt array combining historical knapsack metrics.
    3. Triggers inference natively via litellm wrapping Groq and Gemini.
    4. Enforces strict fallback rules prioritizing stability if free tiers drop due to rate limits.
    """
    def __init__(self, groq_api_key: str, gemini_api_key: str, openai_api_key: str = ""):
        print(f"[ROUTER INIT] GROQ_API_KEY in os.environ: {bool(os.environ.get('GROQ_API_KEY'))}")
        print(f"[ROUTER INIT] groq_api_key param: {bool(groq_api_key)}")
        print(f"[ROUTER INIT] key starts with: {groq_api_key[:8] if groq_api_key else 'EMPTY'}")

        self.groq_api_key = groq_api_key
        self.gemini_api_key = gemini_api_key
        
        # If key not passed as parameter, try reading from environment
        if not self.groq_api_key:
            self.groq_api_key = os.environ.get('GROQ_API_KEY', '')
        if not self.gemini_api_key:
            self.gemini_api_key = os.environ.get('GEMINI_API_KEY', '')
        
        print(f"[ROUTER] Final groq key: {bool(self.groq_api_key)}")
        
        # Set API keys in os.environ explicitly
        # litellm reads from os.environ for all providers
        if groq_api_key:
            os.environ["GROQ_API_KEY"] = groq_api_key
        if gemini_api_key:
            os.environ["GEMINI_API_KEY"] = gemini_api_key
            os.environ["GOOGLE_API_KEY"] = gemini_api_key
            
        # Pass keys directly to LiteLLM environments
        os.environ["GROQ_API_KEY"] = groq_api_key
        os.environ["GEMINI_API_KEY"] = gemini_api_key
        
        # We explicitly omit OpenAI, keeping infrastructure inherently free relying on 
        # strong Llama3 / Gemini open-models matching their structural outputs safely.
        if openai_api_key:
            os.environ["OPENAI_API_KEY"] = openai_api_key

        # Initiate mathematical routing logic 
        self.bandit = ThompsonSamplingRouter()
        
        # Define API map translations exactly for LiteLLM format mapping
        self.model_map = {
            RouteTier.TIER1: "groq/llama-3.1-8b-instant",      # Fast ~800 tok/s free
            RouteTier.TIER2: "gemini/gemini-2.0-flash",  # Reliable medium-capacity context
            RouteTier.TIER3: "groq/llama-3.3-70b-versatile"      # Heavy logic (replaces GPT4-o)
        }

        # Dict tracking exact volumes executed per tier.
        self.call_counts = {
            RouteTier.TIER1.name: 0,
            RouteTier.TIER2.name: 0,
            RouteTier.TIER3.name: 0
        }

    def route_and_call(self, hro: HermesRequestObject) -> HermesRequestObject:
        """
        Dynamically selects models based on Complexity Cascade scoring combined
        with Bandit History. Rebuilds prompt structures safely avoiding system overwrites.
        """
        # 1. Ask Bandit for expected Route
        # We pass string evaluation of enum to seamlessly interface with Python dictionaries mapped in stats.
        tier_name, confidence = self.bandit.route(hro.complexity_tier.name)
        selected_tier = RouteTier[tier_name]
        
        print(f"[ROUTE CALL] GROQ key available: {bool(self.groq_api_key)}")
        print(f"[ROUTE CALL] Selected model: {self.model_map.get(selected_tier)}")
        
        # 2. Persist decision variables
        hro.route_decision = selected_tier
        hro.router_confidence = confidence

        # Safety: ensure prompt_zones is never None
        if hro.prompt_zones is None:
            from hro import PromptZones
            hro.prompt_zones = PromptZones()
        
        if hro.prompt_zones.system_directives is None:
            hro.prompt_zones.system_directives = []
        
        if hro.prompt_zones.conversation_history is None:
            hro.prompt_zones.conversation_history = []
        
        if hro.prompt_zones.current_query is None:
            hro.prompt_zones.current_query = hro.raw_prompt or ""

        # 3. Carefully rebuild standardized message struct respecting separated boundaries
        messages = []
        
        # Add system message if directives exist
        if hro.prompt_zones.system_directives:
            system_text = "\n".join(hro.prompt_zones.system_directives)
            messages.append({"role": "system", "content": system_text})
        
        # Add conversation history
        for entry in (hro.prompt_zones.conversation_history or []):
            if entry and ": " in str(entry):
                parts = str(entry).split(": ", 1)
                role = parts[0].strip()
                content = parts[1].strip()
                if role in ["user", "assistant"]:
                    messages.append({"role": role, "content": content})
        
        # Add current query - always last
        if hro.prompt_zones.current_query:
            messages.append({"role": "user", "content": hro.prompt_zones.current_query})
        
        # Fallback: if messages is still empty, use raw_prompt
        if not messages:
            messages.append({"role": "user", "content": hro.raw_prompt or "Hello"})

        # Define Cascade Fallback Sequence Priority
        # E.g., if Tier 1 selected => [T1 -> T2 -> T3]. If Tier 2 => [T2 -> T3]
        fallback_chain = [selected_tier]
        if selected_tier == RouteTier.TIER1:
            fallback_chain.extend([RouteTier.TIER2, RouteTier.TIER3])
        elif selected_tier == RouteTier.TIER2:
            fallback_chain.append(RouteTier.TIER3)

        actual_tier_used = None
        executed_tokens = 0
        
        # 4. Trigger litellm with intelligent failover protocol
        for attempt_tier in fallback_chain:
            model_target = self.model_map[attempt_tier]
            
            if attempt_tier == RouteTier.TIER1 or attempt_tier == RouteTier.TIER3:
                api_key = self.groq_api_key
            else:
                api_key = self.gemini_api_key
                
            try:
                import litellm as _litellm
                _litellm.groq_key = self.groq_api_key
                response = _litellm.completion(
                    model=model_target,
                    messages=messages,
                    api_key=api_key,
                    timeout=30
                )
                hro.response = response.choices[0].message.content
                actual_tier_used = attempt_tier
                executed_tokens = getattr(response.usage, "total_tokens", hro.token_count_final)
                break
            except Exception as e:
                # Fallback through tiers on any error
                logging.error(f"Failed API Call on {model_target} with error {e}. Falling back...")
                continue
                
        # Critical failure if entire cascade crashed
        if actual_tier_used is None:
            raise RuntimeError("All LLM tiers failed to generate a response. Please check API keys and rate limits.")
            
        # Update observable volumes
        self.call_counts[actual_tier_used.name] += 1

        # 7. Financial Delta Computations
        price_map = {
            RouteTier.TIER1: TIER1_COST_PER_TOKEN,
            RouteTier.TIER2: TIER2_COST_PER_TOKEN,
            RouteTier.TIER3: TIER3_COST_PER_TOKEN
        }
        
        hro.cost_actual_usd = executed_tokens * price_map[actual_tier_used]
        hro.cost_counterfactual_usd = executed_tokens * TIER3_COST_PER_TOKEN
        hro.cost_saved_usd = hro.cost_counterfactual_usd - hro.cost_actual_usd
        
        return hro

    def is_ready(self) -> bool:
        """
        Validates minimum viability requirement (Groq API Key provisioned) to field requests.
        """
        return bool(os.getenv("GROQ_API_KEY"))

    def stats(self) -> dict:
        """
        Combines metrics dynamically mapped across historical distributions & actual API executions.
        """
        return {
            "routing_distributions": self.bandit.stats(),
            "call_counts": self.call_counts
        }