# query_openai_vectorstore.py
import os
from dotenv import load_dotenv
load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")

if not OPENAI_API_KEY:
    raise ValueError("Set OPENAI_API_KEY in .env")

from langchain_openai import OpenAIEmbeddings
from langchain_chroma import Chroma

def main():
    embeddings = OpenAIEmbeddings(model=EMBED_MODEL, openai_api_key=OPENAI_API_KEY)
    
    # Load the existing vector store from disk
    persist_directory = "./chroma_db"
    collection_name = "policies"
    store = Chroma(
        collection_name=collection_name,
        persist_directory=persist_directory,
        embedding_function=embeddings
    )

    query_text = "What is the maximum reimbursement for SDE-1?"
    results = store.similarity_search(query_text, k=1)  # returns a list of Document objects
    
    print("Query:", query_text)
    print("Top result(s):")
    for r in results:
        print("Text:", r.page_content)
        print("Metadata:", r.metadata)

if __name__ == "__main__":
    main()
