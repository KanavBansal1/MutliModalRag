import os
from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers import EnsembleRetriever
from langchain.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain.retrievers import ContextualCompressionRetriever
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

# Load environment
load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'))

print("Loading embeddings...")
embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

# 1. Ingest Documents dynamically to avoid Pickle v1/v2 issues
UPLOADS_DIR = os.path.join(os.path.dirname(__file__), "uploads")
documents = []
print("Ingesting documents from uploads folder...")
for filename in os.listdir(UPLOADS_DIR):
    if filename.endswith(".pdf") and filename != "ML_Book.pdf":
        print(f"Loading {filename}...")
        loader = PyPDFLoader(os.path.join(UPLOADS_DIR, filename))
        docs = loader.load()
        documents.extend(docs)

if not documents:
    print("No PDFs found in uploads directory to evaluate.")
    exit(1)

# Chunking
text_splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=150)
chunks = text_splitter.split_documents(documents)

# Add metadata for citations matching main.py logic
for i, chunk in enumerate(chunks):
    chunk.metadata["chunk_id"] = i
    # ensure source is just the filename for easier matching
    src = chunk.metadata.get('source', '')
    if '\\' in src: src = src.split('\\')[-1]
    elif '/' in src: src = src.split('/')[-1]
    chunk.metadata["source"] = src

print(f"Created {len(chunks)} chunks. Building fresh FAISS index...")
vector_store = FAISS.from_documents(chunks, embeddings)
docs_in_store = list(vector_store.docstore._dict.values())

# 2. Initialize Retrievers
bm25_retriever = BM25Retriever.from_documents(docs_in_store)
bm25_retriever.k = 3

faiss_retriever = vector_store.as_retriever(search_kwargs={"k": 5})

ensemble_retriever = EnsembleRetriever(
    retrievers=[bm25_retriever, faiss_retriever], weights=[0.4, 0.6]
)

print("Loading Cross-Encoder re-ranker...")
try:
    cross_encoder = HuggingFaceCrossEncoder(model_name="cross-encoder/ms-marco-MiniLM-L-6-v2")
    reranker = CrossEncoderReranker(model=cross_encoder, top_n=3)
    compression_retriever = ContextualCompressionRetriever(
        base_compressor=reranker, base_retriever=ensemble_retriever
    )
except Exception as e:
    print(f"Failed to load re-ranker: {e}")
    compression_retriever = ensemble_retriever

# 3. Evaluation Dataset (Query -> Ground Truth Source File)
eval_dataset = [
    {
        "query": "What is the role of self-attention in the Transformer architecture?",
        "expected_source": "attention-is-all-you-need-3pb052u6w8.pdf"
    },
    {
        "query": "What are the requirements for the software engineer role in this job description?",
        "expected_source": "Jd 7 - SkyHigh Security.pdf"
    }
]

# Metrics Storage
total_precision = 0.0
total_recall = 0.0
total_mrr = 0.0
K = 3

print("\n--- Starting Evaluation ---")

for i, record in enumerate(eval_dataset):
    query = record["query"]
    expected = record["expected_source"]
    
    print(f"\n[Query {i+1}]: {query}")
    print(f"Expected Source: {expected}")
    
    retrieved_docs = compression_retriever.invoke(query)
    top_k_docs = retrieved_docs[:K]
    
    retrieved_sources = [doc.metadata.get('source', '') for doc in top_k_docs]
    print(f"Retrieved Sources (Top {K}): {retrieved_sources}")
    
    # Precision@K
    relevant_retrieved = sum(1 for src in retrieved_sources if src == expected)
    precision_k = relevant_retrieved / K
    
    # Recall@K
    recall_k = 1.0 if relevant_retrieved > 0 else 0.0
    
    # MRR (Mean Reciprocal Rank)
    mrr = 0.0
    for rank, src in enumerate(retrieved_sources):
        if src == expected:
            mrr = 1.0 / (rank + 1)
            break
            
    print(f"Precision@{K}: {precision_k:.2f} | Recall@{K}: {recall_k:.2f} | MRR: {mrr:.2f}")
    
    total_precision += precision_k
    total_recall += recall_k
    total_mrr += mrr

n = len(eval_dataset)
print("\n=== FINAL RESULTS ===")
print(f"Average Precision@{K}: {total_precision / n:.4f}")
print(f"Average Recall@{K}:    {total_recall / n:.4f}")
print(f"Mean Reciprocal Rank (MRR): {total_mrr / n:.4f}")
