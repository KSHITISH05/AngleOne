# Interview Questions - Detailed Answers & Code References

This document provides detailed answers and code references for the interview questions.

---

## Quick Reference: Key Code Locations

### Core Files
- **Handlers:** `backend/app/langgraph/handlers.py` (759 lines)
- **Pipeline:** `backend/app/langgraph/run_flow_shim.py` (38 lines)
- **API:** `backend/app/api/app.py` (315 lines)

### Key Functions
- `vision_ocr_handler()` - Lines 267-307
- `_ocr_fallback()` - Lines 26-307
- `llm_extractor_handler()` - Lines 379-603
- `normalize_handler()` - Lines 606-624
- `policy_retriever_handler()` - Lines 627-667
- `compute_handler()` - Lines 670-680
- `persist_handler()` - Lines 700-728

---

## Detailed Answers with Code

### Q4: OCR Fallback Strategy (Detailed)

**Code Reference:** `handlers.py` lines 26-307

```python
def _ocr_fallback(path: str) -> str:
    """
    OCR reader that prefers OpenAI Vision, with safe fallbacks.
    Behavior:
    - If file is .txt: read and return text.
    - If file is image (.png/.jpg/.jpeg/.tiff/etc): try OpenAI Vision (preferred).
      - If Vision fails or not available, falls back to pytesseract.
    - If file is .pdf: try PyPDF2 text extraction first.
      - If PyPDF2 returns empty (likely scanned PDF), attempt to rasterize pages
        and send each page image to OpenAI Vision (preferred) or pytesseract (fallback).
    """
```

**Decision Tree:**
1. **Text Files** → Direct read (fastest, no processing)
2. **Images** → Vision API → pytesseract → Empty string
3. **PDFs** → PyPDF2 → If empty: Rasterize → Vision → pytesseract → Empty

**Why this order?**
- Cost optimization: Free/cheap methods first
- Speed: Fast methods before slow API calls
- Quality: Best quality last (but most reliable)

**Key Code Pattern:**
```python
if lower == ".txt":
    # Fast path - direct read
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()
elif lower == ".pdf":
    # Try PyPDF2 first
    text = extract_with_pypdf2(path)
    if not text.strip():
        # Scanned PDF - rasterize and OCR
        text = rasterize_and_ocr_pdf(path)
    return text
```

---

### Q7: LLM Extractor Three Strategies (Detailed)

**Code Reference:** `handlers.py` lines 379-603

#### Strategy 1: Vision Direct JSON Extraction
```python
# Lines 449-513
if fpath and client is not None:
    suf = Path(fpath).suffix.lower()
    if suf in [".png", ".jpg", ".jpeg", ...]:
        # Read image, encode base64, call Vision API with structured prompt
        resp = client.chat.completions.create(
            model=vision_model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": STRUCTURED_PROMPT},
                    {"type": "image_url", "image_url": {...}}
                ]
            }]
        )
        parsed = _parse_json_response(resp_text)
```

**When used:** Image files, Vision API available
**Advantage:** Highest accuracy, single API call
**Cost:** ~$0.001-0.01 per image

#### Strategy 2: Regex Extraction
```python
# Lines 520-552
amt = _regex_extract_amount(content_text or "")
date = _regex_extract_date(content_text or "")
# ... extract vendor, GST, invoice number ...
if amt is not None:
    obj = {
        "total_amount": float(amt),
        "currency": "INR",
        # ... other fields
        "ocr_confidence": 0.7
    }
    extracted.append(obj)
    continue
```

**When used:** OCR text available, regex patterns match
**Advantage:** Fast, free, deterministic
**Limitation:** Only works for structured formats

#### Strategy 3: LLM Text Extraction
```python
# Lines 554-598
resp = client.chat.completions.create(
    model=os.getenv("OPENAI_LLM_MODEL", "gpt-4o-mini"),
    messages=[
        {"role": "system", "content": STRUCTURED_PROMPT},
        {"role": "user", "content": content_text}
    ]
)
parsed = _parse_json_response(content)
```

**When used:** Regex fails, text is available
**Advantage:** Handles unstructured formats
**Cost:** ~$0.0001-0.001 per bill

---

### Q13: Transaction Management Issue (Detailed)

**Current Code (Problematic):**
```python
# handlers.py lines 710-727
conn = _ensure_db()
cur = conn.cursor()
now = datetime.utcnow().isoformat()

cur.execute("INSERT INTO bills ...")  # Statement 1
bill_id = cur.lastrowid

cur.execute("INSERT INTO reimbursements ...")  # Statement 2
reimburse_id = cur.lastrowid

if surplus > 0.0:
    cur.execute("INSERT INTO hr_tickets ...")  # Statement 3
    hr_ticket_id = cur.lastrowid

conn.commit()  # All or nothing... but no rollback on error
conn.close()
```

**Problem:** If Statement 2 fails, Statement 1 is already committed (auto-commit might be on)

**Improved Code:**
```python
conn = _ensure_db()
cur = conn.cursor()

try:
    cur.execute("BEGIN")  # Explicit transaction
    now = datetime.utcnow().isoformat()
    
    cur.execute("INSERT INTO bills ...")
    bill_id = cur.lastrowid
    
    cur.execute("INSERT INTO reimbursements ...")
    reimburse_id = cur.lastrowid
    
    if surplus > 0.0:
        cur.execute("INSERT INTO hr_tickets ...")
        hr_ticket_id = cur.lastrowid
    
    conn.commit()
except Exception as e:
    conn.rollback()
    raise e
finally:
    conn.close()
```

**Better Pattern (Context Manager):**
```python
from contextlib import contextmanager

@contextmanager
def db_transaction():
    conn = _ensure_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

# Usage:
with db_transaction() as conn:
    cur = conn.cursor()
    cur.execute("INSERT INTO bills ...")
    # ... rest of operations
```

---

### Q15: Race Condition in HR Approval (Detailed)

**Current Code (Vulnerable):**
```python
# app.py lines 237-253
cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))
t = cur.fetchone()
if t[3] == 'approved':  # Check status
    conn.close()
    return {"status": "already_approved"}

# ... time gap here - another request could approve ...

# Update ticket
cur.execute("""
    UPDATE hr_tickets 
    SET status = ?, hr_decision_amount = ?, hr_comment = ?, created_at = ? 
    WHERE id = ?
""", ("approved", hr_decision_amount, hr_comment, now, ticket_id))
```

**Race Condition Scenario:**
1. Request A reads ticket (status = "open")
2. Request B reads ticket (status = "open")
3. Request A updates to "approved"
4. Request B updates to "approved" (overwrites A's comment)

**Solution: Optimistic Locking with WHERE Clause**
```python
cur.execute("""
    UPDATE hr_tickets 
    SET status = ?, hr_decision_amount = ?, hr_comment = ?, created_at = ? 
    WHERE id = ? AND status = 'open'
""", ("approved", hr_decision_amount, hr_comment, now, ticket_id))

rows_affected = cur.rowcount
conn.commit()

if rows_affected == 0:
    # Ticket was already approved/rejected
    return {"status": "already_processed", "error": "Ticket status changed"}
```

**Better: Version-based Optimistic Locking**
```python
# Add version column to hr_tickets
ALTER TABLE hr_tickets ADD COLUMN version INTEGER DEFAULT 0;

# Update with version check
cur.execute("""
    UPDATE hr_tickets 
    SET status = ?, version = version + 1
    WHERE id = ? AND version = ?
""", ("approved", ticket_id, current_version))
```

---

### Q17: Async/Sync Mismatch (Detailed)

**Current Code:**
```python
# app.py line 71
async def ingest(...):
    # ... file operations ...
    result = run_flow(payload)  # BLOCKS the event loop!
    return JSONResponse(status_code=200, content=result)
```

**Problem:** 
- FastAPI runs async functions in event loop
- Synchronous `run_flow()` blocks the loop
- Defeats purpose of async - can't handle concurrent requests efficiently

**Solutions:**

**Option 1: Use Thread Pool Executor**
```python
import asyncio
from concurrent.futures import ThreadPoolExecutor

executor = ThreadPoolExecutor(max_workers=4)

async def ingest(...):
    # ... file operations ...
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(executor, run_flow, payload)
    return JSONResponse(status_code=200, content=result)
```

**Option 2: Make Pipeline Async**
```python
async def run_flow_async(payload):
    v = await vision_ocr_handler_async({"files": payload.get("files", [])})
    extracted = await llm_extractor_handler_async({...})
    # ... make all handlers async
    return resp

async def ingest(...):
    result = await run_flow_async(payload)
    return JSONResponse(status_code=200, content=result)
```

**Option 3: Remove Async (Simplest)**
```python
def ingest(...):  # Not async
    result = run_flow(payload)  # Synchronous is fine
    return JSONResponse(status_code=200, content=result)
```

---

### Q22: Performance Optimization (Detailed)

**Current Sequential Processing:**
```python
# run_flow_shim.py - processes files one by one
for fpath in files:
    text = vision_ocr_handler({"files": [fpath]})  # Sequential
```

**Optimized Parallel Processing:**
```python
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed

def process_file_parallel(fpath):
    """Process single file"""
    return vision_ocr_handler({"files": [fpath]})

async def run_flow_parallel(payload):
    files = payload.get("files", [])
    
    # Parallel OCR processing
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(process_file_parallel, f): f for f in files}
        
        ocr_results = []
        for future in as_completed(futures):
            result = future.result()
            ocr_results.append(result)
    
    # Combine results
    all_ocr_texts = [r["ocr_texts"][0] for r in ocr_results]
    
    # Continue with extraction (can also be parallelized)
    # ...
```

**Performance Comparison:**
- **Sequential:** 10 files × 5 seconds = 50 seconds
- **Parallel (5 workers):** max(5s, 5s, 5s, 5s, 5s) = 10 seconds (2 batches)

**Considerations:**
- API rate limits (OpenAI: ~500 requests/minute)
- Memory usage (loading multiple files)
- Database connection pool limits

---

### Q25: Testing Strategy (Detailed)

**Unit Test Example:**
```python
import pytest
from unittest.mock import Mock, patch
from backend.app.langgraph.handlers import llm_extractor_handler

def test_llm_extractor_vision_success():
    """Test Vision API extraction success"""
    mock_client = Mock()
    mock_client.chat.completions.create.return_value = Mock(
        choices=[Mock(message=Mock(content='{"total_amount": 1000, "currency": "INR"}'))]
    )
    
    with patch('backend.app.langgraph.handlers.OpenAI', return_value=mock_client):
        result = llm_extractor_handler({
            "files": ["test_image.png"],
            "ocr_texts": [],
            "employee_id": "test_001"
        })
    
    assert result["extracted"][0]["total_amount"] == 1000
    assert result["extracted"][0]["currency"] == "INR"

def test_llm_extractor_regex_fallback():
    """Test regex extraction when Vision unavailable"""
    input_text = "Total Amount: ₹5000\nDate: 2024-01-15"
    
    result = llm_extractor_handler({
        "ocr_texts": [input_text],
        "employee_id": "test_001"
    })
    
    assert result["extracted"][0]["total_amount"] == 5000.0
    assert result["extracted"][0]["date"] == "2024-01-15"
```

**Integration Test Example:**
```python
@pytest.fixture
def sample_bill_image():
    """Create a test bill image"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (800, 600), color='white')
    draw = ImageDraw.Draw(img)
    draw.text((10, 10), "Invoice\nTotal: ₹1000", fill='black')
    return img

def test_full_pipeline_integration(sample_bill_image, tmp_path):
    """Test complete pipeline with real file"""
    # Save test image
    test_file = tmp_path / "bill.png"
    sample_bill_image.save(test_file)
    
    # Run pipeline
    from backend.app.langgraph.run_flow_shim import run_flow
    result = run_flow({
        "employee_id": "test_001",
        "employee_level": "SDE-1",
        "files": [str(test_file)]
    })
    
    assert "reimbursed" in result
    assert "surplus" in result
    assert result["bill_id"] is not None
```

---

### Q28: Security Vulnerabilities (Detailed)

**1. File Upload Security:**

```python
# Current code (app.py lines 86-93)
for up in files:
    ext = Path(up.filename).suffix or ".dat"
    unique_name = f"{uuid.uuid4().hex}{ext}"
    dst = UPLOAD_DIR / unique_name
    with open(dst, "wb") as f:
        shutil.copyfileobj(up.file, f)
```

**Issues:**
- No file type validation (could upload .exe, .php)
- No size limit (could cause DoS)
- Filename not sanitized (path traversal risk)
- No virus scanning

**Improved:**
```python
import magic  # python-magic for file type detection
from pathlib import Path

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.pdf', '.txt'}
ALLOWED_MIME_TYPES = {
    'image/png', 'image/jpeg', 'application/pdf', 'text/plain'
}

def validate_file(file: UploadFile) -> bool:
    """Validate uploaded file"""
    # Check extension
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Invalid file type: {ext}")
    
    # Check size (read in chunks to avoid loading large files)
    size = 0
    for chunk in file.file:
        size += len(chunk)
        if size > MAX_FILE_SIZE:
            raise HTTPException(400, f"File too large: {size} bytes")
    
    # Verify MIME type (actual file content)
    file.file.seek(0)
    mime_type = magic.from_buffer(file.file.read(1024), mime=True)
    if mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(400, f"Invalid file content: {mime_type}")
    
    file.file.seek(0)  # Reset for later use
    return True
```

**2. SQL Injection Prevention:**

**Current code is safe (uses parameterized queries):**
```python
cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))  # ✅ Safe
```

**But input validation is missing:**
```python
def validate_ticket_id(ticket_id: int):
    if ticket_id <= 0:
        raise HTTPException(400, "Invalid ticket ID")
    if ticket_id > 2147483647:  # SQLite INTEGER max
        raise HTTPException(400, "Ticket ID out of range")
```

**3. Authentication Missing:**

```python
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    # Verify JWT token
    payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    return payload

@app.post("/ingest")
async def ingest(
    employee_id: str = Form(...),
    credentials: dict = Depends(verify_token),
    ...
):
    # Now authenticated
    # Verify employee_id matches token
    if employee_id != credentials.get("employee_id"):
        raise HTTPException(403, "Access denied")
```

---

### Q30: Production Deployment (Detailed)

**Dockerfile:**
```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Environment variables
ENV PYTHONUNBUFFERED=1
ENV DB_PATH=/app/data/db.sqlite
ENV CHROMA_PERSIST_DIR=/app/chroma_db

# Create directories
RUN mkdir -p /app/data /app/uploads /app/chroma_db

# Expose port
EXPOSE 8000

# Run application
CMD ["uvicorn", "backend.app.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```

**docker-compose.yml:**
```yaml
version: '3.8'

services:
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      - OPENAI_API_KEY=${OPENAI_API_KEY}
      - DATABASE_URL=postgresql://user:pass@db:5432/reimbursement
    volumes:
      - ./uploads:/app/uploads
      - ./chroma_db:/app/chroma_db
    depends_on:
      - db
      - redis
    
  db:
    image: postgres:15
    environment:
      POSTGRES_DB: reimbursement
      POSTGRES_USER: user
      POSTGRES_PASSWORD: pass
    volumes:
      - postgres_data:/var/lib/postgresql/data
  
  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data

volumes:
  postgres_data:
  redis_data:
```

**requirements.txt:**
```
fastapi==0.104.1
uvicorn[standard]==0.24.0
streamlit==1.28.0
openai==1.3.0
langchain-chroma==0.1.0
chromadb==0.4.15
pytesseract==0.3.10
PyPDF2==3.0.1
pdf2image==1.16.3
pillow==10.1.0
python-dotenv==1.0.0
psycopg2-binary==2.9.9
redis==5.0.1
```

---

## Code Snippets for Testing

### Test _parse_json_response()
```python
def test_parse_json_response_clean_json():
    from backend.app.langgraph.handlers import llm_extractor_handler
    # Access the nested function via closure
    # Or extract to module level for testing
    
    json_str = '{"total_amount": 1000, "currency": "INR"}'
    result = _parse_json_response(json_str)
    assert result == {"total_amount": 1000, "currency": "INR"}

def test_parse_json_response_with_text():
    json_str = 'Here is the result: {"total_amount": 1000, "currency": "INR"} Thanks!'
    result = _parse_json_response(json_str)
    assert result == {"total_amount": 1000, "currency": "INR"}

def test_parse_json_response_invalid():
    result = _parse_json_response("Not JSON at all")
    assert result is None
```

---

This document provides code-level details for comprehensive interview preparation. Study these patterns and be ready to discuss tradeoffs, alternatives, and improvements.


