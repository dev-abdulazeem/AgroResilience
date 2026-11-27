"""
ALL your endpoints in one readable place, with ready-to-copy example JSON.

    /json            everything in ONE JSON, well spaced (examples for every endpoint)
    /json/page       the same thing as a clean web page (easiest to read and share)
    /json/endpoints  short list, each endpoint with its own link
    /json/group/farms            one group only (auth, farms, ai, ...)
    /json/endpoint?method=POST&path=/farms    one endpoint, with the raw schema

The raw machine-readable spec stays at /openapi.json.
These pages are not listed inside /docs.
"""
import copy
import html
import json
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response

from app.models.analysis import SensorReading
from app.models.farm import Farm, FarmShare, SharedFarm

router = APIRouter(prefix="/json", tags=["docs-json"], include_in_schema=False)

METHODS = {"get", "post", "put", "patch", "delete"}
SAMPLE_ID = "64b7f3c2a1b2c3d4e5f60718"
SAMPLE_TIME = "2026-11-22T11:38:28Z"
GROUP_ORDER = ["meta", "auth", "farms", "sharing", "priorities", "sensor-readings",
               "analysis", "rotation", "reports", "ai"]

# ---------------------------------------------------------------------------
# Example values (so examples look real, and always pass your validation)
# ---------------------------------------------------------------------------
FIELD_EXAMPLES = {
    "identifier": "farmer@example.com",
    "email": "farmer@example.com",
    "phone": "08012345678",
    "password": "StrongPass123",
    "full_name": "Amina Bello",
    "role": "farmer",
    "state": "Kaduna",
    "farm_state": "Kaduna",
    "agreed_terms": True,
    "current_rotation": ["Maize", "Cowpea", "Maize"],
    "moisture_pct": 42.5,
    "device_name": "Soil probe 1",
    "id": SAMPLE_ID, "farm_id": SAMPLE_ID, "owner_id": SAMPLE_ID,
    "agronomist_id": SAMPLE_ID, "run_id": SAMPLE_ID, "share_id": SAMPLE_ID,
}

MODEL_EXAMPLES = {
    "GeoJSONPolygon": {
        "type": "Polygon",
        "coordinates": [[[7.4400, 10.5100], [7.4412, 10.5100], [7.4412, 10.5110],
                         [7.4400, 10.5110], [7.4400, 10.5100]]],
    },
    # weights must add up to 100
    "PriorityWeights": {"water_saving": 30, "soil_health": 30, "income": 25, "erosion_control": 15},
}

# Endpoints whose body is a plain dict in the code, so it cannot be worked out automatically
REQUEST_OVERRIDES = {
    ("POST", "/auth/refresh"): {"refresh_token": "string"},
    ("POST", "/farms/{farm_id}/scenarios"): {"name": "Maize, cowpea and cassava plan", "comparison": {}},
    ("POST", "/ai/explain-option"): {"farm_id": SAMPLE_ID, "option_index": 0},
    ("POST", "/ai/chat"): {"farm_id": SAMPLE_ID,
                           "messages": [{"role": "user", "content": "How is rainfall on my farm?"}]},
}

_USER = {"id": SAMPLE_ID, "full_name": "Amina Bello", "phone": "08012345678",
         "email": "farmer@example.com", "role": "farmer", "farm_state": "Kaduna",
         "agreed_terms": True, "agreed_at": SAMPLE_TIME}
RESPONSE_OVERRIDES = {
    ("POST", "/auth/register"): {"user": _USER, "tokens": {"access_token": "string", "refresh_token": "string", "token_type": "bearer"}},
    ("POST", "/auth/login"): {"user": _USER, "tokens": {"access_token": "string", "refresh_token": "string", "token_type": "bearer"}},
    ("POST", "/auth/refresh"): {"access_token": "string", "token_type": "bearer"},
    ("GET", "/auth/me"): _USER,
}

# Response shapes taken straight from your real models, so they never drift
RESPONSE_MODELS = {
    ("GET", "/farms"): ("list", Farm),
    ("POST", "/farms"): ("one", Farm),
    ("GET", "/farms/shared-with-me"): ("list", SharedFarm),
    ("GET", "/farms/{farm_id}"): ("one", Farm),
    ("PUT", "/farms/{farm_id}"): ("one", Farm),
    ("PUT", "/farms/{farm_id}/boundary"): ("one", Farm),
    ("POST", "/farms/{farm_id}/shares"): ("one", FarmShare),
    ("GET", "/farms/{farm_id}/shares"): ("list", FarmShare),
    ("POST", "/farms/{farm_id}/sensor-readings"): ("one", SensorReading),
    ("GET", "/farms/{farm_id}/sensor-readings"): ("list", SensorReading),
}

NOTES = {
    ("GET", "/meta/options"): "No token needed. Area limits and dropdown values, so nothing is hardcoded in the frontend.",
    ("POST", "/auth/login"): "identifier is the email OR phone. keep_signed_in=true gives a 30-day access token.",
    ("POST", "/auth/refresh"): "Send the refresh_token from login to get a new access_token when the old one expires.",
    ("POST", "/farms/validate-boundary"): "Checks a boundary WITHOUT saving anything. Call it live while the user draws, before the farm exists.",
    ("PUT", "/farms/{farm_id}"): "Send ONLY the fields you want to change. Owner only.",
    ("DELETE", "/farms/{farm_id}"): "Deletes the farm and everything attached to it (runs, readings, scenarios, shares). Owner only.",
    ("GET", "/farms/shared-with-me"): "For agronomists: farms that other users shared with them (read-only).",
    ("POST", "/farms/{farm_id}/shares"): "Share with an agronomist by email OR phone in 'identifier'. They get read-only access.",
    ("POST", "/farms/{farm_id}/run-analysis"): "Returns 202 straight away. Then poll GET /farms/{farm_id}/analysis-status until the status is COMPLETE or FAILED.",
    ("GET", "/farms/{farm_id}/analysis-status"): "While RUNNING, 'progress' shows each source as QUEUED, RUNNING, DONE or FAILED, for the progress screen.",
    ("GET", "/analysis-runs"): "Runs across all the user's farms. Optional ?status=COMPLETE|FAILED|RUNNING.",
    ("POST", "/farms/{farm_id}/scenarios"): "'comparison' is the object returned by GET /farms/{farm_id}/rotation-options.",
    ("POST", "/ai/explain-option"): "option_index: 0 = current rotation, 1 and 2 = the alternatives. Needs a completed analysis.",
}


# ---------------------------------------------------------------------------
# Building examples from the API description
# ---------------------------------------------------------------------------
def _example(schema, spec: dict, field: str | None = None, seen: tuple = ()):
    """Make a realistic example value from a JSON schema (like Swagger's 'Example Value')."""
    if field in FIELD_EXAMPLES:
        return copy.deepcopy(FIELD_EXAMPLES[field])
    if not isinstance(schema, dict):
        return None
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        if name in MODEL_EXAMPLES:
            return copy.deepcopy(MODEL_EXAMPLES[name])
        if name in seen:
            return {}
        target = spec.get("components", {}).get("schemas", {}).get(name, {})
        return _example(target, spec, field, seen + (name,))
    for key in ("example", "default", "const"):
        if schema.get(key) is not None:
            return copy.deepcopy(schema[key])
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if o.get("type") != "null"]
            return _example(options[0], spec, field, seen) if options else None
    if "allOf" in schema and schema["allOf"]:
        return _example(schema["allOf"][0], spec, field, seen)

    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {k: _example(v, spec, k, seen) for k, v in schema.get("properties", {}).items()}
    if kind == "array":
        return [_example(schema.get("items", {}), spec, None, seen)]
    if kind == "string":
        fmt = schema.get("format")
        if fmt == "date-time":
            return SAMPLE_TIME
        if fmt == "date":
            return SAMPLE_TIME[:10]
        return "string"
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    return None


def _model_example(model):
    schema = model.model_json_schema()
    return _example(schema, {"components": {"schemas": schema.get("$defs", {})}})


def _operations(spec: dict):
    for path, ops in sorted(spec.get("paths", {}).items()):
        for method, op in ops.items():
            if method in METHODS:
                yield method.upper(), path, op


def _params(op: dict, where: str, spec: dict) -> dict:
    out = {}
    for p in op.get("parameters", []):
        if p.get("in") == where:
            value = _example(p.get("schema", {}), spec, p["name"])
            out[p["name"]] = SAMPLE_ID if where == "path" and value == "string" else value
    return out


def _build(request: Request) -> dict:
    spec = request.app.openapi()
    groups: dict[str, list] = {}
    total = 0
    for method, path, op in _operations(spec):
        total += 1
        entry: dict = {
            "endpoint": f"{method} {path}",
            "summary": op.get("summary"),
            "needs_token": bool(op.get("security")),
        }
        if (method, path) in NOTES:
            entry["note"] = NOTES[(method, path)]
        for label, where in (("path_params", "path"), ("query_params", "query")):
            params = _params(op, where, spec)
            if params:
                entry[label] = params

        body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
        if (method, path) in REQUEST_OVERRIDES:
            entry["request_body"] = copy.deepcopy(REQUEST_OVERRIDES[(method, path)])
        elif body:
            entry["request_body"] = _example(body, spec)

        if (method, path) in RESPONSE_OVERRIDES:
            entry["response_example"] = copy.deepcopy(RESPONSE_OVERRIDES[(method, path)])
        elif (method, path) in RESPONSE_MODELS:
            shape, model = RESPONSE_MODELS[(method, path)]
            example = _model_example(model)
            entry["response_example"] = [example] if shape == "list" else example

        groups.setdefault((op.get("tags") or ["other"])[0], []).append(entry)

    ordered = {g: groups[g] for g in GROUP_ORDER if g in groups}
    ordered.update({g: v for g, v in groups.items() if g not in ordered})
    return {
        "api": spec.get("info", {}).get("title"),
        "base_url": str(request.base_url).rstrip("/"),
        "total_endpoints": total,
        "how_to_use_a_token": "Endpoints with needs_token=true want the header  Authorization: Bearer <access_token>  (the token comes from /auth/login).",
        "groups": ordered,
    }


def _fmt(obj, level: int = 0) -> str:
    """Pretty JSON, but short lists of numbers/words stay on one line (e.g. [7.44, 10.51])."""
    pad = "  " * level
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        inner = ",\n".join(f"{pad}  {json.dumps(k, ensure_ascii=False)}: {_fmt(v, level + 1)}" for k, v in obj.items())
        return "{\n" + inner + "\n" + pad + "}"
    if isinstance(obj, list):
        if not obj:
            return "[]"
        if all(not isinstance(i, (dict, list)) for i in obj):
            one = "[" + ", ".join(json.dumps(i, ensure_ascii=False, default=str) for i in obj) + "]"
            if len(one) <= 90:
                return one
        inner = ",\n".join(f"{pad}  {_fmt(i, level + 1)}" for i in obj)
        return "[\n" + inner + "\n" + pad + "]"
    return json.dumps(obj, ensure_ascii=False, default=str)


def _pretty(data) -> Response:
    return Response(content=_fmt(data), media_type="application/json")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("")
async def everything(request: Request):
    """ALL endpoints in one JSON, well spaced, with ready-to-copy example bodies."""
    return _pretty(_build(request))


@router.get("/page", response_class=HTMLResponse)
async def readable_page(request: Request):
    """The same content as a clean web page."""
    doc = _build(request)
    e = html.escape
    code = lambda obj: f"<pre><code>{e(_fmt(obj))}</code></pre>"

    nav = "".join(f'<a href="#g-{e(g)}">{e(g)} <small>({len(items)})</small></a>' for g, items in doc["groups"].items())
    sections = []
    for group, items in doc["groups"].items():
        cards = []
        for it in items:
            method, path = it["endpoint"].split(" ", 1)
            lock = '<span class="lock">needs token</span>' if it["needs_token"] else '<span class="open">no token</span>'
            parts = [f'<h3><span class="m {method}">{method}</span> <span class="path">{e(path)}</span> {lock}</h3>']
            if it.get("summary"):
                parts.append(f'<p class="sum">{e(it["summary"])}</p>')
            if it.get("note"):
                parts.append(f'<p class="note">{e(it["note"])}</p>')
            for key, title in (("path_params", "Path parameters"), ("query_params", "Query parameters"),
                               ("request_body", "Request body"), ("response_example", "Response example")):
                if key in it:
                    parts.append(f"<h4>{title}</h4>{code(it[key])}")
            cards.append(f'<section class="ep">{"".join(parts)}</section>')
        sections.append(f'<h2 id="g-{e(group)}">{e(group)}</h2>{"".join(cards)}')

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(doc["api"] or "API")} - all endpoints</title>
<style>
 body{{font:16px/1.6 system-ui,Segoe UI,Arial,sans-serif;max-width:900px;margin:0 auto;padding:24px;color:#1f2933;background:#fff}}
 h1{{margin:0 0 4px}} .sub{{color:#6b7780;margin:0 0 20px}}
 nav{{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 8px}}
 nav a{{padding:6px 12px;border:1px solid #dde3e0;border-radius:999px;text-decoration:none;color:#1f6b3a}}
 h2{{margin:44px 0 12px;padding-bottom:8px;border-bottom:2px solid #1f6b3a;color:#1f6b3a;text-transform:capitalize}}
 .ep{{margin:0 0 28px;padding:18px 20px;border:1px solid #dde3e0;border-radius:10px}}
 h3{{margin:0 0 6px;font-size:1.05rem;display:flex;gap:10px;align-items:center;flex-wrap:wrap}}
 h4{{margin:18px 0 6px;font-size:.8rem;letter-spacing:.06em;text-transform:uppercase;color:#6b7780}}
 .path{{font-family:Consolas,monospace;font-weight:700}}
 .m{{font-size:.78rem;font-weight:700;padding:3px 9px;border-radius:6px}}
 .GET{{background:#e3f0fa;color:#1565c0}} .POST{{background:#e2f3e6;color:#1f7a3d}}
 .PUT{{background:#fff1d6;color:#a85f00}} .DELETE{{background:#fde4e4;color:#b42318}}
 .lock,.open{{font-size:.75rem;padding:2px 8px;border-radius:999px;font-weight:600}}
 .lock{{background:#f2f7f4;color:#1f6b3a}} .open{{background:#eee;color:#555}}
 .sum{{margin:0;color:#3e4c59}} .note{{margin:6px 0 0;padding:8px 12px;background:#f2f7f4;border-left:3px solid #1f6b3a;border-radius:4px}}
 pre{{margin:0;padding:14px 16px;background:#f6f8f7;border:1px solid #e4e9e6;border-radius:8px;overflow-x:auto;line-height:1.55}}
 code{{font-family:Consolas,monospace;font-size:.88rem}}
</style></head><body>
<h1>{e(doc["api"] or "API")}</h1>
<p class="sub">{doc["total_endpoints"]} endpoints &middot; base URL <code>{e(doc["base_url"])}</code></p>
<p class="note">{e(doc["how_to_use_a_token"])}</p>
<nav>{nav}</nav>
{"".join(sections)}
</body></html>"""
    return HTMLResponse(page)


@router.get("/endpoints")
async def endpoint_list(request: Request):
    """A short list of every endpoint, each with a link to its own JSON."""
    base = str(request.base_url).rstrip("/")
    items = [
        {
            "method": method,
            "path": path,
            "summary": op.get("summary"),
            "group": (op.get("tags") or [None])[0],
            "needs_token": bool(op.get("security")),
            "json": f"{base}/json/endpoint?{urlencode({'method': method, 'path': path})}",
        }
        for method, path, op in _operations(request.app.openapi())
    ]
    return _pretty({"count": len(items), "endpoints": items})


def _resolve(node, spec: dict, seen: tuple = ()):
    """Replace every {"$ref": ...} with the real schema."""
    if isinstance(node, dict):
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            if name in seen:
                return {"_model": name, "_note": "recursive"}
            target = spec.get("components", {}).get("schemas", {}).get(name, {})
            return {"_model": name, **_resolve(target, spec, seen + (name,))}
        return {k: _resolve(v, spec, seen) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, spec, seen) for v in node]
    return node


@router.get("/group/{tag}")
async def group_json(tag: str, request: Request):
    """All endpoints of one group with examples, e.g. /json/group/farms."""
    doc = _build(request)
    if tag not in doc["groups"]:
        raise HTTPException(status_code=404, detail={"message": f"No group called '{tag}'", "groups": list(doc["groups"])})
    return _pretty({"group": tag, "count": len(doc["groups"][tag]), "endpoints": doc["groups"][tag]})


@router.get("/endpoint")
async def one_endpoint(
    request: Request,
    method: str = Query(..., description="GET, POST, PUT or DELETE"),
    path: str = Query(..., description="for example /farms or /farms/{farm_id}/shares"),
):
    """One single endpoint with its full raw schema (advanced)."""
    spec = request.app.openapi()
    op = spec.get("paths", {}).get(path, {}).get(method.lower())
    if not op:
        raise HTTPException(status_code=404, detail="No such endpoint. See /json/endpoints for the full list")
    return _pretty({"method": method.upper(), "path": path, **_resolve(op, spec)})
