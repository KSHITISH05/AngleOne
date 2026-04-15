# 📍 LangGraph Logic Location in This Project

## 🎯 Main File: **`run_flow_shim.py`**

**Location:** `backend/app/langgraph/run_flow_shim.py`

This is **THE MAIN FILE** where the LangGraph flow execution logic is written!

### What it does:
- Defines the `run_flow()` function that orchestrates the entire workflow
- Executes handlers in sequence (representing the graph nodes)
- Implements the flow logic: OCR → Extract → Normalize → Policy → Compute → Persist → HR → Response

---

## 📊 Flow Definition: **`bill_reimbursement_flow.json`**

**Location:** `backend/app/langgraph/bill_reimbursement_flow.json`

- Declarative JSON definition of the graph structure
- Defines all **nodes** (handlers) and **edges** (connections)
- Documents the flow architecture

### Flow Structure:
```
http_ingest → vision_ocr → llm_extractor → normalize → policy_retriever 
                                                          ↓
hr_notification ← compute_reimbursement → persist_db → http_response
```

---

## 🔧 Handler Functions: **`handlers.py`**

**Location:** `backend/app/langgraph/handlers.py`

Contains all the individual **node handler functions** that are called by `run_flow_shim.py`:

1. `vision_ocr_handler()` - OCR processing
2. `llm_extractor_handler()` - Structured data extraction
3. `normalize_handler()` - Data normalization
4. `policy_retriever_handler()` - Vector store policy retrieval
5. `compute_handler()` - Reimbursement calculation
6. `persist_handler()` - Database persistence
7. `hr_notify_handler()` - HR ticket creation
8. `http_response_handler()` - Final response formatting

---

## 🔄 How They Work Together

```
┌─────────────────────────────────────┐
│  bill_reimbursement_flow.json       │ ← Flow definition (documentation)
│  (JSON structure: nodes & edges)    │
└─────────────────────────────────────┘
              ↓
┌─────────────────────────────────────┐
│  run_flow_shim.py                   │ ← **MAIN LOGIC HERE**
│  def run_flow(payload):             │
│    - Calls handlers in order        │
│    - Implements flow execution      │
│    - Handles conditional logic      │
└─────────────────────────────────────┘
              ↓
┌─────────────────────────────────────┐
│  handlers.py                        │ ← Individual node implementations
│  - vision_ocr_handler()             │
│  - llm_extractor_handler()          │
│  - normalize_handler()              │
│  - ... (8 handlers total)           │
└─────────────────────────────────────┘
```

---

## 📝 Summary

| File | Purpose | Status |
|------|---------|--------|
| **`run_flow_shim.py`** | **🎯 Main execution logic** | **PRIMARY FILE** |
| `handlers.py` | Node handler implementations | Supporting |
| `bill_reimbursement_flow.json` | Flow structure definition | Documentation/Config |

---

## 🎯 Answer to Your Question

**The LangGraph logic is written in:**

### **`backend/app/langgraph/run_flow_shim.py`**

Specifically, the `run_flow()` function (lines 5-23) contains the flow execution logic.

---

## 🔍 Usage

This flow is called from the FastAPI endpoint:

```python
# backend/app/api/app.py (line 31)
from backend.app.langgraph.run_flow_shim import run_flow

# Then in the /ingest endpoint:
result = run_flow(payload)
```

---

## 📌 Note

This project uses a **custom implementation** (shim) instead of the actual LangGraph library. The comment in `run_flow_shim.py` says:
> "simple runner that calls handlers in order (no LangGraph install required)"

So it follows the LangGraph pattern but executes handlers sequentially rather than using the LangGraph runtime.





