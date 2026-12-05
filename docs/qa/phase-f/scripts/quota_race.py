"""F3-08b: is the daily quota enforced for concurrent questions from one identity? Server: QUOTA_ANONYMOUS=1."""
import asyncio, json, sys
from pathlib import Path
import httpx

QS = ["What was Alphabet's research and development expense in 2023?",
      "What was Amazon's total net sales in 2023?",
      "What was Netflix's operating income in 2024?"]

async def main(base):
    async with httpx.AsyncClient(base_url=base, timeout=180) as c:
        sid = (await c.post("/api/v1/sessions", json={})).json()["session_id"]
        rs = await asyncio.gather(*(c.post(f"/api/v1/sessions/{sid}/query", json={"question": q}) for q in QS))
        out = {"statuses": [r.status_code for r in rs],
               "codes": [(r.json().get("error") or {}).get("code") for r in rs],
               "usage": (await c.get("/api/v1/usage")).json()}
        out["cleanup"] = (await c.delete("/api/v1/me")).json()
    Path(__file__).resolve().parents[1].joinpath("f3-08b-quota-race.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))

asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8040"))
