"""
AgroResilience - combined end-to-end test for ALL endpoints.

1. Keep uvicorn running:                 uvicorn app.main:app --reload --port 8000
2. In a SECOND terminal (venv active):   pip install requests
3. Run:                                  python test_all.py

It creates three users (farmer, agronomist, stranger) and one farm, runs every
endpoint, then revokes the share and deletes the farm at the end.
If a request fails with 422, the script prints the fields the server expects.
"""
import sys
import time

import requests

# ----------------------------------------------------------------------------
# CONFIG - edit payloads here if your models use different field names
# ----------------------------------------------------------------------------
BASE = "http://127.0.0.1:8000"
TIMEOUT = 60
STAMP = int(time.time())
PASSWORD = "TestPass123"


def user_payload(tag, role, idx):
    return {
        "full_name": f"Test {tag}",
        "phone": f"08{STAMP % 10**8:08d}{idx}",  # 11 digits, unique per user per run
        "email": f"{tag}{STAMP}@example.com",
        "password": PASSWORD,
        "role": role,
        "farm_state": "Kaduna",
        "agreed_terms": True,
    }


# ~1.4 ha square in Kaduna State, Nigeria (closed ring, [lon, lat])
FEATURE = {
    "type": "Feature",
    "properties": {},
    "geometry": {
        "type": "Polygon",
        "coordinates": [[
            [7.4400, 10.5100], [7.4412, 10.5100], [7.4412, 10.5110],
            [7.4400, 10.5110], [7.4400, 10.5100],
        ]],
    },
}
# slightly different shape for the PUT /boundary test
FEATURE_EDITED = {
    "type": "Feature",
    "properties": {},
    "geometry": {
        "type": "Polygon",
        "coordinates": [[
            [7.4400, 10.5100], [7.4415, 10.5100], [7.4415, 10.5112],
            [7.4400, 10.5112], [7.4400, 10.5100],
        ]],
    },
}
FARM = {
    "name": "Test Farm",
    "state": "Kaduna",
    "boundary": FEATURE,
    "current_rotation": ["Maize", "Cowpea", "Maize"],
}
PRIORITIES = {"water_saving": 30, "soil_health": 30, "income": 25, "erosion_control": 15}
CONSTRAINTS = {
    "water_source": "RAIN ONLY",
    "equipment": ["Hand tools"],
    "market_access": "Local market",
}
SENSOR = {
    "moisture_pct": 42.5,
    "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "device_name": "Test probe",
}
CHAT_MESSAGES = [{"role": "user", "content": "How is rainfall on my farm?"}]
FAKE_OBJECT_ID = "64b7f3c2a1b2c3d4e5f60718"  # valid format, does not exist
# ----------------------------------------------------------------------------

results = []  # (label, "PASS" | "FAIL" | "SKIP", detail)
tokens = {"farmer": None, "agro": None, "stranger": None}
emails = {}
_openapi = None


# ---------------------------------------------------------------- helpers ---
def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def json_or_none(r):
    try:
        return r.json() if r is not None else None
    except Exception:
        return None


def record(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}" + ("" if ok else f"\n      {detail}"))
    results.append((label, "PASS" if ok else "FAIL", detail))


def skip(label, why):
    print(f"[SKIP] {label}: {why}")
    results.append((label, "SKIP", why))


def schema_hint(method, tpl):
    """On a 422, print which fields the server's request model expects."""
    global _openapi
    try:
        if _openapi is None:
            _openapi = requests.get(BASE + "/openapi.json", timeout=TIMEOUT).json()
        op = _openapi["paths"].get(tpl, {}).get(method.lower(), {})
        schema = (
            op.get("requestBody", {}).get("content", {})
            .get("application/json", {}).get("schema")
        )
        if not schema:
            return

        def deref(s):
            if "$ref" in s:
                return _openapi["components"]["schemas"][s["$ref"].split("/")[-1]]
            return s

        s = deref(schema)
        required = set(s.get("required", []))
        print("      server expects:")
        for name, prop in s.get("properties", {}).items():
            p = deref(prop)
            typ = p.get("type") or ("enum " + str(p.get("enum")) if p.get("enum") else "object")
            star = " *required" if name in required else ""
            print(f"        - {name}: {typ}{star}")
    except Exception:
        pass


def call(label, method, tpl, expect, body=None, who="farmer", params=None,
         check=None, **path_params):
    """
    who   = "farmer" | "agro" | "stranger" | None (no token)
    check = optional function(parsed_json) -> bool; the test FAILS if it is False
    """
    path = tpl.format(**path_params)
    headers = {}
    token = tokens.get(who) if who else None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.request(
            method, BASE + path, json=body, headers=headers, params=params, timeout=TIMEOUT
        )
    except Exception as e:
        print(f"[FAIL] {label}: {e}")
        results.append((label, "FAIL", "no response"))
        return None

    ok = r.status_code in expect
    note = ""
    if ok and check is not None:
        try:
            if not check(json_or_none(r)):
                ok = False
                note = "status was fine, but the response body is not what the test expects"
        except Exception as e:
            ok = False
            note = f"body check raised {e!r}"

    ctype = r.headers.get("content-type", "")
    if "json" in ctype:
        shown = r.text[:220].replace("\n", " ")
    else:
        shown = f"<{ctype or 'no content-type'}, {len(r.content)} bytes>"
    print(f"[{'PASS' if ok else 'FAIL'}] {label}: {r.status_code} (expected {sorted(expect)})")
    print(f"      {shown}")
    if note:
        print(f"      {note}")
    if not ok and r.status_code == 422 and body is not None:
        schema_hint(method, tpl)
    results.append((label, "PASS" if ok else "FAIL", note or str(r.status_code)))
    return r


# ------------------------------------------------------------------- main ---
def main():
    print(f"Testing {BASE}\n")

    # ---- health + meta -----------------------------------------------------
    call("health", "GET", "/health", {200}, who=None)

    print("\n== META OPTIONS ==")
    call("GET /meta/options (no token)", "GET", "/meta/options", {200}, who=None,
         check=lambda j: j.get("farm_area_ha") == {"min": 0.01, "max": 50.0}
         and all(k in j for k in ("states", "crops", "equipment", "water_sources", "market_access")))

    # ---- AUTH + test users -------------------------------------------------
    print("\n== AUTH ==")
    farmer = user_payload("farmer", "farmer", 1)
    emails["farmer"] = farmer["email"]
    call("POST /auth/register (farmer)", "POST", "/auth/register", {200, 201}, farmer, who=None)
    r = call("POST /auth/login (farmer)", "POST", "/auth/login", {200},
             {"identifier": farmer["email"], "password": PASSWORD, "keep_signed_in": False},
             who=None)
    data = json_or_none(r)
    tokens["farmer"] = find_key(data, "access_token")
    refresh = find_key(data, "refresh_token")
    if not tokens["farmer"]:
        print("\nNo access token - cannot continue. Fix register/login first.")
        return finish()
    if refresh:
        r = call("POST /auth/refresh", "POST", "/auth/refresh", {200},
                 {"refresh_token": refresh}, who=None)
        new = find_key(json_or_none(r), "access_token")
        if new:
            tokens["farmer"] = new
    else:
        skip("POST /auth/refresh", "login returned no refresh_token")
    call("GET /auth/me", "GET", "/auth/me", {200})

    for who, tag, role, idx in (("agro", "agro", "agronomist", 2),
                                ("stranger", "stranger", "farmer", 3)):
        payload = user_payload(tag, role, idx)
        emails[who] = payload["email"]
        call(f"POST /auth/register ({role} '{tag}')", "POST", "/auth/register",
             {200, 201}, payload, who=None)
        r = call(f"POST /auth/login ({tag})", "POST", "/auth/login", {200},
                 {"identifier": payload["email"], "password": PASSWORD, "keep_signed_in": False},
                 who=None)
        tokens[who] = find_key(json_or_none(r), "access_token")
    if not tokens["agro"] or not tokens["stranger"]:
        print("\nCould not log in the agronomist/stranger users - cannot run sharing tests.")
        return finish()

    # ---- FARMS & BOUNDARY --------------------------------------------------
    print("\n== FARMS & BOUNDARY ==")
    call("POST /farms/validate-boundary (no farm id)", "POST", "/farms/validate-boundary",
         {200}, FEATURE, check=lambda j: j.get("valid") is True)
    r = call("POST /farms", "POST", "/farms", {200, 201}, FARM)
    fid = find_key(json_or_none(r), "id")
    if not fid:
        print("\nNo farm created - cannot continue.")
        return finish()
    call("GET /farms", "GET", "/farms", {200},
         check=lambda j: isinstance(j, list) and any(x.get("id") == fid for x in j))
    call("GET /farms/{id}", "GET", "/farms/{farm_id}", {200}, farm_id=fid)
    call("POST /farms/{id}/validate-boundary", "POST", "/farms/{farm_id}/validate-boundary",
         {200}, FEATURE, farm_id=fid)
    call("PUT /farms/{id}/boundary", "PUT", "/farms/{farm_id}/boundary",
         {200}, FEATURE_EDITED, farm_id=fid)
    call("GET /farms/{id}/boundary/export", "GET", "/farms/{farm_id}/boundary/export",
         {200}, farm_id=fid)

    # ---- PRIORITIES & CONSTRAINTS -----------------------------------------
    print("\n== PRIORITIES & CONSTRAINTS ==")
    call("PUT /farms/{id}/priorities", "PUT", "/farms/{farm_id}/priorities",
         {200}, PRIORITIES, farm_id=fid)
    call("GET /farms/{id}/priorities", "GET", "/farms/{farm_id}/priorities",
         {200}, farm_id=fid)
    call("PUT /farms/{id}/constraints", "PUT", "/farms/{farm_id}/constraints",
         {200}, CONSTRAINTS, farm_id=fid)

    # ---- SENSORS -----------------------------------------------------------
    print("\n== SENSOR READINGS ==")
    call("POST /farms/{id}/sensor-readings", "POST", "/farms/{farm_id}/sensor-readings",
         {200, 201}, SENSOR, farm_id=fid)
    call("GET /farms/{id}/sensor-readings", "GET", "/farms/{farm_id}/sensor-readings",
         {200}, farm_id=fid)

    # ---- EDIT FARM ---------------------------------------------------------
    print("\n== EDIT FARM ==")
    call("PUT /farms/{id} edits name, state, rotation", "PUT", "/farms/{farm_id}", {200},
         {"name": "Renamed Farm", "state": "Kano", "current_rotation": ["Cassava", "Maize"]},
         farm_id=fid,
         check=lambda j: j.get("name") == "Renamed Farm" and j.get("state") == "Kano"
         and j.get("current_rotation") == ["Cassava", "Maize"])
    call("unknown crop is rejected (422)", "PUT", "/farms/{farm_id}", {422},
         {"current_rotation": ["Bananas"]}, farm_id=fid)
    call("another user cannot edit (404)", "PUT", "/farms/{farm_id}", {404},
         {"name": "Hacked"}, who="stranger", farm_id=fid)

    # ---- SHARING -----------------------------------------------------------
    print("\n== SHARE WITH AGRONOMIST ==")
    r = call("POST /farms/{id}/shares (by email)", "POST", "/farms/{farm_id}/shares",
             {201}, {"identifier": emails["agro"]}, farm_id=fid)
    share_id = (json_or_none(r) or {}).get("id")
    call("sharing twice returns 409", "POST", "/farms/{farm_id}/shares", {409},
         {"identifier": emails["agro"]}, farm_id=fid)
    call("cannot share with yourself (422)", "POST", "/farms/{farm_id}/shares", {422},
         {"identifier": emails["farmer"]}, farm_id=fid)
    call("GET /farms/{id}/shares lists the agronomist", "GET", "/farms/{farm_id}/shares",
         {200}, farm_id=fid, check=lambda j: isinstance(j, list) and len(j) == 1)
    call("agronomist: GET /farms/shared-with-me", "GET", "/farms/shared-with-me", {200},
         who="agro",
         check=lambda j: isinstance(j, list) and len(j) == 1 and j[0].get("access") == "agronomist")
    call("agronomist can read the farm", "GET", "/farms/{farm_id}", {200},
         who="agro", farm_id=fid)
    call("agronomist cannot edit (read-only, 404)", "PUT", "/farms/{farm_id}", {404},
         {"name": "x"}, who="agro", farm_id=fid)
    call("stranger cannot read the farm (404)", "GET", "/farms/{farm_id}", {404},
         who="stranger", farm_id=fid)

    # ---- NASA ANALYSIS + live progress ------------------------------------
    print("\n== NASA ANALYSIS ==")
    call("GET rotation-options BEFORE analysis (expect 409)", "GET",
         "/farms/{farm_id}/rotation-options", {409}, farm_id=fid)
    call("POST /farms/{id}/run-analysis (expect 202 RUNNING)", "POST",
         "/farms/{farm_id}/run-analysis", {202}, farm_id=fid,
         check=lambda j: j.get("status") == "RUNNING")

    print("      polling analysis-status (up to 2 minutes)...")
    final_status = None
    seen = []
    farmer_headers = {"Authorization": f"Bearer {tokens['farmer']}"}
    for _ in range(60):
        time.sleep(2)
        try:
            j = requests.get(f"{BASE}/farms/{fid}/analysis-status",
                             headers=farmer_headers, timeout=TIMEOUT).json()
        except Exception as e:
            print(f"      poll error: {e}")
            continue
        status = (j.get("latest_run") or {}).get("status")
        prog = j.get("progress", {})
        snap = (status, tuple(sorted(prog.items())))
        if snap not in seen:
            seen.append(snap)
            print(f"      {status}  progress={prog}  summary={j.get('progress_summary')}")
        if status in ("COMPLETE", "FAILED", "NEEDS DATA", "NEEDS_DATA"):
            final_status = status
            break
    record("analysis finished within 2 minutes", final_status is not None,
           "still RUNNING after 2 minutes - check the uvicorn logs")

    call("GET /farms/{id}/analysis-status (progress + summary)", "GET",
         "/farms/{farm_id}/analysis-status", {200}, farm_id=fid,
         check=lambda j: bool(j.get("progress"))
         and "percent_finished" in j.get("progress_summary", {}))
    call("agronomist can read analysis-status", "GET", "/farms/{farm_id}/analysis-status",
         {200}, who="agro", farm_id=fid)
    call("GET /farms/{id}/evidence", "GET", "/farms/{farm_id}/evidence",
         {200, 404, 409}, farm_id=fid)

    # ---- RUN LISTS ---------------------------------------------------------
    print("\n== RUN LISTS ==")
    call("GET /farms/{id}/analysis-runs", "GET", "/farms/{farm_id}/analysis-runs", {200},
         farm_id=fid,
         check=lambda j: isinstance(j, list) and len(j) >= 1 and "indicators" not in j[0])
    call("GET /analysis-runs (all farms)", "GET", "/analysis-runs", {200},
         check=lambda j: isinstance(j, list) and any(x.get("farm_id") == fid for x in j))

    def latest_analysis_ok(j):
        mine = [x for x in j if x["id"] == fid]
        return bool(mine) and (mine[0].get("latest_analysis") or {}).get("status") in (
            "COMPLETE", "FAILED", "RUNNING", "NEEDS DATA", "NEEDS_DATA")

    call("GET /farms includes latest_analysis (status + date)", "GET", "/farms", {200},
         check=latest_analysis_ok)

    # ---- ROTATION PLANNER --------------------------------------------------
    print("\n== ROTATION PLANNER ==")
    done = final_status == "COMPLETE"
    r = call("GET /farms/{id}/rotation-options", "GET", "/farms/{farm_id}/rotation-options",
             {200} if done else {200, 409}, farm_id=fid)
    options = json_or_none(r) if (r is not None and r.status_code == 200) else None
    call("POST /farms/{id}/scenarios", "POST", "/farms/{farm_id}/scenarios", {200, 201},
         {"name": "Test scenario", "comparison": options or {}}, farm_id=fid)

    # ---- REPORTS & SCENARIOS ----------------------------------------------
    print("\n== REPORTS & SCENARIOS ==")
    call("GET /farms/{id}/scenarios", "GET", "/farms/{farm_id}/scenarios", {200}, farm_id=fid)
    call("GET /farms/{id}/report", "GET", "/farms/{farm_id}/report", {200, 409},
         params={"download": "true"}, farm_id=fid)

    # ---- AI ----------------------------------------------------------------
    print("\n== AI MODULE (200 = key configured, 503 = key missing; both are OK) ==")
    call("POST /ai/explain-option", "POST", "/ai/explain-option", {200, 409, 503},
         {"farm_id": fid, "option_index": 0})
    call("POST /ai/chat", "POST", "/ai/chat", {200, 503},
         {"farm_id": fid, "messages": CHAT_MESSAGES})

    # ---- NEGATIVE CHECKS ---------------------------------------------------
    print("\n== NEGATIVE CHECKS ==")
    call("GET /farms with NO token (expect 401/403)", "GET", "/farms", {401, 403}, who=None)
    call("GET /farms/not-an-id (expect 400)", "GET", "/farms/{farm_id}", {400},
         farm_id="not-an-id")
    call("GET /farms/<unknown id> (expect 404)", "GET", "/farms/{farm_id}", {404},
         farm_id=FAKE_OBJECT_ID)

    # ---- CLEAN UP ----------------------------------------------------------
    print("\n== CLEAN UP ==")
    if share_id:
        call("DELETE /farms/{id}/shares/{share_id} (revoke)", "DELETE",
             "/farms/{farm_id}/shares/{share_id}", {200}, farm_id=fid, share_id=share_id)
        call("revoked agronomist loses access (404)", "GET", "/farms/{farm_id}", {404},
             who="agro", farm_id=fid)
    else:
        skip("revoke share", "no share_id (share creation failed)")
    call("stranger cannot delete (404)", "DELETE", "/farms/{farm_id}", {404},
         who="stranger", farm_id=fid)
    call("DELETE /farms/{id}", "DELETE", "/farms/{farm_id}", {200}, farm_id=fid,
         check=lambda j: j.get("deleted") is True)
    call("deleted farm returns 404", "GET", "/farms/{farm_id}", {404}, farm_id=fid)

    finish()


def finish():
    print("\n" + "=" * 62)
    passed = sum(1 for _, s, _ in results if s == "PASS")
    failed = [x for x in results if x[1] == "FAIL"]
    skipped = sum(1 for _, s, _ in results if s == "SKIP")
    print(f"PASSED {passed}   FAILED {len(failed)}   SKIPPED {skipped}")
    for label, _, detail in failed:
        print(f"  FAIL: {label} -> {detail}")
    print("=" * 62)
    print("Note: the test farm is deleted at the end; the 3 test users stay in your database.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()