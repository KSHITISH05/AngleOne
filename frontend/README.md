# Frontend UIs for Expense Reimbursement System

This directory contains three frontend interfaces for the expense reimbursement system:

## 1. Streamlit App (Recommended for Demo)

**File:** `streamlit_app.py`

A modern, interactive UI built with Streamlit that provides a polished experience for uploading bills and viewing results.

### Setup & Run

1. **Install dependencies** (with venv active):
   ```bash
   pip install streamlit requests pillow
   ```

2. **Ensure FastAPI server is running**:
   ```bash
   uvicorn backend.app.api.app:app --reload --port 8000
   ```

3. **Run Streamlit app** (from project root):
   ```bash
   streamlit run frontend/streamlit_app.py
   ```

4. **Access the UI**: Streamlit will open at `http://localhost:8501`

### Features

- 📸 Image/PDF upload with drag & drop
- 👀 Thumbnail preview of uploaded files
- 📊 Visual result card showing reimbursement amount
- 🔗 Quick link to HR dashboard
- 📋 Raw JSON response viewer

---

## 2. Employee Upload HTML

**File:** `employee_upload.html`

A simple HTML form for uploading bills via FastAPI endpoint.

### Access

- Direct URL: `http://127.0.0.1:8000/frontend/employee_upload.html`
- Or serve via FastAPI: The app automatically serves this file at the endpoint above

### Features

- Simple form interface
- Multiple file upload support
- JSON response display

---

## 3. HR Dashboard HTML

**File:** `hr_dashboard.html`

A dashboard for HR to view and manage reimbursement tickets.

### Access

- Direct URL: `http://127.0.0.1:8000/frontend/hr_dashboard.html`
- Or serve via FastAPI: The app automatically serves this file at the endpoint above

### Features

- Filter tickets by status (open/approved/rejected)
- Approve/reject tickets with comments
- View submission totals and surplus amounts
- Employee information display

---

## Configuration

### Streamlit Secrets (Optional)

Create `.streamlit/secrets.toml` to override default URLs:

```toml
API_URL = "http://127.0.0.1:8000/ingest"
HR_URL = "http://127.0.0.1:8000/frontend/hr_dashboard.html"
```

### Mockup Image

If you have a design mockup image, place it at:
- `/mnt/data/A_user_interface_design_mockup_showcases_a_bill_up.png` (Unix/cloud)
- Or next to `streamlit_app.py` in the `frontend/` directory

The app will automatically detect and display it if found.

---

## Development Notes

- **Streamlit app** is recommended for demos and testing
- **HTML files** are lightweight alternatives that work without additional dependencies
- All UIs communicate with the same FastAPI backend at `/ingest`
- HR endpoints are available at `/hr/tickets/*`

---

## Troubleshooting

### Streamlit won't start
- Ensure `streamlit` is installed: `pip install streamlit`
- Check that port 8501 is available

### FastAPI connection errors
- Verify the FastAPI server is running on port 8000
- Check `API_URL` in Streamlit secrets or code

### File upload fails
- Ensure files are under 5MB for best performance
- Check server logs for detailed error messages
- Verify file formats are supported (png, jpg, pdf, txt)


