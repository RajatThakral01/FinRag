"""
F4-01: kill the ingestion worker mid-upload, restart it, check recovery and data integrity.
Scratch stack only (API :8041 + my worker, both on finrag_qa_restore); DATABASE_URL in the
environment must point at the scratch database (it is never printed).

    uv run python worker_kill_test.py <my worker python PID> <log dir>

Phases:
  1. upload a ~0.95 MB text file, wait for stage "embed", SIGKILL the worker
  2. start a new worker; the job stays "running" (stale-job rule: 30 min after started_at)
  3. back-date jobs.started_at by 31 min IN THE SCRATCH DB ONLY to simulate the wait
  4. the new worker re-claims it; check job succeeded, attempts=2, document ready,
     chunk rows == chunk_count, no duplicates, stored upload bytes removed
  5. SIGTERM the new worker during a second upload: the current job must finish first
"""

from __future__ import annotations

import json
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

BASE = "http://localhost:8041"
OUT = Path(__file__).resolve().parents[1]
worker_pid, logdir = int(sys.argv[1]), Path(sys.argv[2])
URL = os.environ["DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:")
assert URL.rstrip("/").endswith("/finrag_qa_restore"), "refusing: DATABASE_URL is not the scratch database"
out: dict = {"timeline": []}
t0 = time.perf_counter()


def log(event: str, **kw) -> None:
    rec = {"t": round(time.perf_counter() - t0, 1), "event": event, **kw}
    out["timeline"].append(rec)
    print(json.dumps(rec), flush=True)


def sql(q: str) -> str:
    return subprocess.run(["psql", URL, "-tAc", q], capture_output=True, text=True, check=True).stdout.strip()


class S:
    def __init__(self) -> None:
        self.c, self.cookie = httpx.Client(base_url=BASE, timeout=120), None

    def req(self, m: str, u: str, **kw):
        h = {"Cookie": f"finrag_sid={self.cookie}"} if self.cookie else {}
        r = self.c.request(m, u, headers=h, **kw)
        for sc in r.headers.get_list("set-cookie"):
            if sc.startswith("finrag_sid="):
                self.cookie = sc.split(";", 1)[0].split("=", 1)[1].strip('"') or None
        return r


def document(n_bytes: int, seed: int) -> bytes:
    rnd = random.Random(seed)
    words = ("revenue margin segment customers growth operating cash flow guidance risk supply chain "
             "inventory pricing competition regulation research product services region quarter").split()
    paras, size = [], 0
    while size < n_bytes:
        p = " ".join(rnd.choice(words) for _ in range(rnd.randint(60, 120))).capitalize() + "."
        paras.append(p)
        size += len(p) + 2
    return "\n\n".join(paras).encode()[:n_bytes]


def start_worker(name: str) -> subprocess.Popen:
    p = subprocess.Popen(["uv", "run", "python", "-m", "app.worker"], stdout=open(logdir / f"{name}.log", "w"),
                         stderr=subprocess.STDOUT, start_new_session=True)
    return p


def python_child(wrapper: int) -> int:
    for _ in range(40):
        r = subprocess.run(["pgrep", "-P", str(wrapper)], capture_output=True, text=True).stdout.split()
        if r:
            return int(r[0])
        time.sleep(0.25)
    return wrapper


def wait_job(s: S, job_id: int, cond, timeout: float = 300):
    end = time.time() + timeout
    while time.time() < end:
        j = s.req("GET", f"/api/v1/jobs/{job_id}").json()
        if cond(j):
            return j
        time.sleep(0.5)
    return j


s = S()
s.req("GET", "/api/v1/me")
r = s.req("POST", "/api/v1/documents", files={"file": ("big_report.txt", document(950_000, 1), "text/plain")})
doc_id, job_id = r.json()["id"], r.json()["job_id"]
log("uploaded", status=r.status_code, doc_id=doc_id, job_id=job_id)
j = wait_job(s, job_id, lambda j: j["stage"] == "embed" or j["status"] in ("succeeded", "failed"))
log("job before kill", status=j["status"], stage=j["stage"], attempts=j["attempts"], message=j["message"])
time.sleep(2)
os.kill(worker_pid, signal.SIGKILL)
log("SIGKILL worker", pid=worker_pid)
time.sleep(1)
log("db after kill", chunks=sql(f"select count(*) from chunks where document_id={doc_id}"),
    doc=sql(f"select status from documents where id={doc_id}"), upload_bytes=sql(f"select count(*) from upload_files where document_id={doc_id}"))

w2 = start_worker("worker-scratch-2")
w2_py = python_child(w2.pid)
log("started worker 2", wrapper=w2.pid, python=w2_py)
time.sleep(15)
j = s.req("GET", f"/api/v1/jobs/{job_id}").json()
log("job 15 s after restart (stale rule not yet due)", status=j["status"], stage=j["stage"], attempts=j["attempts"],
    doc_status=s.req("GET", f"/api/v1/documents/{doc_id}").json()["status"])
sql(f"update jobs set started_at = started_at - interval '31 minutes' where id={job_id}")
log("back-dated started_at by 31 min (scratch DB only)")
j = wait_job(s, job_id, lambda j: j["status"] in ("succeeded", "failed"), timeout=300)
log("job after re-claim", status=j["status"], attempts=j["attempts"], result=j["result"], error=(j["error"] or "")[:200])
d = s.req("GET", f"/api/v1/documents/{doc_id}").json()
rows = int(sql(f"select count(*) from chunks where document_id={doc_id}"))
distinct = int(sql(f"select count(distinct id) from chunks where document_id={doc_id}"))
positions = int(sql(f"select count(distinct position) from chunks where document_id={doc_id}"))
null_emb = int(sql(f"select count(*) from chunks where document_id={doc_id} and embedding is null"))
leftover = int(sql(f"select count(*) from upload_files where document_id={doc_id}"))
out["integrity"] = {"doc_status": d["status"], "chunk_count": d["chunks"], "chunk_rows": rows, "distinct_ids": distinct,
                    "distinct_positions": positions, "null_embeddings": null_emb, "upload_bytes_left": leftover}
log("integrity", **out["integrity"])

# phase 5: SIGTERM during a job -> finishes the job, then exits
r = s.req("POST", "/api/v1/documents", files={"file": ("second_report.txt", document(600_000, 2), "text/plain")})
doc2, job2 = r.json()["id"], r.json()["job_id"]
j = wait_job(s, job2, lambda j: j["stage"] == "embed" or j["status"] in ("succeeded", "failed"))
log("second job before SIGTERM", status=j["status"], stage=j["stage"])
os.kill(w2_py, signal.SIGTERM)
log("SIGTERM worker 2", pid=w2_py)
try:
    w2.wait(timeout=240)
    log("worker 2 exited", code=w2.returncode)
except subprocess.TimeoutExpired:
    log("worker 2 still running after 240 s")
j = s.req("GET", f"/api/v1/jobs/{job2}").json()
log("second job after worker exit", status=j["status"], attempts=j["attempts"],
    doc_status=s.req("GET", f"/api/v1/documents/{doc2}").json()["status"])
d = s.req("DELETE", "/api/v1/me")
log("cleanup DELETE /me", status=d.status_code, body=d.json())
log("chunks left for both docs", n=sql(f"select count(*) from chunks where document_id in ({doc_id},{doc2})"))
(OUT / "f4-01-worker-kill.json").write_text(json.dumps(out, indent=2))
