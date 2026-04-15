
from backend.app.langgraph.handlers import vision_ocr_handler, llm_extractor_handler, normalize_handler, policy_retriever_handler, compute_handler, persist_handler, hr_notify_handler, http_response_handler
import json

def run_flow(payload):
    # payload: {'employee_id','employee_level','files':[...]}
    v = vision_ocr_handler({"files": payload.get("files", [])})
    extracted = llm_extractor_handler({
        "ocr_texts": v["ocr_texts"], 
        "files": payload.get("files", []),  # Pass files so extractor can use Vision directly on images
        "employee_level": payload.get("employee_level"), 
        "employee_id": payload.get("employee_id")
    })
    norm = normalize_handler({"extracted": extracted["extracted"], "employee_level": payload.get("employee_level"), "employee_id": payload.get("employee_id")})
    policy = policy_retriever_handler({"employee_level": norm["employee_level"]})
    compute = compute_handler({**norm, "policy_meta": policy["policy_meta"], "submission_total": norm["submission_total"]})
    persist = persist_handler({**norm, "reimbursed": compute["reimbursed"], "surplus": compute["surplus"]})
    if compute["surplus"] > 0:
        hr = hr_notify_handler({"employee_id": payload.get("employee_id"), "surplus": compute["surplus"]})
    else:
        hr = {}
    resp = http_response_handler({**persist, **compute, "policy_meta": policy["policy_meta"]})
    return resp

if __name__ == "__main__":
    # sample test: use the Ravi example and three sample files (you can reuse same path)
    payload = {
        "employee_id": "ravi_001",
        "employee_level": "SDE-1",
        "files": [
            "backend/app/test_bills/hotel_bill.txt",  # for quick test, use .txt files with bill text
            "backend/app/test_bills/food_bill.txt",
            "backend/app/test_bills/travel_bill.txt"
        ]
    }
    out = run_flow(payload)
    print(json.dumps(out, indent=2))
