# handlers.py
import os
import re
import json
import sqlite3
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# --- Config / constants ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
CHROMA_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
DB_PATH = os.getenv("DB_PATH", "backend/app/data/db.sqlite")

# Developer-provided uploaded file path (available in conversation environment)
# Keep as a convenience reference / metadata source. You can override via POLICY_PDF_PATH env var.
UPLOADED_POLICY_PATH = os.getenv("POLICY_PDF_PATH", "/mnt/data/Employee Reimbursement Policy.pdf")

if not OPENAI_API_KEY:
    # we don't raise here to keep handlers importable for some tests, but many functions will fail if key missing
    print("Warning: OPENAI_API_KEY not set. LLM calls will fail until configured.")

# --- OCR fallback (supports .pdf, .txt, and image files via OpenAI Vision or pytesseract) ---
def _ocr_fallback(path: str) -> str:
    """
    OCR reader that prefers OpenAI Vision, with safe fallbacks.

    Behavior:
    - If file is .txt: read and return text.
    - If file is image (.png/.jpg/.jpeg/.tiff/etc): try OpenAI Vision (preferred).
      - If Vision fails or not available, falls back to pytesseract.
    - If file is .pdf: try PyPDF2 text extraction first.
      - If PyPDF2 returns empty (likely scanned PDF), attempt to rasterize pages (Pillow + pdf2image)
        and send each page image to OpenAI Vision (preferred) or pytesseract (fallback).
    - Returns concatenated text (empty string if nothing extracted).
    """
    import base64
    import io
    from pathlib import Path
    text = ""
    p = Path(path)
    lower = p.suffix.lower()

    #   OpenAI Vision via OpenAI SDK Chat Completions API
    def _call_openai_vision_image(image_bytes: bytes):
        """
        Call OpenAI Vision API to extract text from image bytes.
        Uses chat.completions.create() with vision-capable models.
        """
        try:
            if not OPENAI_API_KEY:
                return None
            
            from openai import OpenAI
            client = OpenAI(api_key=OPENAI_API_KEY)
            
            # Get vision model from env or use default
            vision_model = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini")
            
            # Encode image to base64
            b64 = base64.b64encode(image_bytes).decode("utf-8")
            #  .decode("utf-8"):
            # This converts that bytes object into a standard Python string
            # We do this because the JSON library in Python expects a String, not Bytes, when building the final payload
            
            
            
            # This block of code is the core API request that sends both your instructions (Text) and the receipt (Image) to OpenAI to be processed
            response = client.chat.completions.create(
                model=vision_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Extract all textual content from this image. Return only the extracted text without any additional commentary or formatting. Preserve line breaks and structure."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{b64}",
                                    "detail": "high"  # Use high detail for better OCR accuracy
                                }
                            }
                        ]
                    }
                ],
                max_tokens=4000,  # Allow enough tokens for full document extraction
                temperature=0  # Deterministic output
            )
            
            # Extract text from response
            if response and response.choices and len(response.choices) > 0:
                content = response.choices[0].message.content
                if content:
                    return content.strip()
            
            return None
            
        except ImportError:
            # OpenAI SDK not installed
            print("OpenAI SDK not available. Install with: pip install openai")
            return None
        except Exception as e:
            # Vision API call failed - print debug message and allow fallback
            print(f"OpenAI Vision call failed: {str(e)}")
            return None

    try:
        # 1) plain text files: read directly
        if lower == ".txt":
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                try:
                    with open(path, "r", encoding="latin-1") as f:
                        return f.read()
                except Exception:
                    return ""

        # 2) PDF: try PyPDF2 first (text-based)
        if lower == ".pdf":
            try:
                from PyPDF2 import PdfReader
                reader = PdfReader(path)
                pages_text = []
                for pg in reader.pages:
                    pages_text.append(pg.extract_text() or "")
                full_text = "\n\n".join(pages_text).strip()
                if full_text:
                    return full_text
            except Exception:
                # continue to try image-based OCR for scanned PDF
                pass

            # If we reach here, either PyPDF2 failed or returned empty text (likely scanned PDF)
            # Try to convert PDF pages to images and call Vision/pytesseract on each page
            try:
                # pdf2image is optional; if not available, try direct fallback below
                from pdf2image import convert_from_path
                images = convert_from_path(path, dpi=200)
                page_texts = []
                for img in images:
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    img_bytes = buf.getvalue()
                    # Try OpenAI Vision first
                    vision_res = _call_openai_vision_image(img_bytes)
                    if vision_res:
                        page_texts.append(vision_res)
                        continue
                    # else fallback to pytesseract
                    try:
                        from PIL import Image
                        import pytesseract
                        page_texts.append(pytesseract.image_to_string(Image.open(io.BytesIO(img_bytes))))
                    except Exception:
                        page_texts.append("")
                return "\n\n".join(page_texts)
            except Exception as e:
                # pdf2image not available or failed: fall back to extracting raw bytes and try vision on whole file
                try:
                    with open(path, "rb") as f:
                        pdf_bytes = f.read()
                    vision_res = _call_openai_vision_image(pdf_bytes)
                    if vision_res:
                        return vision_res
                except Exception:
                    pass

            # final fallback for pdf: return empty string
            return ""

        # 3) image files: jpg/png/tiff/etc
        if lower in [".png", ".jpg", ".jpeg", ".jpe", ".tiff", ".tif", ".bmp", ".gif", ".webp"]:
            try:
                # read image bytes
                with open(path, "rb") as f:
                    img_bytes = f.read()
                
                # Try OpenAI Vision first (preferred method)
                vision_text = _call_openai_vision_image(img_bytes)
                if vision_text:
                    return vision_text
            except Exception as e:
                print(f"Error reading image for Vision OCR: {str(e)}")
                pass
            
            # Fallback to pytesseract if Vision failed or not available
            try:
                from PIL import Image
                import pytesseract
                img = Image.open(path)
                # Convert to RGB if needed (pytesseract requires RGB)
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                return pytesseract.image_to_string(img)
            except Exception as e:
                print(f"Pytesseract fallback failed: {str(e)}")
                return ""

        # 4) unknown file types: try to read as text, else return empty
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            return ""

    except Exception as e:
        print("Unexpected error in _ocr_fallback:", str(e))
        return ""

# --- Vision OCR handler ---
def vision_ocr_handler(input_payload):
    """
    Vision-first for images only. PDFs and TXT are handled by _ocr_fallback (PyPDF2/text).
    Input:  { files: ["path1", "path2", ...] }
    Output: { ocr_texts: ["text1", "text2", ...] }
    """
    files = input_payload.get("files", []) or []
    ocr_texts = []

    # Lazy import so handlers.py stays importable even without OpenAI SDK
    try:
        from openai import OpenAI
        client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
    except Exception:
        client = None

    import base64
    from pathlib import Path

    for fpath in files:
        p = Path(fpath)
        suffix = p.suffix.lower()
        text_out = ""

        # If PDF or text file: use existing _ocr_fallback (PyPDF2 or text)
        if suffix == ".pdf" or suffix == ".txt":
            text_out = _ocr_fallback(fpath)
            ocr_texts.append(text_out)
            continue

        # If it's an image file, try OpenAI Vision first (if client available)
        if suffix in [".png", ".jpg", ".jpeg", ".jpe", ".tiff", ".tif", ".bmp", ".gif", ".webp"]:
            # try Vision if OpenAI client exists
            if client is not None:
                try:
                    with open(fpath, "rb") as fh:
                        img_bytes = fh.read()
                    b64 = base64.b64encode(img_bytes).decode("utf-8")
                    
                    # Get model name and ensure it's correct (remove any -vision suffix)
                    vision_model = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini")
                    # Ensure model name is correct (remove -vision suffix if present)
                    if vision_model.endswith("-vision"):
                        vision_model = vision_model.replace("-vision", "")
                    # Default to gpt-4o-mini if invalid
                    if vision_model not in ["gpt-4o-mini", "gpt-4o"]:
                        vision_model = "gpt-4o-mini"
                    
                    # Use Chat Completions API (standard, reliable API)
                    resp = client.chat.completions.create(
                        model=vision_model,
                        messages=[
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Extract all textual content from this image. Return plain text only, preserving line breaks and structure."
                                    },
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": f"data:image/png;base64,{b64}",
                                            "detail": "high"
                                        }
                                    }
                                ]
                            }
                        ],
                        max_tokens=4000,
                        temperature=0
                    )
                    
                    # Extract text from Chat Completions API format
                    if resp and resp.choices and len(resp.choices) > 0:
                        content = resp.choices[0].message.content
                        if content:
                            text_out = content.strip()
                            
                except Exception as e:
                    # Vision failed — fall back silently below
                    print(f"Vision error for {fpath}: {e}")

            # If Vision produced no text, fallback to local OCR (pytesseract or txt/pdf)
            if not text_out or text_out.strip() == "":
                text_out = _ocr_fallback(fpath)

            ocr_texts.append(text_out)
            continue

        # For unknown suffixes, try fallback
        text_out = _ocr_fallback(fpath)
        ocr_texts.append(text_out)

    return {"ocr_texts": ocr_texts}

# --- LLM extractor handler (regex-first, LLM fallback) ---
import openai
openai.api_key = OPENAI_API_KEY

# prompt template for LLM fallback (keeps it short)
EXTRACT_PROMPT = (
    "You are an extractor. Input is raw OCR text for a single bill or invoice. "
    "Return a JSON object with keys:\n"
    "  total_amount (number or null), currency (string or null), date (YYYY-MM-DD or null),\n"
    "  vendor (string or null), invoice_number (string or null), gst_number (string or null),\n"
    "  employee_name_or_id (string or null), ocr_confidence (0-1 estimate).\n"
    "Return JSON only."
)

def _regex_extract_amount(text: str):
    """
    Try several regex patterns to extract the largest money amount in the text.
    Returns float(amount) or None.
    """
    if not text:
        return None
    # common patterns: ₹12,345.67, INR 12345, Total: 12345, Grand Total 12,345
    patterns = [
        r"₹\s*([\d,]+(?:\.\d+)?)",
        r"INR\s*([\d,]+(?:\.\d+)?)",
        r"Total\s*[:\-]?\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"Grand Total\s*[:\-]?\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"Amount\s*[:\-]?\s*₹?\s*([\d,]+(?:\.\d+)?)"
    ]
    candidates = []
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            try:
                val = float(m.group(1).replace(",", ""))
                candidates.append(val)
            except Exception:
                continue
    if not candidates:
        # fallback: pick largest integer-like number in text (maybe invoice has numbers)
        nums = re.findall(r"([\d]{3,}(?:,[\d]{3})*(?:\.\d+)?)", text)
        parsed = []
        for n in nums:
            try:
                parsed.append(float(n.replace(",", "")))
            except:
                pass
        if parsed:
            return max(parsed)
        return None
    # heuristics: often the largest candidate is the bill total
    return max(candidates)

def _regex_extract_date(text: str):
    if not text:
        return None
    # try several date formats and normalize to YYYY-MM-DD where possible
    # patterns: DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD
    m = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})", text)
    if m:
        return m.group(1)
    m = re.search(r"(\d{1,2}[-/]\d{1,2}[-/]\d{4})", text)
    if m:
        dd, mm, yyyy = re.split(r"[-/]", m.group(1))
        try:
            yy = int(yyyy); mm_i = int(mm); dd_i = int(dd)
            return f"{yy:04d}-{mm_i:02d}-{dd_i:02d}"
        except:
            return m.group(1)
    return None

def llm_extractor_handler(input_payload):
    """
    Structured extractor:
    - Input: { ocr_texts: [text1, text2, ...], files_optional: [path1, path2, ...], employee_level(optional), employee_id(optional) }
    - Output: { extracted: [ {total_amount, currency, date, vendor, invoice_number, gst_number, employee_name_or_id, ocr_confidence}, ... ] }
    Behavior:
      1) If files were passed and a file is an image, prefer calling OpenAI Vision to return JSON.
      2) Otherwise, try regex extraction on available OCR text; if fails, fallback to LLM JSON extraction.
    """
    texts = input_payload.get("ocr_texts", []) or []
    files = input_payload.get("files", []) or []   # optional: paths, useful to signal images
    extracted = []

    # helper to parse a model response string into JSON safely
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

    # structured prompt asking Vision to return JSON
    STRUCTURED_PROMPT = (
        "You are a precise extractor for invoices/bills. Given the image/text of a single bill, "
        "return STRICT JSON only with the following keys (use null when unknown):\n"
        "  total_amount (number), currency (string, e.g., 'INR'), date (YYYY-MM-DD or null),\n"
        "  vendor (string or null), invoice_number (string or null), gst_number (string or null),\n"
        "  employee_name_or_id (string or null), ocr_confidence (number between 0 and 1).\n"
        "Do not include any extra commentary — return JSON only."
    )

    # Try to use OpenAI Vision for image files (if present)
    try:
        from openai import OpenAI
        client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
    except Exception:
        client = None

    # iterate over items (prefer pairing files with texts if both provided)
    # build pairs: if texts length == files length, use pairs, else treat texts as standalone
    pairs = []
    if files and len(files) == len(texts):
        pairs = list(zip(files, texts))
    elif files and len(files) > 0 and len(texts) == 0:
        # no OCR text, use file paths only
        pairs = [(f, None) for f in files]
    else:
        # no files or unequal counts: just use texts (files may be None)
        pairs = [(None, t) for t in texts]

    for fpath, txt in pairs:
        # default extracted object (NULLs)
        default_obj = {
            "total_amount": None,
            "currency": None,
            "date": None,
            "vendor": None,
            "invoice_number": None,
            "gst_number": None,
            "employee_name_or_id": input_payload.get("employee_id") or None,
            "ocr_confidence": 0.0
        }

        # If file is an image and Vision client is available: request structured JSON directly
        if fpath and client is not None:
            from pathlib import Path
            suf = Path(fpath).suffix.lower()
            if suf in [".png", ".jpg", ".jpeg", ".jpe", ".tiff", ".tif", ".bmp", ".gif", ".webp"]:
                try:
                    import base64
                    with open(fpath, "rb") as fh:
                        b = fh.read()
                    b64 = base64.b64encode(b).decode("utf-8")

                    # Get model name and ensure it's correct
                    vision_model = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini")
                    if vision_model.endswith("-vision"):
                        vision_model = vision_model.replace("-vision", "")
                    if vision_model not in ["gpt-4o-mini", "gpt-4o"]:
                        vision_model = "gpt-4o-mini"

                    # Use Chat Completions API for Vision (reliable standard API)
                    resp = client.chat.completions.create(
                        model=vision_model,
                        messages=[
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": STRUCTURED_PROMPT},
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": f"data:image/png;base64,{b64}",
                                            "detail": "high"
                                        }
                                    }
                                ]
                            }
                        ],
                        max_tokens=1024,
                        temperature=0
                    )
                    
                    # Extract textual output from response
                    resp_text = ""
                    if resp and resp.choices and len(resp.choices) > 0:
                        resp_text = resp.choices[0].message.content or ""
                    
                    # Try parse
                    parsed = _parse_json_response(resp_text)
                    if parsed:
                        # ensure numeric typed total_amount
                        try:
                            if parsed.get("total_amount") is not None:
                                parsed["total_amount"] = float(parsed["total_amount"])
                        except:
                            parsed["total_amount"] = None
                        # fill employee id if missing
                        if not parsed.get("employee_name_or_id"):
                            parsed["employee_name_or_id"] = input_payload.get("employee_id") or None
                        # ensure ocr_confidence present
                        if parsed.get("ocr_confidence") is None:
                            parsed["ocr_confidence"] = 0.9
                        extracted.append(parsed)
                        continue
                except Exception as e:
                    # Vision failed; continue to fallback below
                    print("Vision structured extraction failed:", e)

        # If we get here: fallback to regex-first on txt (or if no txt, try to extract text via _ocr_fallback on file)
        content_text = txt
        if not content_text and fpath:
            content_text = _ocr_fallback(fpath)

        # Try regex extraction (reuse earlier helper _regex_extract_amount and _regex_extract_date)
        amt = _regex_extract_amount(content_text or "")
        date = _regex_extract_date(content_text or "")
        vendor = None
        gst = None
        invoice_no = None
        lines = [l.strip() for l in (content_text or "").splitlines() if l.strip()]
        for ln in lines[:6]:
            if re.search(r"\bVendor\b", ln, re.IGNORECASE):
                vendor = ln.split(":", 1)[-1].strip()
                break
        if not vendor and lines:
            vendor = lines[0][:120]
        g = re.search(r"([0-9A-Z]{2}[A-Z0-9]{10}[A-Z0-9]{3})", content_text or "")
        if g:
            gst = g.group(1)
        inv = re.search(r"(Invoice\s*No\.?|Inv#|Invoice Number)\s*[:\-]?\s*([A-Za-z0-9\-\/]+)", content_text or "", re.IGNORECASE)
        if inv:
            invoice_no = inv.group(2)

        if amt is not None:
            obj = {
                "total_amount": float(amt),
                "currency": "INR",
                "date": date,
                "vendor": vendor,
                "invoice_number": invoice_no,
                "gst_number": gst,
                "employee_name_or_id": input_payload.get("employee_id") or None,
                "ocr_confidence": 0.7
            }
            extracted.append(obj)
            continue

        # final fallback: ask LLM (non-vision) for structured JSON from content_text
        if content_text:
            try:
                if client is None:
                    # Create client if not already available
                    try:
                        from openai import OpenAI
                        client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
                    except Exception:
                        client = None
                
                if client:
                    resp = client.chat.completions.create(
                        model=os.getenv("OPENAI_LLM_MODEL", "gpt-4o-mini"),
                        messages=[
                            {"role": "system", "content": STRUCTURED_PROMPT},
                            {"role": "user", "content": content_text}
                        ],
                        max_tokens=512,
                        temperature=0
                    )
                    content = resp.choices[0].message.content if resp and resp.choices else None
                else:
                    content = None
                
                if not content:
                    # Skip parsing if no content received
                    extracted.append(default_obj)
                    continue
                    
                parsed = _parse_json_response(content)
                if parsed:
                    try:
                        if parsed.get("total_amount") is not None:
                            parsed["total_amount"] = float(parsed["total_amount"])
                    except:
                        parsed["total_amount"] = None
                    if not parsed.get("employee_name_or_id"):
                        parsed["employee_name_or_id"] = input_payload.get("employee_id") or None
                    if parsed.get("ocr_confidence") is None:
                        parsed["ocr_confidence"] = 0.5
                    extracted.append(parsed)
                    continue
            except Exception:
                pass

        # if everything fails, append default
        extracted.append(default_obj)

    return {"extracted": extracted}

# --- Normalize handler ---
def normalize_handler(input_payload):
    """
    Input: { extracted: [ {total_amount,...}, ... ], employee_level(optional), employee_id(optional) }
    Output: { submission_total: X, bills: [ {total_amount, ...}], employee_level: 'SDE-1' }
    """
    extr = input_payload.get("extracted", []) or []
    bills = []
    total = 0.0
    for e in extr:
        amt = e.get("total_amount") or 0
        try:
            amt_val = float(amt)
        except Exception:
            amt_val = 0.0
        total += amt_val
        bills.append({**e, "total_amount": amt_val})
    level = input_payload.get("employee_level")
    employee_id = input_payload.get("employee_id")
    return {"submission_total": total, "bills": bills, "employee_level": level, "employee_id": employee_id}

# --- Policy retriever handler using LangChain Chroma wrapper ---
def policy_retriever_handler(input_payload):
    """
    Input: { employee_level: 'SDE-1' }
    Output: { policy_text, policy_meta }
    """
    level = input_payload.get("employee_level")
    if not level:
        return {"policy_text": None, "policy_meta": None}

    try:
        from langchain_chroma import Chroma
        from langchain_openai import OpenAIEmbeddings

        emb = OpenAIEmbeddings(model=EMBED_MODEL, openai_api_key=OPENAI_API_KEY)
        store = Chroma(persist_directory=CHROMA_DIR, embedding_function=emb, collection_name="policies")

        query_text = f"policy for {level} reimbursement slab"
        docs = store.similarity_search(query_text, k=1)

        if docs and len(docs) > 0:
            doc0 = docs[0]
            text = getattr(doc0, "page_content", None) or (doc0.get("page_content") if isinstance(doc0, dict) else str(doc0))
            meta = getattr(doc0, "metadata", None) or (doc0.get("metadata") if isinstance(doc0, dict) else {})
            return {"policy_text": text, "policy_meta": meta}
        else:
            return {"policy_text": None, "policy_meta": None}
    except Exception as e:
        # fallback to chromadb direct client (legacy) - try to load from CHROMA_DIR
        try:
            import chromadb
            from chromadb.config import Settings
            client = chromadb.Client(Settings(chroma_db_impl="duckdb+parquet", persist_directory=CHROMA_DIR))
            coll = client.get_collection("policies")
            res = coll.query(query_texts=[f"policy for {level} reimbursement slab"], n_results=1)
            docs = res.get("documents", [[]])
            metas = res.get("metadatas", [[]])
            if docs and metas and len(docs[0]) > 0:
                return {"policy_text": docs[0][0], "policy_meta": metas[0][0]}
        except Exception:
            print("policy_retriever_handler error:", str(e))
        return {"policy_text": None, "policy_meta": None}

# --- Compute reimbursement ---
def compute_handler(input_payload):
    """
    Input: { submission_total, policy_meta }
    Output: { reimbursed, surplus, slab }
    """
    total = float(input_payload.get("submission_total", 0.0) or 0.0)
    meta = input_payload.get("policy_meta") or {}
    slab = float(meta.get("max_reimbursement") or 0.0)
    reimbursed = min(total, slab)
    surplus = total - reimbursed
    return {"reimbursed": reimbursed, "surplus": surplus, "slab": slab}

# --- SQLite persistence helpers ---
def _ensure_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id TEXT, employee_level TEXT, total_amount REAL, currency TEXT, date TEXT, vendor TEXT, attachments TEXT, created_at TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS reimbursements (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bill_id INTEGER, reimbursed_amount REAL, surplus_amount REAL, created_at TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS hr_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bill_id INTEGER, surplus_amount REAL, status TEXT, hr_decision_amount REAL, hr_comment TEXT, created_at TEXT
    )""")
    conn.commit()
    return conn

def persist_handler(input_payload):
    """
    Input: { bills, employee_id, employee_level, reimbursed, surplus, submission_total, policy_meta }
    Returns: { bill_id, reimbursement_id, hr_ticket_id (or None) }
    """
    bills = input_payload.get("bills", []) or []
    emp_id = input_payload.get("employee_id")
    emp_level = input_payload.get("employee_level")
    reimbursed = float(input_payload.get("reimbursed", 0.0) or 0.0)
    surplus = float(input_payload.get("surplus", 0.0) or 0.0)
    conn = _ensure_db()
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()
    total_amount = float(input_payload.get("submission_total", sum((b.get("total_amount") or 0) for b in bills)))
    attachments = json.dumps([b.get("attachment") for b in bills])
    cur.execute("INSERT INTO bills (employee_id, employee_level, total_amount, currency, date, vendor, attachments, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (emp_id, emp_level, total_amount, "INR", None, None, attachments, now))
    bill_id = cur.lastrowid
    cur.execute("INSERT INTO reimbursements (bill_id, reimbursed_amount, surplus_amount, created_at) VALUES (?, ?, ?, ?)",
                (bill_id, reimbursed, surplus, now))
    reimburse_id = cur.lastrowid
    hr_ticket_id = None
    if surplus > 0.0:
        cur.execute("INSERT INTO hr_tickets (bill_id, surplus_amount, status, created_at) VALUES (?, ?, ?, ?)",
                    (bill_id, surplus, "open", now))
        hr_ticket_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {"bill_id": bill_id, "reimbursement_id": reimburse_id, "hr_ticket_id": hr_ticket_id}

# --- HR notify handler ---
def hr_notify_handler(input_payload):
    """
    Simple HR notification for prototype: logs and returns ticket summary.
    """
    ticket = {
        "employee_id": input_payload.get("employee_id"),
        "surplus": input_payload.get("surplus"),
        "note": "HR ticket created; check DB for details"
    }
    # For production: send email or Slack webhook here
    print("HR Notification:", ticket)
    return {"hr_notification": ticket}

# --- HTTP response handler ---
def http_response_handler(input_payload):
    """
    Returns a JSON-serializable summary to the API caller.
    """
    return {
        "bill_id": input_payload.get("bill_id"),
        "reimbursement_id": input_payload.get("reimbursement_id"),
        "hr_ticket_id": input_payload.get("hr_ticket_id"),
        "reimbursed": input_payload.get("reimbursed"),
        "surplus": input_payload.get("surplus"),
        "policy_meta": input_payload.get("policy_meta")
    }


