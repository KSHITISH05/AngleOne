# app.py - FastAPI server for bill ingestion + HR endpoints
import os
import sqlite3
from pathlib import Path
from datetime import datetime
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse
import shutil
import uuid
from dotenv import load_dotenv

load_dotenv()

# ensure your project root is the working dir or adjust paths accordingly
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# ensure uploads folder exists
UPLOAD_DIR = PROJECT_ROOT / "backend" / "app" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Frontend directory
FRONTEND_DIR = PROJECT_ROOT / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)

# Database path
DB_PATH = os.getenv("DB_PATH", str(PROJECT_ROOT / "backend" / "app" / "data" / "db.sqlite"))

# Import your shim runner (the one that runs the flow)
# It should expose run_flow(payload) that expects:
# { "employee_id", "employee_level", "files":[file_paths ...] }
from backend.app.langgraph.run_flow_shim import run_flow
# rom ... import run_flow: This is a crucial import. It pulls in a function from another file (run_flow_shim.py). This function likely contains the "AI" or "LangGraph" logic that actually reads the bill images/PDFs and extracts data
app = FastAPI(title="Bill Reimbursement API (Prototype)")
# app = FastAPI(...): Initializes the web server application.

# Database helper
def _get_db_conn():
    """Get database connection and ensure tables exist"""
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

# Purpose: This is a utility function called whenever an endpoint needs to talk to the database.
# os.makedirs: Ensures the folder for the database exists.
# sqlite3.connect: Opens the connection.
# CREATE TABLE: It defines three tables if they don't exist yet:
# bills: Stores raw info about the uploaded bill (employee ID, vendor, total, etc.).
# reimbursements: Stores the calculated reimbursement (how much the company pays vs. how much is "surplus" over the limit).
# hr_tickets: Stores items that require manual HR review (usually when a bill exceeds the allowed limit).


@app.get("/", response_class=HTMLResponse)
def index():
    # simple HTML form for manual testing
    return """
    <html>
      <body>
        <h2>Upload bills (multiple files)</h2>
        <form action="/ingest" enctype="multipart/form-data" method="post">
          Employee ID: <input name="employee_id" value="ravi_001"/><br/>
          Employee Level: <input name="employee_level" value="SDE-1"/><br/>
          Files: <input name="files" type="file" multiple/><br/><br/>
          <input type="submit" value="Upload and Run"/>
        </form>
      </body>
    </html>
    """

@app.post("/ingest")
async def ingest(
    employee_id: str = Form(...),
    employee_level: str = Form(...),
    files: list[UploadFile] = File(...)
):
    """
    Accept multiple uploaded files (images, pdfs, or txt). Saves them to disk,
    calls your run_flow(payload) shim, and returns the JSON result.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    saved_paths = []
    try:
        for up in files:
            ext = Path(up.filename).suffix or ".dat"
            unique_name = f"{uuid.uuid4().hex}{ext}"
            dst = UPLOAD_DIR / unique_name
            # write file to disk
            with open(dst, "wb") as f:
                shutil.copyfileobj(up.file, f)
            saved_paths.append(str(dst))

              #It loops through every uploaded file.
              # uuid.uuid4(): Generates a random, unique name for the file (e.g., a1b2c3d4.jpg) so that if two people upload "receipt.jpg", they don't overwrite each other.
             # shutil.copyfileobj: Efficiently writes the uploaded file data to your hard drive.
             # saved_paths: Keeps a list of where the files were saved.
    finally:
        # close file objects
        for up in files:
            try:
                up.file.close()
            except:
                pass

    # Build payload for your run_flow shim
    payload = {
        "employee_id": employee_id,
        "employee_level": employee_level,
        "files": saved_paths
    }

    # Run the flow (synchronous)
    try:
        result = run_flow(payload)
    except Exception as e:
        # If something inside the pipeline fails, return 500 with message
        return JSONResponse(status_code=500, content={"error": str(e)})

    # Return the result JSON
    return JSONResponse(status_code=200, content=result)

@app.get("/health")
def health():
    return {"status": "ok"}

# --- HR Endpoints ---

@app.get("/hr/tickets")
def list_hr_tickets(status: str = "open"):
    """List HR tickets with optional status filter (open, approved, rejected)"""
    conn = _get_db_conn()
    cur = conn.cursor()
    
    if status.lower() in ["open", "approved", "rejected"]:
        cur.execute("""
            SELECT 
                ht.id, ht.bill_id, ht.surplus_amount, ht.status, ht.hr_decision_amount, ht.hr_comment,
                b.employee_id, b.employee_level, b.total_amount as submission_total
            FROM hr_tickets ht
            JOIN bills b ON ht.bill_id = b.id
            WHERE ht.status = ?
            ORDER BY ht.created_at DESC
        """, (status.lower(),))
    else:
        cur.execute("""
            SELECT 
                ht.id, ht.bill_id, ht.surplus_amount, ht.status, ht.hr_decision_amount, ht.hr_comment,
                b.employee_id, b.employee_level, b.total_amount as submission_total
            FROM hr_tickets ht
            JOIN bills b ON ht.bill_id = b.id
            ORDER BY ht.created_at DESC
        """)
    
    rows = cur.fetchall()
    conn.close()
    
    tickets = []
    for row in rows:
        tickets.append({
            "ticket_id": row[0],
            "bill_id": row[1],
            "surplus_amount": row[2],
            "status": row[3],
            "hr_decision_amount": row[4],
            "hr_comment": row[5],
            "employee_id": row[6],
            "employee_level": row[7],
            "submission_total": row[8]
        })
    
    return {"tickets": tickets}

@app.get("/hr/tickets/{ticket_id}")
def get_ticket_details(ticket_id: int):
    """Get detailed information about a specific HR ticket"""
    conn = _get_db_conn()
    cur = conn.cursor()
    
    # Fetch ticket
    cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))
    t = cur.fetchone()
    if not t:
        conn.close()
        raise HTTPException(status_code=404, detail="Ticket not found")
    
    # Fetch bill and reimbursement
    bill_id = t[1]
    cur.execute("SELECT * FROM bills WHERE id = ?", (bill_id,))
    bill_row = cur.fetchone()
    
    cur.execute("SELECT * FROM reimbursements WHERE bill_id = ?", (bill_id,))
    reimburse_row = cur.fetchone()
    
    conn.close()
    
    # Convert to dicts
    ticket_dict = {
        "id": t[0],
        "bill_id": t[1],
        "surplus_amount": t[2],
        "status": t[3],
        "hr_decision_amount": t[4],
        "hr_comment": t[5],
        "created_at": t[6]
    }
    
    bill_dict = None
    if bill_row:
        bill_dict = {
            "id": bill_row[0],
            "employee_id": bill_row[1],
            "employee_level": bill_row[2],
            "total_amount": bill_row[3],
            "currency": bill_row[4],
            "date": bill_row[5],
            "vendor": bill_row[6],
            "attachments": bill_row[7],
            "created_at": bill_row[8]
        }
    
    reimburse_dict = None
    if reimburse_row:
        reimburse_dict = {
            "id": reimburse_row[0],
            "bill_id": reimburse_row[1],
            "reimbursed_amount": reimburse_row[2],
            "surplus_amount": reimburse_row[3],
            "created_at": reimburse_row[4]
        }
    
    return {"ticket": ticket_dict, "bill": bill_dict, "reimbursement": reimburse_dict}

@app.post("/hr/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: int, hr_decision_amount: float = Form(0.0), hr_comment: str = Form(None)):
    """Approve an HR ticket with optional decision amount"""
    conn = _get_db_conn()
    cur = conn.cursor()
    
    # Find ticket
    cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))
    t = cur.fetchone()
    if not t:
        conn.close()
        raise HTTPException(status_code=404, detail="Ticket not found")
    
    if t[3] == 'approved':
        conn.close()
        return {"status": "already_approved"}
    
    # Update ticket
    now = datetime.utcnow().isoformat()
    cur.execute("""
        UPDATE hr_tickets 
        SET status = ?, hr_decision_amount = ?, hr_comment = ?, created_at = ? 
        WHERE id = ?
    """, ("approved", hr_decision_amount or 0.0, hr_comment, now, ticket_id))
    
    # Optionally update reimbursements: add hr_decision_amount to reimbursed_amount and reduce surplus
    cur.execute("SELECT id, reimbursed_amount, surplus_amount FROM reimbursements WHERE bill_id = ?", (t[1],))
    r = cur.fetchone()
    if r:
        new_reimbursed = (r[1] or 0.0) + (hr_decision_amount or 0.0)
        new_surplus = max(0.0, (r[2] or 0.0) - (hr_decision_amount or 0.0))
        cur.execute("""
            UPDATE reimbursements 
            SET reimbursed_amount = ?, surplus_amount = ? 
            WHERE id = ?
        """, (new_reimbursed, new_surplus, r[0]))
    
    conn.commit()
    conn.close()
    return {"status": "approved", "ticket_id": ticket_id}

@app.post("/hr/tickets/{ticket_id}/reject")
def reject_ticket(ticket_id: int, hr_comment: str = Form(None)):
    """Reject an HR ticket"""
    conn = _get_db_conn()
    cur = conn.cursor()
    
    cur.execute("SELECT * FROM hr_tickets WHERE id = ?", (ticket_id,))
    t = cur.fetchone()
    if not t:
        conn.close()
        raise HTTPException(status_code=404, detail="Ticket not found")
    
    if t[3] == 'rejected':
        conn.close()
        return {"status": "already_rejected"}
    
    now = datetime.utcnow().isoformat()
    cur.execute("""
        UPDATE hr_tickets 
        SET status = ?, hr_comment = ?, created_at = ? 
        WHERE id = ?
    """, ("rejected", hr_comment, now, ticket_id))
    
    conn.commit()
    conn.close()
    return {"status": "rejected", "ticket_id": ticket_id}

# --- Frontend Serving ---

@app.get("/frontend/employee_upload.html", response_class=HTMLResponse)
def serve_employee_upload():
    """Serve the employee upload HTML page"""
    html_path = FRONTEND_DIR / "employee_upload.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    raise HTTPException(status_code=404, detail="Frontend file not found")

@app.get("/frontend/hr_dashboard.html", response_class=HTMLResponse)
def serve_hr_dashboard():
    """Serve the HR dashboard HTML page"""
    html_path = FRONTEND_DIR / "hr_dashboard.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    raise HTTPException(status_code=404, detail="Frontend file not found")
