import os
import random
import csv

random.seed(42)

# --- Define Components for Generation ---

# SIMPLE (Need 200)
s_entities = [
    "EMI", "repo rate", "CIBIL score", "a mutual fund", "SIP", "PPF interest rate", 
    "GST", "a savings account", "KYC", "NEFT", "RTGS", "IMPS", "UPI", "NPA", "TDS", 
    "ITR", "HRA", "LTA", "a bluechip fund", "an index fund", "a debt fund", "a liquid fund", 
    "a fixed deposit", "a recurring deposit", "a car loan", "a personal loan", 
    "reverse repo rate", "inflation", "sensex", "nifty", "demat account", 
    "trading account", "credit score", "credit limit", "minimum due", 
    "PAN card", "Aadhar card link", "CVV", "IFSC code", "MICR code"
]
s_formats = [
    "What is {E}?", "Define {E}.", "What do you mean by {E}?",
    "Can you explain what {E} is?", "Tell me about {E}.", "What is the full form of {E}?",
    "What exactly is {E}?", "Could you define {E} for me?", "Hey, what is {E}?",
    "I want to know about {E}.", "Give me a brief about {E}."
]

# MEDIUM (Need 150)
m_entities1 = [
    "fixed rate", "floating rate", "SIP", "lump sum", "PPF", "ELSS", "NPS", "FD", "RD",
    "gold", "real estate", "term insurance", "life insurance", "health insurance", 
    "credit card", "debit card", "NEFT", "RTGS", "UPI", "IMPS", "NSC", "KVP"
]
m_entities2 = [
    "tax saving", "long term investment", "short term goals", "retirement", 
    "emergency fund", "home loan", "education loan", "wealth creation", 
    "child education", "medical emergencies"
]
m_formats = [
    "Compare {E1} and {E1_alt}.",
    "Which is better for {E2}: {E1} or {E1_alt}?",
    "What is the difference between {E1} and {E1_alt}?",
    "How does {E1} affect {E2}?",
    "How to improve my {E1} for better {E2}?",
    "What are the pros and cons of {E1} vs {E1_alt}?",
    "Give me a comparison of {E1} and {E1_alt}.",
    "Should I choose {E1} or {E1_alt} for {E2}?",
    "Between {E1} and {E1_alt}, what's more beneficial?"
]

# COMPLEX (Need 150)
c_entities = [
    "RBI guidelines on NPA classification for MSMEs",
    "SEBI FPI regulations",
    "FEMA regulations for NRI home loan repayment",
    "tax implications of switching mutual fund schemes before 3 years",
    "impact of repo rate reduction on bond yields and equity valuation",
    "GST rules for freelance software developers earning foreign income",
    "IRDAI guidelines for claim settlement ratios and grace periods",
    "Basel III norms for Indian banks capital adequacy",
    "LRS limits for overseas investing and TCS implications",
    "capital gains tax on ESOPs for unlisted startups",
    "DTAA provisions between India and US for dividend income",
    "dividend stripping rules under Income Tax Act Section 94",
    "angel tax implications for angel investors providing seed funding",
    "SEBI rules for algorithmic trading and co-location facilities",
    "crypto taxation guidelines by CBDT and 1% TDS applicability",
    "new vs old tax regime deduction limits under Section 115BAC",
    "computation of STCG vs LTCG on debt mutual funds post 2023 amendment",
    "regulations on reverse mortgage loans for senior citizens by NHB"
]
c_formats = [
    "Explain {E} in detail.",
    "What are the {E} and how do they interact?",
    "Can you break down the {E}?",
    "I need a detailed analysis of {E}.",
    "What happens in edge cases regarding {E}?",
    "How does {E} affect compliance requirements?",
    "What are the specific clauses related to {E}?",
    "Give me a comprehensive guide on {E}.",
    "Could you simplify the {E}?"
]

def generate_unique_queries(formats, things1, things2=None, target_count=100):
    queries = set()
    while len(queries) < target_count:
        if things2:
            e1, e1_alt = random.sample(things1, 2)
            e2 = random.choice(things2)
            q = random.choice(formats).format(E1=e1, E1_alt=e1_alt, E2=e2)
        else:
            e = random.choice(things1)
            q = random.choice(formats).format(E=e)
        queries.add(q)
    return list(queries)

simple_qs = generate_unique_queries(s_formats, s_entities, target_count=200)
medium_qs = generate_unique_queries(m_formats, m_entities1, m_entities2, target_count=150)
complex_qs = generate_unique_queries(c_formats, c_entities, target_count=150)

out_path = r"d:\hermes\data\queries\finance_queries.csv"
os.makedirs(os.path.dirname(out_path), exist_ok=True)

with open(out_path, mode='w', newline='', encoding='utf-8') as f:
    writer = csv.writer(f)
    writer.writerow(["query", "label"])
    for q in simple_qs:
        writer.writerow([q, "SIMPLE"])
    for q in medium_qs:
        writer.writerow([q, "MEDIUM"])
    for q in complex_qs:
        writer.writerow([q, "COMPLEX"])

print(f"Successfully generated 500 labeled queries at {out_path}")
