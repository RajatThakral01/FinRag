"""
F4-02: SIGTERM the API mid-answer (one streamed + one blocking question in flight), observe the
clients, restart the API, ask again, clean up.

    uv run python sigterm_test.py <uvicorn python PID> <log path for the restarted server>
"""
import json, os, signal, subprocess, sys, threading, time
from pathlib import Path
import httpx

BASE = "http://localhost:8040"
pid, log = int(sys.argv[1]), sys.argv[2]
out: dict = {"events": []}
t0 = time.perf_counter()
def now(): return round(time.perf_counter() - t0, 2)
answering = threading.Event()

cs, cb = httpx.Client(base_url=BASE, timeout=300), httpx.Client(base_url=BASE, timeout=300)
sid_s = cs.post("/api/v1/sessions", json={}).json()["session_id"]
sid_b = cb.post("/api/v1/sessions", json={}).json()["session_id"]

def stream():
    try:
        with cs.stream("POST", f"/api/v1/sessions/{sid_s}/query/stream", json={"question": "Compare Apple and Microsoft research and development expense in their latest fiscal year."}) as s:
            for line in s.iter_lines():
                if line.startswith("event:"):
                    out["events"].append((now(), line))
                    if "stage" in line and len(out["events"]) >= 2:
                        answering.set()
        out["stream_result"] = {"t": now(), "status": s.status_code, "last_event": out["events"][-1] if out["events"] else None}
    except Exception as e:
        out["stream_result"] = {"t": now(), "error": f"{type(e).__name__}: {e}"}
    answering.set()

def blocking():
    try:
        r = cb.post(f"/api/v1/sessions/{sid_b}/query", json={"question": "What was Amazon's operating income in 2024?"})
        out["blocking_result"] = {"t": now(), "status": r.status_code, "code": (r.json().get("error") or {}).get("code") if r.status_code != 200 else None}
    except Exception as e:
        out["blocking_result"] = {"t": now(), "error": f"{type(e).__name__}: {e}"}

ts, tb = threading.Thread(target=stream), threading.Thread(target=blocking)
ts.start(); tb.start()
answering.wait(60)
time.sleep(1.0)
os.kill(pid, signal.SIGTERM)
out["sigterm_at"] = now()
time.sleep(0.5)
try:
    r = httpx.get(BASE + "/health", timeout=5)
    out["new_request_during_shutdown"] = {"t": now(), "status": r.status_code}
except Exception as e:
    out["new_request_during_shutdown"] = {"t": now(), "error": type(e).__name__}
ts.join(300); tb.join(300)
# wait for the old process to exit
for _ in range(120):
    try:
        os.kill(pid, 0); time.sleep(0.5)
    except ProcessLookupError:
        break
out["old_process_exited_at"] = now()

env = dict(os.environ, QUOTA_ANONYMOUS="5", IP_QUESTIONS_PER_MINUTE="1000", WEB_DIST="../frontend/dist")
p = subprocess.Popen(["uv", "run", "uvicorn", "app.api.main:app", "--port", "8040"], env=env,
                     stdout=open(log, "w"), stderr=subprocess.STDOUT, start_new_session=True)
out["restarted_wrapper_pid"] = p.pid
for _ in range(90):
    try:
        if httpx.get(BASE + "/ready", timeout=2).status_code == 200: break
    except Exception: pass
    time.sleep(1)
out["ready_again_at"] = now()
r = cs.post(f"/api/v1/sessions/{sid_s}/query", json={"question": "What was Apple's research and development expense in fiscal 2024?"})
out["next_request"] = {"status": r.status_code, "verification": (r.json().get("verification") or {}).get("status") if r.status_code == 200 else r.json()}
out["turns_after"] = {"stream_thread": len(cs.get(f"/api/v1/sessions/{sid_s}/turns").json()),
                      "blocking_thread": len(cb.get(f"/api/v1/sessions/{sid_b}/turns").json())}
out["cleanup"] = [cs.delete("/api/v1/me").json(), cb.delete("/api/v1/me").json()]
Path(__file__).resolve().parents[1].joinpath("f4-02-sigterm.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
