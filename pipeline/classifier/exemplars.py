import os
import numpy as np
from sentence_transformers import SentenceTransformer

# ============================================================================
# Exemplar Definitions
# 30 manually curated exemplars for each complexity tier to be used in
# Stage 3 of the Classifier Cascade.
# ============================================================================

SIMPLE_EXEMPLARS = [
    "What is EMI?",
    "Define repo rate",
    "What is CIBIL?",
    "What is a mutual fund?",
    "What is SIP?",
    "What is PPF?",
    "What is ELSS?",
    "What is NPS?",
    "What is GST?",
    "What is inflation?",
    "How many months in a year?",
    "What is principal amount?",
    "What is interest rate?",
    "What is tenure?",
    "What is a home loan?",
    "What documents needed for personal loan?",
    "What is a credit score?",
    "What is a savings account?",
    "What is FD?",
    "What is RD?",
    "What is a debit card?",
    "What is net banking?",
    "What is UPI?",
    "What is NEFT?",
    "What is RTGS?",
    "What is IMPS?",
    "What is a bank statement?",
    "What is a passbook?",
    "What is a nominee?",
    "What is KYC?"
]

MEDIUM_EXEMPLARS = [
    "Compare fixed vs floating rate home loan",
    "Which is better PPF or ELSS for tax saving?",
    "How does SIP work over 10 years?",
    "What affects my home loan eligibility?",
    "How to improve CIBIL score from 650 to 750?",
    "Difference between term insurance and whole life insurance",
    "How is mutual fund NAV calculated?",
    "What happens if I miss an EMI payment?",
    "How does loan prepayment affect total interest paid?",
    "Compare savings account vs liquid mutual fund",
    "Should I invest in gold or real estate?",
    "What are the benefits of a credit card over a debit card?",
    "How does increasing EMIs reduce loan tenure?",
    "Which has better returns: NSC or KVP?",
    "Explain the difference between growth and dividend mutual funds.",
    "Compare health insurance vs mediclaim policies.",
    "What is the impact of inflation on fixed deposits?",
    "Should I close my loan early or invest the surplus?",
    "How to balance short-term and long-term financial goals?",
    "Compare direct vs regular mutual fund plans.",
    "What happens to my investments if the market crashes?",
    "How to track returns on an SIP investment?",
    "Difference between NRE and NRO bank accounts.",
    "Compare zero balance accounts with premium savings accounts.",
    "How does home loan top-up vs personal loan compare for renovation?",
    "What are the pros and cons of taking a gold loan?",
    "Explain the features of different types of credit cards.",
    "How to create an emergency fund strategy.",
    "Compare auto sweep facilities with fixed deposits.",
    "What is the difference between open-ended and closed-ended funds?"
]

COMPLEX_EXEMPLARS = [
    "Explain RBI guidelines on NPA classification for MSMEs",
    "What are SEBI regulations for foreign portfolio investors in 2024?",
    "How does monetary policy transmission affect retail lending rates?",
    "Explain the implications of repo rate change on bond yields",
    "What are tax implications of switching between mutual fund schemes?",
    "Explain FEMA regulations for NRI home loan repayment and repatriation",
    "How does DTAA affect dividend income taxation for US residents?",
    "Explain the capital gains tax calculation on unlisted ESOPs",
    "What are the Basel III capital adequacy norms for Indian banks?",
    "Explain the difference between STCG and LTCG on debt mutual funds post 2023",
    "How does the new tax regime Section 115BAC affect HRA and LTA claims?",
    "Explain the dividend stripping rules under Income Tax Act Section 94",
    "What are the IRDAI guidelines regarding claim settlement ratios?",
    "How is Angel Tax calculated for seed funding under recent CBDT circulars?",
    "Explain the LRS limits for overseas investing and TCS applicability",
    "What are SEBI rules for algorithmic trading and co-location?",
    "Explain GST implications for freelancers with foreign clients",
    "How is crypto taxation handled by CBDT regarding the 1% TDS?",
    "What are the regulations on reverse mortgage loans by NHB?",
    "Explain the IBC insolvency resolution process for corporate debtors",
    "How do marking-to-market accounting rules affect bank balance sheets?",
    "Explain the regulatory sandbox guidelines issued by RBI for fintechs",
    "What are the KYC norms under the PMLA Act?",
    "How does the SARFAESI Act aid banks in asset recovery?",
    "Explain the intricacies of sovereign gold bond pricing and tax exemptions.",
    "How do changes in the Fed fund rate impact FII inflows into India?",
    "Explain the structural mechanisms of an Alternative Investment Fund (AIF).",
    "What are the compliance requirements for registering a NBFC with RBI?",
    "How do the recent changes by SEBI affect mutual fund TER (Total Expense Ratio)?",
    "Explain the legal framework for peer-to-peer (P2P) lending in India."
]


class ExemplarStore:
    """
    ExemplarStore is responsible for loading the precomputed embeddings of the 90 
    exemplar queries and providing semantic similarity (Cosine) scoring against incoming
    request embeddings during Stage 3 of the Classifier Cascade.
    """
    def __init__(self, exemplars_path: str):
        """
        Loads the precomputed node targets and labels into memory.
        
        Args:
            exemplars_path (str): The file path strictly pointing to the 'exemplars.npz'.
        """
        # Dictionary bridging the integers back to string labels for clarity.
        self.label_map = {0: "SIMPLE", 1: "MEDIUM", 2: "COMPLEX"}
        
        if not os.path.exists(exemplars_path):
            raise FileNotFoundError(f"Exemplars file not found at {exemplars_path}. Please run this file as a script first.")
        
        data = np.load(exemplars_path)
        self.embeddings = data['embeddings']  # Expected shape (90, 384)
        self.labels = data['labels']          # Expected shape (90,)
        
    def predict(self, query_embedding: list[float]) -> tuple[str, float]:
        """
        Predicts complexity tier by determining the highest cosine similarity
        to an embedded exemplar.
        
        Args:
            query_embedding: The 384-length float list/array output representing 
                the user's incoming query (passed down the Pipeline from HRO.embedding).
                
        Returns:
            tuple:
                - (str) The closest class label (SIMPLE, MEDIUM, or COMPLEX).
                - (float) The exact cosine similarity score to that exemplar representation.
        """
        q_emb = np.array(query_embedding)
        
        # Norm arrays dynamically to standardize mathematically exact Cosine distance computation via pure Dot Product matrix math:
        # Cosine Similarity = (A dot B)/(||A|| * ||B||)
        q_norm = np.linalg.norm(q_emb)
        if q_norm == 0:
            return "SIMPLE", 0.0 # Guard division by zero fallback
            
        norms = np.linalg.norm(self.embeddings, axis=1)
        
        dot_products = np.dot(self.embeddings, q_emb)
        similarities = dot_products / (norms * q_norm)
        
        best_match_idx = np.argmax(similarities)
        best_sim = float(similarities[best_match_idx])
        best_label_int = self.labels[best_match_idx]
        
        return self.label_map[best_label_int], best_sim


def main():
    """
    Executable generation script. 
    1. Instantiates a SentenceTransformer.
    2. Embeds all 90 string exemplars.
    3. Builds the appropriate numpy matrix format. 
    4. Caches/creates the `exemplars.npz` file for local reference in future starts.
    """
    print("Loading SentenceTransformer 'all-MiniLM-L6-v2' on CPU...")
    # Leveraging the fast generic CPU inference model standardized for this Hermes architecture.
    model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")

    all_exemplars = SIMPLE_EXEMPLARS + MEDIUM_EXEMPLARS + COMPLEX_EXEMPLARS
    
    # 0 for SIMPLE, 1 for MEDIUM, 2 for COMPLEX
    labels = [0] * 30 + [1] * 30 + [2] * 30
    
    print(f"Embedding {len(all_exemplars)} exemplars...")
    embeddings = model.encode(all_exemplars) # Returns an ND array of shape (90, 384)
    
    # Set save directory relative to this current file context
    current_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(current_dir, "exemplars.npz")
    
    # Compress standardly saving space
    np.savez_compressed(out_path, embeddings=embeddings, labels=np.array(labels))
    
    print(f"Successfully generated and saved exemplars to: {out_path}")
    print(f"Embeddings shape: {embeddings.shape}, Labels shape: {np.array(labels).shape}")

if __name__ == "__main__":
    main()
