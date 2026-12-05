"""F3-07b: with the image's defaults (--proxy-headers --forwarded-allow-ips '*') and the port exposed
directly, can a client dodge the per-IP limit by sending its own X-Forwarded-For?
Server: ANTHROPIC_API_KEY=invalid (no cost), IP_QUESTIONS_PER_MINUTE=3."""
import json
from pathlib import Path
import httpx

out = {}
with httpx.Client(base_url="http://localhost:8040", timeout=60) as c:
    sid = c.post("/api/v1/sessions", json={}).json()["session_id"]
    same = [c.post(f"/api/v1/sessions/{sid}/query", json={"question": f"What was Apple's revenue in {2020+i}?"}).json()["error"]["code"] for i in range(5)]
    out["no_header_5_questions"] = same
    spoof = [c.post(f"/api/v1/sessions/{sid}/query", json={"question": f"What was Tesla's revenue in {2019+i}?"},
                    headers={"X-Forwarded-For": f"203.0.113.{i+1}"}).json()["error"]["code"] for i in range(6)]
    out["spoofed_xff_6_questions"] = spoof
    out["cleanup"] = c.delete("/api/v1/me").json()
Path(__file__).resolve().parents[1].joinpath("f3-07b-xff-spoof.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
