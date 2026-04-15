# frontend/streamlit_app.py
import streamlit as st
import requests
import io
import json
import os
from PIL import Image
from pathlib import Path

# ---------------------------
# Configuration
# ---------------------------
# Get configuration from environment variables or use defaults
# You can override these by setting environment variables:
#   export API_URL="http://your-api-url/ingest"
#   export HR_URL="http://your-api-url/frontend/hr_dashboard.html"
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000/ingest")
HR_DASHBOARD_URL = os.getenv("HR_URL", "http://127.0.0.1:8000/frontend/hr_dashboard.html")

# Optional: To use Streamlit secrets instead, create .streamlit/secrets.toml:
# [default]
# API_URL = "http://127.0.0.1:8000/ingest"
# HR_URL = "http://127.0.0.1:8000/frontend/hr_dashboard.html"
# Then uncomment the code below:
# try:
#     import streamlit.runtime.scriptrunner as scriptrunner
#     if scriptrunner.get_script_run_ctx() is not None:
#         API_URL = st.secrets.get("API_URL", API_URL)
#         HR_DASHBOARD_URL = st.secrets.get("HR_URL", HR_DASHBOARD_URL)
# except Exception:
#     pass  # Secrets not available, use defaults above

# Try multiple possible paths for mockup image (handles different environments)
MOCKUP_IMAGE_PATHS = [
    "/mnt/data/A_user_interface_design_mockup_showcases_a_bill_up.png",  # Unix/cloud path
    "A_user_interface_design_mockup_showcases_a_bill_up.png",  # Relative path
    str(Path(__file__).parent / "A_user_interface_design_mockup_showcases_a_bill_up.png"),  # Next to this file
]
MOCKUP_IMAGE_PATH = None
for path in MOCKUP_IMAGE_PATHS:
    if Path(path).exists():
        MOCKUP_IMAGE_PATH = path
        break

st.set_page_config(page_title="Expense Reimbursement", layout="wide")

# ---------------------------
# Top header with mockup image
# ---------------------------
col_logo, col_title = st.columns([1, 5])
with col_logo:
    # small logo placeholder
    st.image("https://upload.wikimedia.org/wikipedia/commons/8/87/Flat_tick_icon.svg", width=64)
with col_title:
    st.markdown("<h1 style='margin:0;'>Expense Reimbursement</h1>", unsafe_allow_html=True)
    st.markdown("<div style='color: #6b7280;'>Upload bills (images/PDF). System will extract totals, check policy, and create HR ticket if needed.</div>", unsafe_allow_html=True)

st.write("---")

# show the design mockup on top (visual reference)
if MOCKUP_IMAGE_PATH:
    try:
        st.image(MOCKUP_IMAGE_PATH, caption="Design mockup (what we're building)", use_column_width=True)
    except Exception as e:
        st.info(f"Design mockup not available: {e}")
else:
    st.info("Design mockup not available in this environment. Image file not found.")

# ---------------------------
# Two column layout: Form (left) | Preview & Results (right)
# ---------------------------
left_col, right_col = st.columns([1, 1.2])

with left_col:
    st.subheader("Upload")
    employee_id = st.text_input("Employee ID", value="ravi_001")
    employee_level = st.selectbox("Employee Level", options=["SDE-1", "SDE-2", "SDE-3", "Manager", "Director"], index=0)

    st.markdown("**Files**")
    uploaded_files = st.file_uploader("Drag & drop or browse (images, pdf, txt)", accept_multiple_files=True, type=['png','jpg','jpeg','pdf','txt'])

    st.caption("Helpful tip: Use clear photos, one bill per file. Keep files under ~5MB for quick processing.")

    col_a, col_b = st.columns([1, 1])
    with col_a:
        submit = st.button("Upload and Run", key="submit_button")
    with col_b:
        st.markdown(f"[Open HR Dashboard]({HR_DASHBOARD_URL})")

with right_col:
    st.subheader("Preview & Results")
    thumbs_container = st.container()
    preview_container = st.empty()
    result_container = st.empty()
    json_container = st.expander("Raw JSON response", expanded=False)

# ---------------------------
# Helper: render thumbnails
# ---------------------------
def render_thumbnails(files):
    if not files:
        return
    cols = st.columns(min(4, len(files)))
    for i, f in enumerate(files):
        with cols[i % len(cols)]:
            try:
                if f.type and f.type.startswith("image"):
                    img = Image.open(f)
                    st.image(img, caption=f.name, use_column_width=True)
                else:
                    st.info(f.name)
            except Exception:
                st.info(f.name)

# ---------------------------
# Handle submit
# ---------------------------
if submit:
    if not uploaded_files:
        st.warning("Please select at least one file before submitting.")
    else:
        # Show thumbnails immediately
        thumbs_container.subheader("Uploaded files")
        render_thumbnails(uploaded_files)

        # Build multipart payload for requests
        files_payload = []
        for f in uploaded_files:
            # restore file pointer
            f.seek(0)
            file_bytes = f.read()
            files_payload.append(('files', (f.name, io.BytesIO(file_bytes), f.type or 'application/octet-stream')))

        data = {
            "employee_id": employee_id,
            "employee_level": employee_level
        }

        with st.spinner("Uploading files and running pipeline..."):
            try:
                resp = requests.post(API_URL, files=files_payload, data=data, timeout=120)
                resp.raise_for_status()
                result = resp.json()
            except requests.exceptions.RequestException as e:
                st.error(f"Upload or server error: {e}")
                result = None
            except Exception as e:
                st.error(f"Unexpected error: {e}")
                result = None

        # show a human friendly result card
        if result:
            reimbursed = result.get("reimbursed", 0)
            surplus = result.get("surplus", 0)
            hr_ticket = result.get("hr_ticket_id")
            policy = result.get("policy_meta", {})

            html = f"""
            <div style="background:#ffffff;padding:12px;border-radius:10px;border:1px solid #e6e9ef;">
              <h3 style="margin:0 0 8px 0">Result</h3>
              <div style="font-size:22px;font-weight:700;margin-bottom:6px;">₹{reimbursed:,}</div>
              <div style="color:#6b7280;margin-bottom:8px;">Surplus: ₹{surplus:,}</div>
              <div style="font-size:13px;color:#111827;">Policy: <strong>{policy.get('level','-')}</strong> (max ₹{policy.get('max_reimbursement','-')})</div>
              <div style="margin-top:8px;"><strong>HR Ticket:</strong> {hr_ticket or '—'}</div>
            </div>
            """
            result_container.markdown(html, unsafe_allow_html=True)
            json_container.code(json.dumps(result, indent=2, ensure_ascii=False))
            st.success("Processing complete.")
        else:
            st.error("Processing failed. Check server logs.")

# ---------------------------
# Optional: quick actions & history
# ---------------------------
st.write("---")
st.markdown("### Quick actions")
st.markdown(f"- Open HR dashboard: [HR Dashboard]({HR_DASHBOARD_URL})")
st.markdown("- To test with a runtime file provided by the environment, run the pipeline directly on the server or copy that file into the uploader.")

st.write("")
st.caption("Prototype — not for production. Add auth, size limits and rate limiting for production use.")

