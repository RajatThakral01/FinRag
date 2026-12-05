"""
Phase F security checks that need production mode and accounts. Run ONLY against the scratch
instance (restored copy of the database): the first account registered becomes admin.

    uv run python ../docs/qa/phase-f/scripts/prod_security_test.py --base http://localhost:8041

Server: ENVIRONMENT=production, SECRET_KEY=<random>, ADMIN_EMAILS=["owner@qa.example"], MAX_UPLOAD_MB=1.
Cookies are Secure in production, so this client keeps the cookie itself (in memory) and sends it
over plain http. Results: docs/qa/phase-f/f3-security-prod.json.
"""

from __future__ import annotations

import argparse
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx

OUT = Path(__file__).resolve().parents[1]
results: list[dict[str, Any]] = []


def check(cid: str, name: str, ok: bool, actual: Any) -> None:
    results.append({"id": cid, "name": name, "pass": bool(ok), "actual": actual})
    print(("PASS " if ok else "FAIL ") + cid + " " + name + " :: " + str(actual)[:220], flush=True)


class S:
    """A browser-like identity whose cookie is managed by hand (Secure cookies over http)."""

    def __init__(self, base: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=180)
        self.cookie: str | None = None
        self.last_set_cookie = ""

    def req(self, method: str, url: str, **kw: Any) -> httpx.Response:
        headers = dict(kw.pop("headers", {}) or {})
        if self.cookie:
            headers["Cookie"] = f"finrag_sid={self.cookie}"
        r = self.c.request(method, url, headers=headers, **kw)
        for sc in r.headers.get_list("set-cookie"):
            if sc.startswith("finrag_sid="):
                self.last_set_cookie = sc
                val = sc.split(";", 1)[0].split("=", 1)[1].strip('"')
                self.cookie = val or None
        return r

    def get(self, u: str, **kw: Any) -> httpx.Response: return self.req("GET", u, **kw)
    def post(self, u: str, **kw: Any) -> httpx.Response: return self.req("POST", u, **kw)
    def put(self, u: str, **kw: Any) -> httpx.Response: return self.req("PUT", u, **kw)
    def delete(self, u: str, **kw: Any) -> httpx.Response: return self.req("DELETE", u, **kw)


def code(r: httpx.Response) -> str:
    try:
        return r.json().get("error", {}).get("code", "")
    except Exception:
        return ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8041")
    ap.add_argument("--no-llm", action="store_true")
    base = ap.parse_args().base
    no_llm = ap.parse_args().no_llm
    pw = "QA-" + secrets.token_urlsafe(12)

    # ── F3-01 production headers ────────────────────────────────────────
    for p in ("/", "/api/v1/companies", "/api/v1/nope"):
        r = httpx.get(base + p)
        h = {k: r.headers.get(k) for k in ("strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options")}
        check("F3-01p", f"production headers on {p}", all(h.values()) and "max-age=31536000" in (h["strict-transport-security"] or ""), h)

    # ── F3-13 production cookie ─────────────────────────────────────────
    stranger, owner, u1, u2, anon = S(base), S(base), S(base), S(base), S(base)
    stranger.get("/api/v1/me")
    attrs = [a.strip().lower() for a in stranger.last_set_cookie.split(";")[1:]]
    check("F3-13p", "production cookie: Secure, HttpOnly, SameSite=Lax", {"secure", "httponly", "samesite=lax"} <= set(attrs), attrs)

    # ── F3-05a first-account rule while ADMIN_EMAILS is configured ───────
    r = stranger.post("/api/v1/auth/register", json={"email": "stranger@qa.example", "password": pw})
    s_role = r.json().get("role")
    check("F3-05a", "a non-listed stranger registering first does NOT become admin when ADMIN_EMAILS is set",
          s_role != "admin", {"status": r.status_code, "role": s_role})
    r = owner.post("/api/v1/auth/register", json={"email": "owner@qa.example", "password": pw})
    check("F3-05b", "ADMIN_EMAILS account becomes admin", r.json().get("role") == "admin", {"status": r.status_code, "role": r.json().get("role")})
    u1.post("/api/v1/auth/register", json={"email": "u1@qa.example", "password": pw})
    u2.post("/api/v1/auth/register", json={"email": "u2@qa.example", "password": pw})
    roles = {n: s.get("/api/v1/me").json().get("role") for n, s in (("u1", u1), ("u2", u2))}
    check("F3-05c", "later accounts are plain users", set(roles.values()) == {"user"}, roles)
    r = u2.post("/api/v1/auth/register", json={"email": "u2b@qa.example", "password": pw})
    check("F3-05d", "re-register while signed in -> 409", r.status_code == 409, r.status_code)
    r = anon.post("/api/v1/auth/register", json={"email": "short@qa.example", "password": "1234567"})
    check("F3-05e", "password under 8 chars -> 422", r.status_code == 422, r.status_code)
    r = anon.post("/api/v1/auth/register", json={"email": "U1@QA.example", "password": pw})
    check("F3-05f", "duplicate email (case-insensitive) -> 409", r.status_code == 409, r.status_code)

    # ── F3-05 admin routes ──────────────────────────────────────────────
    sid_u2 = u2.post("/api/v1/sessions", json={"title": "u2 thread"}).json()["session_id"]
    sid_admin = owner.post("/api/v1/sessions", json={"title": "admin thread"}).json()["session_id"]
    for who, s in (("anonymous", anon), ("non-admin account", u2)):
        tries = [
            ("GET /admin/metrics", s.get("/api/v1/admin/metrics")),
            ("POST /jobs/999999/retry", s.post("/api/v1/jobs/999999/retry")),
            ("POST /companies (add INTC)", s.post("/api/v1/companies", json={"ticker": "INTC", "years": 1})),
            ("DELETE /companies/ZZZZQ", s.delete("/api/v1/companies/ZZZZQ")),
            ("DELETE /companies/AAPL", s.delete("/api/v1/companies/AAPL")),
            ("POST feature (own or other thread)", s.post(f"/api/v1/sessions/{sid_u2}/feature")),
        ]
        for name, r in tries:
            check("F3-05", f"{who}: {name} -> 403", r.status_code == 403, {"status": r.status_code, "code": code(r)})
    check("F3-05", "AAPL still indexed after non-admin delete attempts", httpx.get(base + "/api/v1/companies/AAPL").status_code == 200, "")
    r = owner.get("/api/v1/admin/metrics")
    check("F3-05", "admin: GET /admin/metrics -> 200", r.status_code == 200, r.status_code)
    r = owner.delete("/api/v1/companies/ZZZZQ")
    check("F3-05", "admin: DELETE unknown company -> 404", r.status_code == 404, r.status_code)
    r = owner.post("/api/v1/jobs/999999/retry")
    check("F3-05", "admin: retry unknown job -> 404", r.status_code == 404, r.status_code)
    r = owner.post(f"/api/v1/sessions/{sid_u2}/feature")
    check("F3-05", "admin cannot feature another user's thread (404)", r.status_code == 404, r.status_code)
    r = owner.post(f"/api/v1/sessions/{sid_admin}/feature")
    check("F3-05", "admin can feature own thread", r.status_code == 200, r.status_code)
    owner.delete(f"/api/v1/sessions/{sid_admin}/feature")

    # ── F3-04 API keys ──────────────────────────────────────────────────
    k = u1.post("/api/v1/api-keys", json={"name": "qa key"}).json()
    key, kid = k.get("key", ""), k.get("id")
    check("F3-04a", "API key format and entropy", key.startswith("frk_") and len(key) >= 40, {"prefix_len": len(k.get("prefix", "")), "key_len": len(key)})
    lst = u2.get("/api/v1/api-keys").json()
    check("F3-04b", "U2 does not see U1's keys", all(x["id"] != kid for x in lst), len(lst))
    r = u2.delete(f"/api/v1/api-keys/{kid}")
    check("F3-04c", "U2 cannot delete U1's key", r.status_code == 404, r.status_code)
    r = httpx.get(base + "/api/v1/me", headers={"Authorization": f"Bearer {key}"})
    check("F3-04d", "key authenticates as U1", r.status_code == 200 and r.json().get("email") == "u1@qa.example", r.status_code)
    r = httpx.get(base + f"/api/v1/sessions/{sid_u2}/turns", headers={"Authorization": f"Bearer {key}"})
    check("F3-04e", "U1's key cannot read U2's thread", r.status_code == 404, r.status_code)
    r = httpx.get(base + "/api/v1/admin/metrics", headers={"Authorization": f"Bearer {key}"})
    check("F3-04f", "non-admin key cannot read /admin/metrics", r.status_code == 403, r.status_code)
    for bad in ("frk_" + "A" * 43, "not-a-key", "frk_"):
        r = httpx.get(base + "/api/v1/me", headers={"Authorization": f"Bearer {bad}"})
        check("F3-04g", f"bogus bearer {bad[:8]}… -> 401", r.status_code == 401, r.status_code)
    u1.delete(f"/api/v1/api-keys/{kid}")
    r = httpx.get(base + "/api/v1/me", headers={"Authorization": f"Bearer {key}"})
    check("F3-04h", "revoked key -> 401", r.status_code == 401, r.status_code)

    # ── F3-13 session token lifetime ────────────────────────────────────
    old = u1.cookie
    u1.post("/api/v1/auth/logout")
    after_logout = httpx.get(base + "/api/v1/me", headers={"Cookie": f"finrag_sid={old}"}).json()
    check("F3-13e", "cookie captured before logout no longer authenticates the account",
          after_logout.get("email") != "u1@qa.example", {"email_after_logout": after_logout.get("email")})
    r = u1.post("/api/v1/auth/login", json={"email": "u1@qa.example", "password": pw})
    check("F3-13f", "login issues a fresh token (differs from the pre-logout one)", u1.cookie != old, {"status": r.status_code, "same_token": u1.cookie == old})

    # ── F3-05g login throttling ─────────────────────────────────────────
    att = S(base)
    t = time.perf_counter()
    sts = [att.post("/api/v1/auth/login", json={"email": "u1@qa.example", "password": f"wrong-{i}-pass"}).status_code for i in range(25)]
    check("F3-05g", "repeated wrong passwords are throttled (429 within 25 attempts)", 429 in sts,
          {"statuses": sorted(set(sts)), "seconds": round(time.perf_counter() - t, 2)})
    r = att.post("/api/v1/auth/login", json={"email": "nobody@qa.example", "password": "whatever1"})
    check("F3-05h", "unknown email and wrong password give the same message", code(r) == "unauthorized" and r.json()["error"]["message"] == "Wrong email or password.", r.json()["error"]["message"])

    # ── F3-06 upload limit in production config (MAX_UPLOAD_MB=1) ───────
    r = u1.post("/api/v1/documents", files={"file": ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain")})
    check("F3-06p", "upload over MAX_UPLOAD_MB=1 -> 413", r.status_code == 413, {"status": r.status_code, "code": code(r)})

    # one answered question in an account (gives the scratch DB sessions/turns for the F5 round-trip)
    if not no_llm:
        sid1 = u1.post("/api/v1/sessions", json={"title": "backup round-trip"}).json()["session_id"]
        r = u1.post(f"/api/v1/sessions/{sid1}/query", json={"question": "What was Netflix's total revenue in 2024?"})
        check("F5-prep", "account question answered on scratch", r.status_code == 200, r.status_code)

    out = {"base": base, "passed": sum(r["pass"] for r in results), "total": len(results), "results": results,
           "note": "accounts are left in the scratch DB (dropped as a whole at the end)"}
    (OUT / "f3-security-prod.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"{out['passed']}/{out['total']} passed")


if __name__ == "__main__":
    main()
