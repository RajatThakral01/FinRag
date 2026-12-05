"""F4-03 model outage (invalid key) and F3-07 per-IP limit. Server: ANTHROPIC_API_KEY=invalid IP_QUESTIONS_PER_MINUTE=3."""
import json, sys, time
from pathlib import Path
import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8040"
out = []
with httpx.Client(base_url=base, timeout=120) as c:
    sid = c.post("/api/v1/sessions", json={}).json()["session_id"]
    t = time.perf_counter()
    r = c.post(f"/api/v1/sessions/{sid}/query", json={"question": "What was Apple's net income in fiscal 2024?"})
    out.append({"test": "F4-03 blocking", "status": r.status_code, "body": r.json(), "wall_s": round(time.perf_counter() - t, 2)})
    t = time.perf_counter()
    with c.stream("POST", f"/api/v1/sessions/{sid}/query/stream", json={"question": "What was Tesla's revenue in 2024?"}) as s:
        events = [l for l in s.iter_lines() if l.startswith("event:") or l.startswith("data:")]
    out.append({"test": "F4-03 stream", "status": s.status_code, "events": events, "wall_s": round(time.perf_counter() - t, 2)})
    r = c.post(f"/api/v1/sessions/{sid}/query", json={"question": "What was Meta's revenue in 2024?"})
    out.append({"test": "F3-07 third question (limit 3)", "status": r.status_code, "code": r.json().get("error", {}).get("code")})
    r = c.post(f"/api/v1/sessions/{sid}/query", json={"question": "What was Netflix's revenue in 2024?"})
    out.append({"test": "F3-07 fourth question", "status": r.status_code, "body": r.json(), "retry_after": r.headers.get("retry-after")})
    with httpx.Client(base_url=base, timeout=60) as c2:  # another identity, same IP: limit is per IP
        sid2 = c2.post("/api/v1/sessions", json={}).json()["session_id"]
        r = c2.post(f"/api/v1/sessions/{sid2}/query", json={"question": "What was Adobe's revenue?"})
        out.append({"test": "F3-07 new identity same IP", "status": r.status_code, "code": r.json().get("error", {}).get("code")})
        out.append({"cleanup": c2.delete("/api/v1/me").json()})
    out.append({"turns_stored_for_failed_questions": len(c.get(f"/api/v1/sessions/{sid}/turns").json())})
    out.append({"usage": c.get("/api/v1/usage").json()})
    out.append({"cleanup": c.delete("/api/v1/me").json()})
Path(__file__).resolve().parents[1].joinpath("f4-03-f3-07-outage-ratelimit.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
