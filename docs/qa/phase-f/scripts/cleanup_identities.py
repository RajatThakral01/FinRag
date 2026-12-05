"""
Delete leftover QA visitor identities through the API (DELETE /api/v1/me).

    uv run python ../docs/qa/phase-f/scripts/cleanup_identities.py --base http://localhost:8040 <user_id>...

Used only for identities this QA run created and whose cookie was lost. The cookie is signed
in memory with the server's own signing key (app.auth.sign; dev key file) and never printed.
"""

import argparse

import httpx

from app.auth import COOKIE, sign

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:8040")
ap.add_argument("ids", nargs="+")
a = ap.parse_args()
for uid in a.ids:
    with httpx.Client(base_url=a.base, cookies={COOKIE: sign(uid)}) as c:
        me = c.get("/api/v1/me").json().get("id")
        if me != uid:
            print(uid, "cookie not accepted; skipped")
            continue
        r = c.delete("/api/v1/me")
        print(uid, r.status_code, r.json())
