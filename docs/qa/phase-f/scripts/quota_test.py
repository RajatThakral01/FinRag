"""F3-08 quota. Server: QUOTA_ANONYMOUS=1."""
import json, sys
from pathlib import Path
import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8040"
out = []
with httpx.Client(base_url=base, timeout=180) as c:
    sid = c.post("/api/v1/sessions", json={}).json()["session_id"]
    out.append({"usage_before": c.get("/api/v1/usage").json()})
    r = c.post(f"/api/v1/sessions/{sid}/query", json={"question": "What was Microsoft's research and development expense in fiscal 2024?"})
    out.append({"q1": r.status_code, "cost": (r.json().get("usage") or {}).get("cost_usd")})
    r = c.post(f"/api/v1/sessions/{sid}/query", json={"question": "What was Microsoft's net income in fiscal 2023?"})
    out.append({"q2": r.status_code, "body": r.json(), "retry_after": r.headers.get("retry-after")})
    with c.stream("POST", f"/api/v1/sessions/{sid}/query/stream", json={"question": "and in fiscal 2022?"}) as s:
        out.append({"q3_stream_status": s.status_code, "body": s.read().decode()[:300]})
    out.append({"usage_after": c.get("/api/v1/usage").json()})
    out.append({"cleanup": c.delete("/api/v1/me").json()})
Path(__file__).resolve().parents[1].joinpath("f3-08-quota.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
