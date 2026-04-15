# check_chroma_contents.py
import chromadb
import os
from dotenv import load_dotenv
load_dotenv()

PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")

# Use PersistentClient for better compatibility with langchain_chroma
client = chromadb.PersistentClient(path=PERSIST_DIR)
coll = client.get_collection("policies")

# fetch all docs metadata & docs
all_docs = coll.get()
ids = all_docs.get("ids", [])
docs = all_docs.get("documents", [])
metas = all_docs.get("metadatas", [])

print("Total documents in 'policies' collection:", len(ids))
print("Sample metadata (first 5):")
for i, m in enumerate(metas[:5]):
    print(i+1, m)
