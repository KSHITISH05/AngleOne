# seed_openai_vectorstore.py
import os
from dotenv import load_dotenv
load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")

if not OPENAI_API_KEY:
    raise ValueError("Set OPENAI_API_KEY in .env")

from langchain_openai import OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain_core.documents import Document

def main():
    # Initialize embeddings and vector store
    embeddings = OpenAIEmbeddings(model=EMBED_MODEL, openai_api_key=OPENAI_API_KEY)
    
    # Use ChromaDB as the vector store with OpenAI embeddings
    # persist_directory will store the vector store data locally
    persist_directory = "./chroma_db"
    collection_name = "policies"
    store = Chroma(
        collection_name=collection_name,
        persist_directory=persist_directory,
        embedding_function=embeddings
    )

    # Convert dicts to LangChain Document objects
    docs = [
        Document(
            page_content="SDE-1 employees have a maximum reimbursement of INR 20000 per submission.",
            metadata={"level": "SDE-1", "max_reimbursement": 20000}
        ),
        Document(
            page_content="SDE-2 employees have a maximum reimbursement of INR 30000 per submission.",
            metadata={"level": "SDE-2", "max_reimbursement": 30000}
        ),
        Document(
            page_content="SDE-3 employees have a maximum reimbursement of INR 45000 per submission.",
            metadata={"level": "SDE-3", "max_reimbursement": 45000}
        ),
    ]

    # Add documents to the vector store
    store.add_documents(docs)
    print("Seeded 3 docs into Vector Store (ChromaDB with OpenAI embeddings)")

if __name__ == "__main__":
    main()
