# seed_policy_pdf_chroma.py
import os
import re
import json
from dotenv import load_dotenv
load_dotenv()

# Path to the uploaded PDF - relative to project root
# Get project root (3 levels up from this file: backend/app/vector/ -> project root)
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_default_pdf_path = os.path.join(_project_root, "data", "policy", "Employee Reimbursement Policy.pdf")
PDF_PATH = os.getenv("POLICY_PDF_PATH", _default_pdf_path)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
CHROMA_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")  # change if you prefer another path

if not OPENAI_API_KEY:
    raise ValueError("Set OPENAI_API_KEY in your .env before running this script")

# --- PDF extraction ---
try:
    from PyPDF2 import PdfReader
except ImportError:
    raise ImportError("Please pip install PyPDF2 (pip install PyPDF2) before running this script")

def extract_pages(path):
    if not os.path.exists(path):
        raise FileNotFoundError(f"PDF not found at: {path}")
    reader = PdfReader(path)
    pages = []
    for i, p in enumerate(reader.pages):
        text = p.extract_text() or ""
        pages.append({"page": i + 1, "text": text})
    return pages

# --- simple slab parser ---
def parse_slabs(pages):
    slabs = []
    # join small pages into one string for easier matching of table-like text
    for p in pages:
        collapsed = " ".join(p["text"].split())
        # attempt common patterns: SDE 1 / SDE-1 / SDE1 / Manager / Director etc followed by rupee amount
        for m in re.finditer(r"((?:SDE[\s\-]*\d)|Manager|Director|Lead|SDE[\s]*\d).*?₹?\s*([\d,]+)", collapsed, re.IGNORECASE):
            lvl_raw = m.group(1)
            amt_raw = m.group(2)
            # normalize level to SDE-N format where possible
            digits = re.search(r"\d+", lvl_raw)
            if digits:
                lvl = f"SDE-{digits.group(0)}"
            else:
                lvl = lvl_raw.strip()
            amt = int(amt_raw.replace(",", ""))
            slabs.append({
                "level": lvl.upper().replace(" ", ""),
                "max_reimbursement": amt,
                "page": p["page"],
                "snippet": collapsed[:400]
            })
    # dedupe by level keeping first occurrence
    seen = {}
    results = []
    for s in slabs:
        if s["level"] not in seen:
            seen[s["level"]] = True
            results.append(s)
    return results

# --- OpenAI embedding helper ---
from openai import OpenAI

_openai_client = OpenAI(api_key=OPENAI_API_KEY)

def get_embedding(text: str):
    resp = _openai_client.embeddings.create(model=EMBED_MODEL, input=text)
    return resp.data[0].embedding

# --- Build docs for seeding ---
def build_docs(pages, slabs, source_path):
    docs = []
    full_text = "\n\n".join([p["text"] for p in pages])
    docs.append({
        "text": full_text,
        "metadata": {"type": "full_policy", "source": source_path}
    })
    for s in slabs:
        txt = f"{s['level']} reimbursement slab: maximum reimbursement is INR {s['max_reimbursement']}."
        meta = {
            "type": "policy_row",
            "level": s["level"],
            "max_reimbursement": s["max_reimbursement"],
            "page": s["page"],
            "source": source_path
        }
        docs.append({"text": txt, "metadata": meta})
    return docs

# --- Chroma upsert ---
def seed_to_chroma(docs):
    try:
        from langchain_chroma import Chroma
        from langchain_openai import OpenAIEmbeddings
    except Exception:
        # fallback to chromadb client directly
        import chromadb
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        coll = client.get_or_create_collection("policies")
        ids = [f"doc_{i}" for i in range(len(docs))]
        documents = [d["text"] for d in docs]
        metadatas = [d["metadata"] for d in docs]
        embeddings = []
        for d in documents:
            embeddings.append(get_embedding(d))
        coll.upsert(ids=ids, documents=documents, metadatas=metadatas, embeddings=embeddings)
        # PersistentClient persists automatically, no need to call persist()
        print(f"Seeded {len(docs)} docs into Chroma (chromadb) at {CHROMA_DIR}")
        return

    # if we have langchain_chroma + langchain_openai
    emb = OpenAIEmbeddings(model=EMBED_MODEL, openai_api_key=OPENAI_API_KEY)
    store = Chroma(collection_name="policies", persist_directory=CHROMA_DIR, embedding_function=emb)
    # convert to LanguageChain Document objects if needed
    from langchain_core.documents import Document
    docs_lc = [Document(page_content=d["text"], metadata=d["metadata"]) for d in docs]
    store.add_documents(docs_lc)
    # If the Chroma wrapper provides a persist method, let it persist (some wrappers persist automatically)
    if hasattr(store, "persist"):
        try:
            store.persist()
        except Exception:
            pass
    print(f"Seeded {len(docs)} docs into Chroma (langchain_chroma) at {CHROMA_DIR}")

# --- main ---
def main():
    print("Reading PDF from:", PDF_PATH)
    pages = extract_pages(PDF_PATH)
    print("Extracted pages:", len(pages))
    slabs = parse_slabs(pages)
    print("Parsed slabs:", slabs)
    docs = build_docs(pages, slabs, PDF_PATH)
    output_file = os.path.join(os.path.dirname(__file__), "seed_output_seed_docs.json")
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(docs, f, indent=2, ensure_ascii=False)
    print(f"Wrote seed preview to {output_file}")
    seed_to_chroma(docs)
    print("Seeding finished.")

if __name__ == "__main__":
    main()
