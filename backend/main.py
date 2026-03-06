import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from groq import Groq
import shutil
from fastapi import UploadFile, File
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
import base64
from langchain_core.documents import Document

# Advanced RAG Imports
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers import EnsembleRetriever
from langchain.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain.retrievers import ContextualCompressionRetriever
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
import uuid

# Load environment variables from the .env file
load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'))

app = FastAPI(title="Multimodal RAG FastAPI Backend")

# Allow CORS so the frontend can communicate with the backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Groq client
# The client automatically looks for the GROQ_API_KEY environment variable
api_key = os.getenv("GROQ_API_KEY")
if not api_key:
    # We will still instantiate the app, but it will error on API calls
    print("WARNING: GROQ_API_KEY environment variable is not set!")

client = Groq(api_key=api_key)

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default_session"

class Citation(BaseModel):
    source: str
    content: str
    
class ChatResponse(BaseModel):
    response: str
    citations: list[Citation] = []

# Initialize RAG Components
UPLOADS_DIR = os.path.join(os.path.dirname(__file__), "uploads")
FAISS_INDEX_DIR = os.path.join(os.path.dirname(__file__), "faiss_index")

os.makedirs(UPLOADS_DIR, exist_ok=True)

# State for generate-notes feature
last_uploaded_text = ""

# Using a lightweight local embedding model
embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

# Try to load existing local FAISS index, or initialize it as None
vector_store = None
bm25_retriever = None

if os.path.exists(os.path.join(FAISS_INDEX_DIR, "index.faiss")) and os.path.exists(os.path.join(FAISS_INDEX_DIR, "index.pkl")):
    try:
        vector_store = FAISS.load_local(FAISS_INDEX_DIR, embeddings, allow_dangerous_deserialization=True)
        # Re-initialize BM25 retriever from the FAISS docstore docs if possible
        docs_in_store = list(vector_store.docstore._dict.values())
        if docs_in_store:
           bm25_retriever = BM25Retriever.from_documents(docs_in_store)
           bm25_retriever.k = 3
    except Exception as e:
        print(f"Warning: Could not load existing FAISS index: {e}")

# Initialize Cross Encoder for Re-ranking
try:
    cross_encoder = HuggingFaceCrossEncoder(model_name="cross-encoder/ms-marco-MiniLM-L-6-v2")
    reranker = CrossEncoderReranker(model=cross_encoder, top_n=3)
except Exception as e:
    print(f"Warning: Could not load CrossEncoder model. Re-ranking will be disabled. {e}")
    reranker = None

# In-memory session tracking
chat_histories = {}

def get_session_history(session_id: str) -> InMemoryChatMessageHistory:
    if session_id not in chat_histories:
        chat_histories[session_id] = InMemoryChatMessageHistory()
    return chat_histories[session_id]


@app.get("/")
def read_root():
    return {"status": "ok", "message": "Backend is running"}

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    is_pdf = file.filename.lower().endswith(".pdf")
    is_image = file.filename.lower().endswith((".png", ".jpg", ".jpeg"))
    
    if not is_pdf and not is_image:
        raise HTTPException(status_code=400, detail="Only PDF and Image files (.png, .jpg, .jpeg) are supported.")
        
    file_path = os.path.join(UPLOADS_DIR, file.filename)
    
    # Save the file locally
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        chunks = []
        global last_uploaded_text
        if is_pdf:
            # RAG Step 1: Data Ingestion (Load Document)
            loader = PyPDFLoader(file_path)
            documents = loader.load()
            
            # Save for notes generation
            last_uploaded_text = "\n".join([doc.page_content for doc in documents])
            
            # RAG Step 2: Preprocessing (Intelligent Chunking)
            # Use smaller chunks with higher overlap for better context retrieval
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=800, 
                chunk_overlap=150,
                separators=["\n\n", "\n", ".", "!", "?", ",", " ", ""]
            )
            chunks = text_splitter.split_documents(documents)
            
            # Add metadata for citations
            for i, chunk in enumerate(chunks):
                chunk.metadata["chunk_id"] = i
                chunk.metadata["source"] = file.filename
        else:
            # Image handling - OCR via Groq Vision
            with open(file_path, "rb") as image_file:
                image_bytes = image_file.read()
            
            base64_image = base64.b64encode(image_bytes).decode('utf-8')
            mime_type = "image/jpeg" if file.filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
            
            chat_completion = client.chat.completions.create(
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Extract all handwritten and printed text precisely from this image exactly as it appears. If there is no text, reply with 'No text found.'"},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{base64_image}",
                                },
                            },
                        ],
                    }
                ],
                model="llama-3.2-11b-vision-preview",
                temperature=0.0
            )
            extracted_text = chat_completion.choices[0].message.content
            print(f"Extracted Vision text for {file.filename}:\n{extracted_text}\n---")
            
            # Save for notes generation
            last_uploaded_text = extracted_text
            
            # Wrap OCR text in a LangChain Document
            doc = Document(page_content=extracted_text, metadata={"source": file.filename})
            
            # Split it just like PDFs
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=800, 
                chunk_overlap=150,
                separators=["\n\n", "\n", ".", "!", "?", ",", " ", ""]
            )
            chunks = text_splitter.split_documents([doc])
            
            for i, chunk in enumerate(chunks):
                chunk.metadata["chunk_id"] = i
                chunk.metadata["source"] = file.filename
            
        # RAG Step 3 & 4: Embedding & Vectorization, then Storage (FAISS & BM25)
        global vector_store, bm25_retriever
        if vector_store is None:
            vector_store = FAISS.from_documents(chunks, embeddings)
        else:
            vector_store.add_documents(chunks)
            
        # Rebuild BM25 retriever
        docs_in_store = list(vector_store.docstore._dict.values())
        bm25_retriever = BM25Retriever.from_documents(docs_in_store)
        bm25_retriever.k = 3
        
        # Save FAISS index locally
        vector_store.save_local(FAISS_INDEX_DIR)
        
        return {"status": "success", "message": f"Successfully processed and embedded {file.filename} into {len(chunks)} chunks."}
        
    except Exception as e:
        print(f"Error processing document: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")
        
    try:
        lower_msg = request.message.lower()
        
        # Query Routing 1: Conversational / Casual Chat
        conversational_greetings = ["hi", "hello", "hey", "who are you", "what can you do"]
        is_casual = any(request.message.lower().strip() == g for g in conversational_greetings) or len(request.message) < 15
        
        if is_casual and not any(intent in lower_msg for intent in ["learn", "document", "summarize", "pdf"]):
             chat_completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": "You are NeuRAG, a helpful and friendly futuristic study assistant. Be concise."},
                    {"role": "user", "content": request.message}
                ],
                model="llama-3.1-8b-instant", temperature=0.7
             )
             history = get_session_history(request.session_id)
             history.add_user_message(request.message)
             reply = chat_completion.choices[0].message.content
             history.add_ai_message(reply)
             return ChatResponse(response=reply, citations=[])

        context_docs = []
        citations = []
        
        # Query Routing 2: RAG Pipeline (Hybrid Search + Re-ranking)
        if vector_store is not None and bm25_retriever is not None:
            # 1. Base Retrievers
            faiss_retriever = vector_store.as_retriever(search_kwargs={"k": 5})
            
            # 2. Ensemble (Hybrid Search: BM25 + FAISS)
            ensemble_retriever = EnsembleRetriever(
                retrievers=[bm25_retriever, faiss_retriever], weights=[0.4, 0.6]
            )
            
            # 3. Re-ranking (Cross-Encoder)
            if reranker:
               compression_retriever = ContextualCompressionRetriever(
                   base_compressor=reranker, base_retriever=ensemble_retriever
               )
               context_docs = compression_retriever.invoke(request.message)
            else:
               context_docs = ensemble_retriever.invoke(request.message)
               
            # Build citations list
            for doc in context_docs[:3]: # Limit to top 3 for prompt size
                source = doc.metadata.get('source', 'Unknown Document')
                # Try to get just filename from path if it's a path
                if '\\' in source: source = source.split('\\')[-1]
                elif '/' in source: source = source.split('/')[-1]
                
                citations.append(Citation(source=source, content=doc.page_content[:150] + "..."))

        context_str = "\n\n".join([doc.page_content for doc in context_docs[:3]])
            
        # Optional: Web Search Agent Logic
        learning_intents = ["learn", "understand", "resources", "links", "youtube", "tutorial"]
        wants_to_learn = any(intent in lower_msg for intent in learning_intents)
        
        external_resources_prompt = ""
        if wants_to_learn:
            try:
                from duckduckgo_search import DDGS
                topic = lower_msg.replace("i want to learn", "").replace("provide", "").replace("resources", "").replace("about", "").strip()
                if not topic: topic = request.message
                    
                print(f"Agent Action: Searching web for '{topic}'...")
                results = DDGS().text(f"{topic} programming tutorial video course", max_results=5)
                
                if results:
                    external_resources_prompt = "\n\nThe user wants additional learning resources. Present these web links nicely:\n"
                    for r in results:
                        external_resources_prompt += f"- [{r.get('title', 'Link')}]({r.get('href', '')}) : {r.get('body', '')}\n"
            except Exception as search_e:
                print(f"Web search failed: {search_e}")
        
        # Generative Step (with Conversational Memory)
        system_prompt = (
            "You are a highly intelligent, futuristic study assistant called NeuRAG. "
            "You are part of a multimodal RAG application.\n\n"
            "Use the retrieved context to answer the user's question accurately. "
            "If the context doesn't contain the answer, say so, but provide any relevant general knowledge.\n\n"
            "Format your answers beautifully using Markdown. Use lists, bold text, and code blocks."
            f"{external_resources_prompt}"
            "\n\nContext:\n"
            f"{context_str}"
        )
        
        # Get Chat History for Context
        history = get_session_history(request.session_id)
        
        # We use ChatGroq from LangChain for easier history management
        llm = ChatGroq(model_name="llama-3.1-8b-instant", temperature=0.7, groq_api_key=api_key)
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            MessagesPlaceholder(variable_name="history"),
            ("human", "{input}"),
        ])
        
        chain = prompt | llm
        
        chain_with_history = RunnableWithMessageHistory(
            chain,
            get_session_history,
            input_messages_key="input",
            history_messages_key="history",
        )
        
        response_msg = chain_with_history.invoke(
            {"input": request.message},
            config={"configurable": {"session_id": request.session_id}}
        )
        
        return ChatResponse(response=response_msg.content, citations=citations)
        
    except Exception as e:
        print(f"Error during Groq API call: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate-notes", response_model=ChatResponse)
async def generate_notes():
    global last_uploaded_text
    if not last_uploaded_text:
        raise HTTPException(status_code=400, detail="No document has been uploaded yet.")
        
    try:
        system_prompt = (
            "You are an expert study assistant. Create comprehensive, well-structured short notes "
            "from the following text. Use markdown, bullet points, headers, emojis, and bold text for key terms to make it engaging and easy to read.\n\n"
            f"TEXT:\n{last_uploaded_text}"
        )
        
        chat_completion = client.chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": "Generate short notes for this document.",
                }
            ],
            model="llama-3.1-8b-instant", 
            temperature=0.5,
            max_tokens=2048,
        )
        
        reply = chat_completion.choices[0].message.content
        return ChatResponse(response=reply)
        
    except Exception as e:
        print(f"Error during notes generation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    # Make sure to run from backend directory or root directory properly
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)


