# Interview Questions - Expense Reimbursement System

Based on the actual codebase implementation. Questions are designed to test deep understanding of code, architecture, and design decisions.

---

## 📋 Table of Contents

1. [Architecture & Design](#architecture--design)
2. [OCR Implementation](#ocr-implementation)
3. [LLM Extraction Handler](#llm-extraction-handler)
4. [Pipeline Orchestration](#pipeline-orchestration)
5. [Database & Persistence](#database--persistence)
6. [API Design](#api-design)
7. [Error Handling & Edge Cases](#error-handling--edge-cases)
8. [Performance & Optimization](#performance--optimization)
9. [Testing & Debugging](#testing--debugging)
10. [Production Readiness](#production-readiness)

---

## 🏗️ Architecture & Design

### Q1: Explain the overall architecture of this reimbursement system. Walk me through the flow from when a user uploads a file to when they receive a response.

**Expected Answer:**
- File upload via FastAPI `/ingest` endpoint
- Files saved to disk with UUID names
- Pipeline: `vision_ocr_handler` → `llm_extractor_handler` → `normalize_handler` → `policy_retriever_handler` → `compute_handler` → `persist_handler` → `hr_notify_handler` (if surplus) → `http_response_handler`
- Each handler transforms input payload and passes to next
- Synchronous flow via `run_flow_shim.py`

**Follow-up:** Why did you choose a synchronous pipeline instead of async? What are the tradeoffs?

---

### Q2: Looking at `run_flow_shim.py`, explain why this is called a "shim". What architectural pattern does it implement?

**Expected Answer:**
- It's a shim because it provides a simple interface to execute handlers without requiring LangGraph framework
- Implements a sequential pipeline pattern (chain of responsibility)
- Each handler is independent and can be tested in isolation
- The shim orchestrates the flow without framework dependencies

**Follow-up:** How would you modify this to support parallel processing of multiple files? What would need to change?

---

### Q3: Why is the database connection helper `_ensure_db()` in `handlers.py` rather than in `app.py`? Discuss the tradeoffs.

**Expected Answer:**
- Handlers are self-contained and can be used outside FastAPI context
- Database schema is part of business logic, not just API layer
- Allows handlers to be tested independently
- However, creates connection per handler call (could be optimized with connection pooling)

**Follow-up:** What issues might arise from creating a new connection in each handler call? How would you optimize this?

---

## 🔍 OCR Implementation

### Q4: In `_ocr_fallback()`, you have a multi-tier fallback strategy. Walk me through the decision tree and explain why you structured it this way.

**Code Reference:** Lines 26-307 in `handlers.py`

**Expected Answer:**
1. **Text files** (.txt) → Direct read (fastest)
2. **Images** → Try OpenAI Vision first (best accuracy), fallback to pytesseract
3. **PDFs** → Try PyPDF2 text extraction first (for text-based PDFs), if empty rasterize and use Vision/pytesseract
4. **Logic:** Fast path first, then quality, then availability

**Follow-up:** What would happen if OpenAI Vision API is down but pytesseract is also not installed? How would you handle this gracefully?

---

### Q5: Looking at the `_call_openai_vision_image()` helper function (lines 47-100), explain the design choices:

```python
def _call_openai_vision_image(image_bytes: bytes):
    # Helper function inside _ocr_fallback
```

Why is this a nested function? What are the implications of using `detail: "high"` in the image_url? Why `temperature=0`?

**Expected Answer:**
- **Nested function:** Encapsulates Vision API logic, keeps `_ocr_fallback` clean, allows reuse within function
- **`detail: "high"`:** Better OCR accuracy but higher token cost and slower. Trade-off between accuracy and cost.
- **`temperature=0`:** Deterministic output - same image should produce same text, important for consistency

**Follow-up:** What would happen if an image is 10MB? How would you handle large images?

---

### Q6: In `vision_ocr_handler()` (lines 267-307), there's special routing logic:

```python
if suffix == ".pdf" or suffix == ".txt":
    text_out = _ocr_fallback(fpath)
    ocr_texts.append(text_out)
    continue

if suffix in [".png", ".jpg", ...]:
    # Try Vision first...
```

Why route PDFs and TXT files directly to `_ocr_fallback` instead of trying Vision first for PDFs?

**Expected Answer:**
- PDFs with extractable text should use PyPDF2 (faster, cheaper, already extracted)
- Vision is only needed for scanned PDFs (which PyPDF2 will detect as empty)
- Cost optimization - Vision API is more expensive than PyPDF2
- TXT files don't need OCR at all

**Follow-up:** What if a PDF has mixed text and images? How would you handle that?

---

## 🤖 LLM Extraction Handler

### Q7: The `llm_extractor_handler()` implements a sophisticated multi-strategy extraction (lines 379-603). Explain the three strategies and when each is used.

**Expected Answer:**
1. **Vision Direct JSON Extraction** (lines 449-513): For image files, calls Vision API directly requesting structured JSON. Most accurate for images.
2. **Regex Extraction** (lines 520-552): Fast pattern matching for common fields (amount, date, GST, invoice number). Used when OCR text is available.
3. **LLM Text Extraction** (lines 554-598): Fallback when regex fails, uses GPT to extract from OCR text. Most flexible but slower/expensive.

**Follow-up:** Why do you pair files with texts (lines 426-434)? What edge cases does this handle?

```python
pairs = []
if files and len(files) == len(texts):
    pairs = list(zip(files, texts))
elif files and len(files) > 0 and len(texts) == 0:
    pairs = [(f, None) for f in files]
else:
    pairs = [(None, t) for t in texts]
```

---

### Q8: Explain the `_parse_json_response()` helper function (lines 393-405). Why does it use regex as a fallback?

```python
def _parse_json_response(s):
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"(\{.*\})", s, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except:
                pass
    return None
```

**Expected Answer:**
- LLMs sometimes return JSON wrapped in text or markdown
- Regex extracts JSON object from surrounding text
- `re.DOTALL` allows matching across newlines
- Two-stage parsing: try direct JSON first (fastest), then extract JSON from text (handles LLM verbosity)

**Follow-up:** What edge cases does this handle? What if the LLM returns multiple JSON objects?

---

### Q9: Looking at the Vision extraction code (lines 467-487), you validate and correct the model name:

```python
vision_model = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini")
if vision_model.endswith("-vision"):
    vision_model = vision_model.replace("-vision", "")
if vision_model not in ["gpt-4o-mini", "gpt-4o"]:
    vision_model = "gpt-4o-mini"
```

Why is this necessary? What problem does this solve?

**Expected Answer:**
- Prevents user configuration errors (like `gpt-4o-mini-vision` which doesn't exist)
- Auto-corrects common mistakes
- Validates against known working models
- Provides safe defaults

**Follow-up:** What would happen if OpenAI releases a new vision model? How would you make this more flexible?

---

## 🔄 Pipeline Orchestration

### Q10: In `run_flow_shim.py`, the flow passes data through multiple handlers:

```python
v = vision_ocr_handler({"files": payload.get("files", [])})
extracted = llm_extractor_handler({
    "ocr_texts": v["ocr_texts"], 
    "files": payload.get("files", []),  # Why pass files again?
    ...
})
```

Why are `files` passed to `llm_extractor_handler` when it already has `ocr_texts`? Explain this design decision.

**Expected Answer:**
- `llm_extractor_handler` can use Vision API directly on images for structured extraction
- OCR text might be incomplete or low quality
- Bypassing OCR step for images can be faster and more accurate
- Allows dual-path processing: OCR then extract vs. direct Vision extraction

**Follow-up:** What if OCR fails completely (returns empty string)? Would the direct Vision path work?

---

### Q11: The `normalize_handler()` sums up multiple bills. Looking at the implementation, how does it handle edge cases like missing amounts or invalid data?

**Expected Answer:**
- Uses `e.get("total_amount") or 0` - defaults to 0 if None
- Wraps float conversion in try/except
- Sums all amounts to get submission_total
- Preserves original bill data while aggregating

**Follow-up:** What if a bill has `total_amount: "N/A"` as a string? How would you handle this?

---

### Q12: Explain the conditional HR notification (lines 18-21 in `run_flow_shim.py`):

```python
if compute["surplus"] > 0:
    hr = hr_notify_handler({...})
else:
    hr = {}
```

Why is `hr` set to an empty dict instead of `None`? What are the implications of this choice?

**Expected Answer:**
- Empty dict prevents KeyError when unpacking/accessing
- Consistent return type (always dict)
- Easier to merge with other dicts using `{**a, **hr}`
- Follows Pythonic pattern of using empty collections for "no items"

**Follow-up:** How would you modify this to support multiple HR notification channels (email, Slack, webhook)?

---

## 💾 Database & Persistence

### Q13: The `persist_handler()` creates multiple database records (lines 700-728). Explain the transaction management:

```python
conn = _ensure_db()
cur = conn.cursor()
# ... multiple INSERT statements ...
conn.commit()
conn.close()
```

What happens if one INSERT fails? What's missing here?

**Expected Answer:**
- **Current issue:** No transaction rollback on error
- If second INSERT fails, first INSERT is already committed (data inconsistency)
- Missing: try/except with rollback, or using context manager
- Should wrap in transaction boundary

**Follow-up:** Write improved code with proper transaction handling. How would you test this?

---

### Q14: Looking at the database schema (lines 687-696), the `bills` table stores:

```sql
attachments TEXT  -- JSON string of file paths
```

Why store attachments as JSON TEXT rather than a separate table? What are the tradeoffs?

**Expected Answer:**
- **Pros:** Simple, no joins needed, easy to serialize/deserialize
- **Cons:** Can't query by attachment, no foreign key constraints, harder to manage individual attachments
- **Tradeoff:** Prototype simplicity vs. production scalability

**Follow-up:** How would you design this for production? When would you need to change it?

---

### Q15: The `hr_tickets` table has a `status` field that can be "open", "approved", or "rejected". Looking at the approve/reject endpoints in `app.py`, explain potential race conditions:

```python
cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))
t = cur.fetchone()
if t[3] == 'approved':
    return {"status": "already_approved"}
# ... update ...
```

**Expected Answer:**
- **Race condition:** Two HR users approve same ticket simultaneously
- Time-of-check to time-of-use (TOCTOU) issue
- Need atomic check-and-update (SQL UPDATE with WHERE clause)
- Better: `UPDATE ... WHERE id=? AND status='open'` then check rows_affected

**Follow-up:** Write improved code that handles concurrent approvals. What SQL technique would you use?

---

## 🌐 API Design

### Q16: In `app.py`, the `/ingest` endpoint saves files to disk before processing:

```python
unique_name = f"{uuid.uuid4().hex}{ext}"
dst = UPLOAD_DIR / unique_name
with open(dst, "wb") as f:
    shutil.copyfileobj(up.file, f)
saved_paths.append(str(dst))
```

What happens if the pipeline fails after files are saved? What cleanup is needed?

**Expected Answer:**
- Files remain on disk (disk space leak)
- No cleanup mechanism for failed requests
- Should: Clean up on failure, or implement periodic cleanup job
- Better: Save files after successful processing, or use temp files with auto-cleanup

**Follow-up:** How would you implement cleanup? What about successful requests - when should files be deleted?

---

### Q17: The FastAPI endpoint is `async` but calls synchronous `run_flow()`:

```python
async def ingest(...):
    # ... file saving ...
    result = run_flow(payload)  # Synchronous!
```

What's the problem here? Why mark it as async if it blocks?

**Expected Answer:**
- **Problem:** Async function blocks thread pool, defeating purpose of async
- Should either: Make handlers async, or remove async from endpoint
- FastAPI will run it in thread pool (overhead without benefit)
- Better: Use `run_in_executor` or make pipeline truly async

**Follow-up:** What would need to change to make the pipeline truly async? Which parts are I/O-bound?

---

### Q18: Explain the HR endpoints design. Why use Form data for approve/reject instead of JSON body?

```python
def approve_ticket(ticket_id: int, hr_decision_amount: float = Form(0.0), hr_comment: str = Form(None)):
```

**Expected Answer:**
- Form data allows file uploads if needed in future
- Simpler for HTML form submissions
- However, JSON would be more RESTful and consistent with other endpoints
- Tradeoff: Convenience vs. API consistency

**Follow-up:** How would you design a RESTful version? What HTTP methods and status codes would you use?

---

## ⚠️ Error Handling & Edge Cases

### Q19: Throughout the code, you see patterns like:

```python
content_text = txt
if not content_text and fpath:
    content_text = _ocr_fallback(fpath)
```

And:

```python
amt = _regex_extract_amount(content_text or "")
```

Explain the defensive programming patterns. What edge cases are being handled?

**Expected Answer:**
- **`or ""`:** Prevents NoneType errors if content_text is None
- **Lazy fallback:** Only calls expensive OCR if text is missing
- **None coalescing:** Safe defaults prevent crashes
- Handles: missing files, failed OCR, empty strings, None values

**Follow-up:** What other edge cases should be handled? Invalid file formats? Corrupted files? Network timeouts?

---

### Q20: In `policy_retriever_handler()` (lines 627-667), there's a try/except with fallback:

```python
try:
    from langchain_chroma import Chroma
    # ... use LangChain wrapper ...
except Exception as e:
    # fallback to chromadb direct client (legacy)
    try:
        import chromadb
        # ... direct client ...
```

Why two fallback strategies? What does this tell us about dependency management?

**Expected Answer:**
- **Primary:** LangChain wrapper (higher level, easier to use)
- **Fallback:** Direct ChromaDB client (lower level, more control)
- Handles: version conflicts, missing dependencies, API changes
- **Issue:** Complex fallback logic, harder to maintain

**Follow-up:** How would you simplify this? What's the better long-term approach?

---

### Q21: What happens if OpenAI API is rate-limited or returns an error? Trace through the code to show how errors propagate.

**Expected Answer:**
- Vision calls: Exceptions caught, fallback to pytesseract or empty result
- LLM extraction: Exceptions caught, falls back to regex or default object
- Policy retrieval: Returns None, compute uses 0.0 for slab
- **Issue:** Errors are silently swallowed, might return incomplete data
- Better: Log errors, return structured error responses

**Follow-up:** How would you implement proper error propagation? What should the API return to users?

---

## ⚡ Performance & Optimization

### Q22: The pipeline processes files sequentially. If a user uploads 10 images, how long would it take? How would you optimize?

**Expected Answer:**
- Current: Sequential = sum of all processing times
- Bottlenecks: Vision API calls (network I/O), database writes (disk I/O)
- Optimization: Parallel file processing, batch API calls, async I/O
- Estimated: 10 images × 5 seconds = 50 seconds (sequential)
- With parallelization: ~5-10 seconds (limited by API rate limits)

**Follow-up:** What's the tradeoff between parallelization and API rate limits? How would you implement rate limiting?

---

### Q23: The `_ocr_fallback()` function is called for every file. Looking at the implementation, what caching opportunities exist?

**Expected Answer:**
- **File content hash:** Cache OCR results by file hash
- **Expensive operations:** Vision API calls, PDF rasterization
- **Not cacheable:** User-specific data, time-sensitive content
- Implementation: Redis/Memcached for distributed cache, or in-memory for single instance

**Follow-up:** How would you implement caching? What cache invalidation strategy?

---

### Q24: Database queries in `app.py` HR endpoints don't use indexes. Looking at queries like:

```python
cur.execute("""
    SELECT ht.id, ht.bill_id, ...
    FROM hr_tickets ht
    JOIN bills b ON ht.bill_id = b.id
    WHERE ht.status = ?
""", (status.lower(),))
```

What indexes would improve performance? What are the tradeoffs?

**Expected Answer:**
- **Index on `hr_tickets.status`:** Fast filtering by status
- **Index on `hr_tickets.bill_id`:** Faster JOIN with bills
- **Composite index:** (status, created_at) for sorted queries
- **Tradeoff:** Faster reads, slower writes, more storage

**Follow-up:** How would you analyze query performance? What tools would you use?

---

## 🧪 Testing & Debugging

### Q25: How would you test `llm_extractor_handler()`? What test cases are essential?

**Expected Answer:**
- **Unit tests:** Mock OpenAI client, test each extraction strategy
- **Test cases:**
  - Vision extraction success/failure
  - Regex extraction with various formats
  - LLM fallback with malformed JSON
  - Missing files, empty texts
  - Invalid file types
- **Integration tests:** Real API calls (expensive, use sparingly)
- **Edge cases:** Unicode characters, very long text, special characters in amounts

**Follow-up:** Write a test case for the `_parse_json_response()` function with various LLM output formats.

---

### Q26: The code has minimal logging. If a production issue occurs, how would you debug it?

**Expected Answer:**
- **Current:** Only print statements, no structured logging
- **Needed:** Structured logging (JSON format), log levels, request IDs
- **Key areas:** API calls, database operations, file processing
- **Tools:** Python logging module, structured loggers (structlog), centralized log aggregation

**Follow-up:** Add logging to `persist_handler()` with appropriate log levels. What should be logged?

---

### Q27: How would you test the full pipeline end-to-end? What mock data would you need?

**Expected Answer:**
- **Fixtures:** Sample bills (images, PDFs, text files)
- **Test data:** Various employee levels, amounts, edge cases
- **Mocks:** Mock OpenAI API responses, mock database
- **Integration:** Test with real database, real API (sandbox environment)
- **Coverage:** Happy path, error cases, edge cases

**Follow-up:** Write a pytest fixture for a complete test run with mocked external services.

---

## 🚀 Production Readiness

### Q28: What security vulnerabilities exist in the current implementation? How would you address them?

**Expected Answer:**
- **File upload:** No file type validation, no size limits, path traversal risk
- **SQL injection:** Uses parameterized queries (good), but validate inputs
- **API keys:** Stored in env (good), but need rotation mechanism
- **Authentication:** None - anyone can upload/approve
- **Input validation:** Minimal - employee_id, amounts not validated
- **CORS:** Not configured for frontend origins

**Follow-up:** Implement file upload security: validate file types, limit sizes, sanitize filenames.

---

### Q29: The system uses SQLite. What are the limitations for production? When would you migrate?

**Expected Answer:**
- **Limitations:** Single writer, no concurrent writes, not distributed
- **When to migrate:** High concurrency, multiple servers, need transactions
- **Migration target:** PostgreSQL, MySQL
- **Considerations:** ACID compliance, replication, backup strategies

**Follow-up:** Design a migration plan from SQLite to PostgreSQL. What changes are needed?

---

### Q30: How would you deploy this system to production? What infrastructure and configuration are needed?

**Expected Answer:**
- **Containerization:** Docker image with all dependencies
- **Web server:** Gunicorn/Uvicorn with multiple workers
- **Database:** PostgreSQL with connection pooling
- **File storage:** S3/MinIO instead of local disk
- **Caching:** Redis for policy cache, OCR results
- **Monitoring:** Health checks, metrics, alerting
- **CI/CD:** Automated testing, deployment pipeline

**Follow-up:** Write a Dockerfile for this application. What environment variables are needed?

---

## 💡 Bonus: Code Review Questions

### Q31: Review this code snippet from `normalize_handler()`:

```python
total = 0.0
for e in extr:
    amt = e.get("total_amount") or 0
    try:
        amt_val = float(amt)
    except Exception:
        amt_val = 0.0
    total += amt_val
```

What improvements would you suggest?

**Expected Answer:**
- **Issue:** Silent failure on conversion error (might hide bugs)
- **Better:** Log conversion failures, return structured error
- **Improvement:** Validate amount is positive, handle negative amounts
- **Edge case:** Very large numbers might cause overflow

---

### Q32: The code uses `os.getenv()` throughout. What's a better pattern for configuration management?

**Expected Answer:**
- **Current:** Scattered env access, no validation, no defaults documentation
- **Better:** Configuration class/module with validation
- **Options:** Pydantic Settings, python-decouple, configparser
- **Benefits:** Type safety, validation, centralized config, better defaults

**Follow-up:** Refactor the configuration loading to use Pydantic Settings.

---

## 📝 Summary

These questions test:
- ✅ Deep code understanding
- ✅ Architecture and design decisions
- ✅ Error handling and edge cases
- ✅ Performance optimization
- ✅ Security awareness
- ✅ Production readiness
- ✅ Testing strategies

**Expected Level:** Senior Engineer / Tech Lead

**Format:** 
- Start with high-level architecture questions
- Drill down into specific implementation details
- Explore edge cases and alternatives
- Discuss tradeoffs and improvements

---

**Good luck with your interview preparation!** 🎯


