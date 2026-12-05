"""F4-02b: SIGKILL the API mid-stream; the client must get an error, not hang. Then restart and clean up."""
import json, os, signal, subprocess, sys, time
from pathlib import Path
import httpx

BASE = "http://localhost:8040"
pid, log = int(sys.argv[1]), sys.argv[2]
out = {"events": []}
t0 = time.perf_counter()
c = httpx.Client(base_url=BASE, timeout=httpx.Timeout(120, read=60))
sid = c.post("/api/v1/sessions", json={}).json()["session_id"]
try:
    with c.stream("POST", f"/api/v1/sessions/{sid}/query/stream", json={"question": "How did Tesla's operating income change from 2023 to 2024?"}) as s:
        for line in s.iter_lines():
            if line.startswith("event:"):
                out["events"].append([round(time.perf_counter() - t0, 2), line])
                if line == "event: stage" and len(out["events"]) == 3:
                    os.kill(pid, signal.SIGKILL)
                    out["sigkill_at"] = round(time.perf_counter() - t0, 2)
    out["client"] = {"result": "stream ended without error", "t": round(time.perf_counter() - t0, 2)}
except Exception as e:
    out["client"] = {"result": f"{type(e).__name__}", "t": round(time.perf_counter() - t0, 2)}
env = dict(os.environ, IP_QUESTIONS_PER_MINUTE="1000", WEB_DIST="../frontend/dist")
p = subprocess.Popen(["uv", "run", "uvicorn", "app.api.main:app", "--port", "8040"], env=env,
                     stdout=open(log, "w"), stderr=subprocess.STDOUT, start_new_session=True)
out["restarted_wrapper_pid"] = p.pid
for _ in range(90):
    try:
        if httpx.get(BASE + "/ready", timeout=2).status_code == 200: break
    except Exception: pass
    time.sleep(1)
out["turns_in_killed_thread"] = len(c.get(f"/api/v1/sessions/{sid}/turns").json())
out["cleanup"] = c.delete("/api/v1/me").json()
Path(__file__).resolve().parents[1].joinpath("f4-02b-sigkill.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
