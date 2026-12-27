"""Local HTTP API. Binds to 127.0.0.1 only and refuses requests that did not come from this
machine's own pages (Host and Origin checks, plus a custom header on every write)."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .app import App, parse_as_of
from .config import API_PORT, REPO_ROOT, load_settings
from .engine.contract import EngineError
from .journal import JournalError
from .paper import GuardrailError
from .provenance import iso, utcnow

WEB_DIST = REPO_ROOT / "web" / "dist"
WRITE_HEADER = "x-contrastia"


def allowed_hosts(port: int) -> set[str]:
    hosts = set()
    for h in ("127.0.0.1", "localhost"):
        hosts |= {h, f"{h}:{port}"}
        for p in range(4480, 4490):
            hosts.add(f"{h}:{p}")
    return hosts


def create_app(app: App | None = None, port: int = API_PORT) -> FastAPI:
    state = {"app": app}
    lock = threading.Lock()

    def A() -> App:
        with lock:
            if state["app"] is None:
                state["app"] = App(load_settings())
            return state["app"]

    api = FastAPI(title="Contrastia local API", docs_url=None, redoc_url=None, openapi_url=None)
    hosts = allowed_hosts(port)

    @api.middleware("http")
    async def local_only(request: Request, call_next):
        host = (request.headers.get("host") or "").lower()
        if host not in hosts:
            return JSONResponse({"detail": "This server only answers requests addressed to this machine."}, status_code=421)
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1].lower() not in hosts:
            return JSONResponse({"detail": "Cross-site request refused."}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(WRITE_HEADER) != "1":
            return JSONResponse({"detail": "Writes need the X-Contrastia header."}, status_code=403)
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else resp.headers.get("Cache-Control", "no-cache")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return resp

    def asof(v: str | None) -> str | None:
        try:
            return parse_as_of(v)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    # ---- read ----------------------------------------------------------
    @api.get("/api/status")
    def status():
        return A().status()

    @api.get("/api/morning")
    def morning(as_of: str | None = None):
        a = A()
        b = asof(as_of)
        strip = a.strip(b)
        return {"as_of": as_of, "now": iso(utcnow()), "strip": strip, "changes": a.changes(b, strip), "ideas": a.ideas(limit=8), "sample": a.sample}

    @api.get("/api/search")
    def search(q: str = ""):
        return A().search(q[:40])

    @api.get("/api/security/{ticker}")
    def security(ticker: str, as_of: str | None = None):
        return A().security(_ticker(ticker), asof(as_of))

    @api.get("/api/fundamentals/{ticker}")
    def fundamentals(ticker: str, freq: str = "12m", as_of: str | None = None):
        if freq not in ("12m", "3m"):
            raise HTTPException(400, "freq is 12m or 3m")
        return A().fundamentals(_ticker(ticker), asof(as_of), freq)

    @api.get("/api/dcf/{ticker}")
    def dcf_defaults(ticker: str, as_of: str | None = None):
        return A().dcf_defaults(_ticker(ticker), asof(as_of))

    @api.get("/api/series")
    def series(subject: str, field: str = "value", as_of: str | None = None):
        return A().series_view(subject[:60], field[:40], asof(as_of))

    @api.get("/api/argentina")
    def argentina(as_of: str | None = None):
        return A().argentina(asof(as_of))

    @api.get("/api/real-return")
    def real_return(start: str, end: str, nominal: float | None = None):
        return A().real_return(start, end, nominal)

    @api.get("/api/provenance/{rid}")
    def provenance(rid: str):
        d = A().provenance(rid[:40])
        if not d:
            raise HTTPException(404, "No record with that id.")
        return d

    @api.get("/api/books")
    def books():
        a = A()
        return [{**b, "mandate": a.books.mandate(b["id"]), "valuation": a.books.valuation(b["id"])} for b in a.books.list()]

    @api.get("/api/books/{book}")
    def book(book: str, as_of: str | None = None):
        a = A()
        if not a.books.get(book):
            raise HTTPException(404, "No such book.")
        return {"book": a.books.get(book), "mandate": a.books.mandate(book), "valuation": a.books.valuation(book, as_of),
                "trades": a.books.trades(book), "analytics": a.books.analytics(book), "golive": a.books.golive(book),
                "mandate_history": a.books.mandate_history(book), "curve": a.books.equity_curve(book)}

    @api.get("/api/books/{book}/checks")
    def checks(book: str, subject: str, side: str, quantity: float, thesis_id: str | None = None):
        a = A()
        if not a.books.get(book):
            raise HTTPException(404, "No such book.")
        return [c.__dict__ for c in a.books.checks(book, _ticker(subject), side, quantity, thesis_id)]

    @api.get("/api/journal")
    def journal(q: str | None = None, kind: str | None = None, subject: str | None = None, book: str | None = None, as_of: str | None = None):
        a = A()
        if q:
            return {"entries": a.journal.search(q[:200]), "query": q}
        return {"entries": a.journal.list(kind=kind, subject=subject, book=book, as_of=as_of),
                "due": a.journal.due_reviews(), "patterns": a.journal.patterns(), "chain": a.journal.verify_chain()}

    @api.get("/api/journal/{eid}")
    def journal_entry(eid: str):
        e = A().journal.get(eid)
        if not e:
            raise HTTPException(404, "No such entry.")
        a = A()
        e["reviews"] = a.journal.reviews_for(eid) if e["kind"] == "thesis" else []
        e["corrections"] = [c for c in a.journal.list_all_corrections() if c["corrects"] == eid]
        return e

    @api.get("/api/ideas")
    def ideas():
        return A().ideas()

    @api.get("/api/ideas/{idea_id}")
    def idea(idea_id: str):
        a = A()
        if a.engine is None:
            raise HTTPException(404, "The research engine is not connected.")
        if not idea_id or len(idea_id) > 64 or not all(c.isalnum() or c in "_-" for c in idea_id):
            raise HTTPException(400, "Not an idea id.")
        try:
            i = a.idea_detail(idea_id)
        except EngineError as e:
            raise HTTPException(502, str(e)) from None
        if not i:
            raise HTTPException(404, "No such idea.")
        return i

    @api.get("/api/evidence")
    def evidence(entity: str | None = None, place: str | None = None):
        a = A()
        if a.engine is None:
            return {"connected": False, "records": []}
        return {"connected": True, "records": a.engine.evidence(entity=entity, place=place)}

    @api.get("/api/layouts")
    def layouts():
        return A().store.kv_get("layouts", {})

    @api.get("/api/alerts")
    def alerts():
        return A().store.kv_get("alerts", [])

    # ---- write (local state only; nothing leaves the machine) ---------
    @api.post("/api/refresh")
    def refresh(payload: dict = Body(default_factory=dict)):
        ticker = payload.get("ticker")
        return A().refresh(payload.get("scope", "morning"), _ticker(ticker) if ticker else None)

    @api.post("/api/dcf/{ticker}")
    def dcf(ticker: str, inputs: dict = Body(...)):
        try:
            return A().dcf(_ticker(ticker), inputs)
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e)) from None

    @api.post("/api/journal")
    def journal_add(payload: dict = Body(...)):
        try:
            return A().journal.add(payload.get("kind", "note"), payload.get("body") or {}, book=payload.get("book", "personal"),
                                   subject=payload.get("subject"), corrects=payload.get("corrects"))
        except JournalError as e:
            raise HTTPException(400, str(e)) from None

    @api.post("/api/books/{book}/trades")
    def trade(book: str, payload: dict = Body(...)):
        a = A()
        try:
            return a.books.log_trade(book, _ticker(payload.get("subject", "")), payload.get("side", "buy"), float(payload.get("quantity", 0)), payload.get("thesis_id"))
        except GuardrailError as e:
            raise HTTPException(409, {"rule": e.rule, "message": str(e)}) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @api.post("/api/books/{book}/golive")
    def golive(book: str, payload: dict = Body(...)):
        try:
            return A().books.write_golive(book, payload.get("text", ""))
        except GuardrailError as e:
            raise HTTPException(409, {"rule": e.rule, "message": str(e)}) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @api.post("/api/layouts")
    def save_layouts(payload: dict = Body(...)):
        A().store.kv_set("layouts", payload)
        return {"ok": True}

    @api.post("/api/alerts")
    def save_alert(payload: dict = Body(...)):
        a = A()
        kinds = ("move_abs", "move_pct", "above", "below", "gap_above")
        if payload.get("kind") not in kinds or not payload.get("subject") or payload.get("threshold") is None:
            raise HTTPException(400, f"alert needs subject, kind ({', '.join(kinds)}) and threshold")
        alerts = a.store.kv_get("alerts", [])
        item = {"id": f"a{len(alerts) + 1}_{int(utcnow().timestamp())}", "subject": payload["subject"][:60], "field": payload.get("field", "value")[:40],
                "kind": payload["kind"], "threshold": float(payload["threshold"]), "against": payload.get("against"),
                "text": (payload.get("text") or "")[:160] or f"{payload['subject']} {payload['kind']} {payload['threshold']}", "created_at": iso(utcnow())}
        alerts.append(item)
        a.store.kv_set("alerts", alerts)
        return item

    @api.post("/api/alerts/{alert_id}/delete")
    def delete_alert(alert_id: str):
        a = A()
        alerts = a.store.kv_get("alerts", [])
        kept = [x for x in alerts if x["id"] != alert_id]
        a.store.kv_set("alerts", kept)
        return {"removed": len(alerts) - len(kept)}

    @api.post("/api/export")
    def export(payload: dict = Body(...)):
        try:
            return A().export(payload.get("view", "?"), payload.get("params") or {}, list(payload.get("record_ids") or [])[:20000], bool(payload.get("confirm")))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @api.post("/api/quarantine/{provider}/release")
    def release(provider: str):
        A().store.release(provider)
        return {"ok": True}

    # ---- web app -------------------------------------------------------
    if WEB_DIST.exists():
        api.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @api.get("/{path:path}")
        def spa(path: str):
            if path == "api" or path.startswith("api/"):
                raise HTTPException(404, "No such API route.")
            f = (WEB_DIST / path).resolve()
            if path and f.is_file() and WEB_DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(WEB_DIST / "index.html")

    return api


def _ticker(t: str) -> str:
    t = (t or "").strip().upper()
    if not t or len(t) > 12 or not all(c.isalnum() or c in ".-" for c in t):
        raise HTTPException(400, "Not a ticker.")
    return t


def serve(port: int = API_PORT, workspace: str | None = None) -> None:
    import uvicorn

    if workspace:
        os.environ["CONTRASTIA_WORKSPACE"] = workspace
    app = App(load_settings(workspace))
    imported = app.vault.import_env(Path(REPO_ROOT / ".env"))
    if imported:
        print(f"Moved {len(imported)} key(s) from .env into the encrypted vault: {', '.join(imported)}. Values are not shown.")
    uvicorn.run(create_app(app, port), host="127.0.0.1", port=port, log_level="warning", access_log=False)
