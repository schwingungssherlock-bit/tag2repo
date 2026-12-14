"""FastAPI-Einstiegspunkt für FlowDesk (Python-Backend, Port 8000 inkl. /mock/v1-Brücke & SSE-Streaming)."""
from __future__ import annotations

import hmac
import json
from pathlib import Path
from typing import Any

from fastapi import Cookie, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import betrieb, db, harness, llm, rag, sla, team, triage, webhooks, zugang

app = FastAPI(title="FlowDesk API (Python)", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

CONN = db.verbinden()
if CONN.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='anfragen'").fetchone()[0] == 0:
    CONN.close()
    CONN = db.reset_datenbank()

RATE_LIMITER = betrieb.SlidingWindowRateLimiter()


def _externen_zugriff_absichern(request: Request) -> None:
    erlaubt, hinweis = betrieb.externer_llm_zugriff_erlaubt(
        CONN,
        host=request.headers.get("host", ""),
        forwarded_host=request.headers.get("x-forwarded-host", ""),
        session_token=request.cookies.get("flowdesk_session"),
        secret_header=request.headers.get("x-flowdesk-secret"),
    )
    if not erlaubt:
        raise HTTPException(status_code=401, detail=hinweis)


@app.get("/health")
def health() -> dict[str, Any]:
    cfg = llm.einstellungen()
    return {"status": "ok", "backend": "python", "modell": cfg.model, "provider": cfg.provider}


@app.get("/bereit")
def bereit(response: Response) -> dict[str, Any]:
    code, body = betrieb.readiness_pruefen(CONN)
    response.status_code = code
    return body


# --- Ein-Port-Brücke für das lokale Mock-LLM (Tag 04 / Tag 05 / Tag 07 über Port 8000) ---
@app.get("/mock/health")
@app.get("/mock/v1/health")
def mock_health_proxy() -> Response:
    code, raw, headers = betrieb.mock_proxy_weiterleiten("GET", "/health")
    return Response(content=raw, status_code=code, media_type=headers.get("Content-Type", "application/json"))


@app.post("/mock/v1/chat/completions")
async def mock_chat_proxy(request: Request) -> Response:
    body = await request.body()
    code, raw, headers = betrieb.mock_proxy_weiterleiten("POST", "/v1/chat/completions", body, dict(request.headers))
    resp_headers = {"Retry-After": headers["Retry-After"]} if "Retry-After" in headers else None
    return Response(
        content=raw,
        status_code=code,
        media_type=headers.get("Content-Type", "application/json"),
        headers=resp_headers,
    )


@app.post("/mock/v1/embeddings")
async def mock_embeddings_proxy(request: Request) -> Response:
    body = await request.body()
    code, raw, headers = betrieb.mock_proxy_weiterleiten("POST", "/v1/embeddings", body, dict(request.headers))
    return Response(content=raw, status_code=code, media_type=headers.get("Content-Type", "application/json"))


@app.get("/api/uebersicht")
def uebersicht() -> dict[str, Any]:
    return sla.uebersicht_berechnen(CONN)


@app.get("/api/status")
def status() -> dict[str, Any]:
    return sla.system_status_pruefen(CONN)


@app.get("/api/anfragen")
def anfragen_liste(
    flowdesk_session: str | None = Cookie(default=None),
    prioritaet: str | None = None,
) -> list[dict[str, Any]]:
    # Optionaler Filter ?prioritaet=...; ohne Parameter bleibt das Verhalten unverändert.
    if prioritaet is not None and prioritaet not in triage.ERLAUBTE_PRIORITAETEN:
        erlaubt = ", ".join(["kritisch", "hoch", "normal", "niedrig"])
        raise HTTPException(status_code=422, detail=f"Ungültige Priorität '{prioritaet}'. Erlaubt: {erlaubt}.")
    user = zugang.sitzung_pruefen(CONN, flowdesk_session)
    if user:
        liste = zugang.anfragen_fuer_benutzer(CONN, user)
    else:
        liste = [dict(r) for r in CONN.execute("SELECT * FROM anfragen ORDER BY erstellt_am DESC").fetchall()]
    if prioritaet is None:
        return liste
    return [a for a in liste if a["prioritaet"] == prioritaet]


@app.post("/api/anfragen/{anfrage_id}/sla-bewerten")
def sla_bewerten_route(anfrage_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    b = body or {}
    try:
        return sla.sla_bewerten(
            CONN,
            anfrage_id,
            geschaetzte_kosten_eur=float(b.get("geschaetzte_kosten_eur", 0.0)),
            ausserhalb_geschaeftszeit=bool(b.get("ausserhalb_geschaeftszeit", False)),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/webhooks/stoerung")
async def webhook_stoerung(
    request: Request,
    response: Response,
    x_flowdesk_secret: str | None = Header(default=None),
    x_flowdesk_signature: str | None = Header(default=None),
    x_idempotency_key: str | None = Header(default=None),
) -> dict[str, Any]:
    raw = await request.body()
    try:
        payload = json.loads(raw.decode("utf-8"))
        code, body = webhooks.stoerung_webhook_verarbeiten(
            CONN,
            payload,
            secret_header=x_flowdesk_secret,
            signature_header=x_flowdesk_signature,
            raw_body=raw,
            idempotency_key=x_idempotency_key,
        )
        response.status_code = code
        return body
    except webhooks.WebhookAuthFehler as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except (webhooks.WebhookValidierungsFehler, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/anfragen/{anfrage_id}/triage")
def triage_route(anfrage_id: str, request: Request) -> dict[str, Any]:
    _externen_zugriff_absichern(request)
    row = CONN.execute("SELECT * FROM anfragen WHERE id = ?", (anfrage_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anfrage nicht gefunden")
    clean = betrieb.pii_maskieren(row["text"])["bereinigt"]
    return triage.anfrage_triagieren(row["betreff"], clean)


@app.post("/api/wissen/fragen")
def wissen_route(body: dict[str, Any], request: Request) -> dict[str, Any]:
    _externen_zugriff_absichern(request)
    frage = str(body.get("frage", "")).strip()
    if not frage:
        raise HTTPException(status_code=422, detail="Feld 'frage' darf nicht leer sein")
    return rag.wissen_beantworten(CONN, frage)


@app.post("/api/wissen/import", status_code=201)
def wissen_import_route(
    body: dict[str, Any], x_flowdesk_secret: str | None = Header(default=None)
) -> dict[str, Any]:
    """Externer Handbuch-Import (z. B. aus n8n) in wissen_chunks - geschuetzt per X-Flowdesk-Secret."""
    if not x_flowdesk_secret or not hmac.compare_digest(x_flowdesk_secret, webhooks.webhook_secret()):
        db.audit_schreiben(CONN, "extern", "wissen_import", "api/wissen/import", "abgelehnt_401")
        raise HTTPException(status_code=401, detail="X-Flowdesk-Secret fehlt oder ist ungueltig")
    try:
        ergebnis = rag.wissen_importieren(CONN, body.get("dokumente"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.audit_schreiben(
        CONN, "extern", "wissen_import", ",".join(ergebnis["quellen"]), "erfolg", {"chunks": ergebnis["chunks"]}
    )
    return ergebnis


@app.post("/api/anfragen/{anfrage_id}/agent")
def agent_route(anfrage_id: str, request: Request) -> dict[str, Any]:
    _externen_zugriff_absichern(request)
    try:
        return harness.service_agent_ausfuehren(CONN, anfrage_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/anfragen/{anfrage_id}/team")
def team_route(anfrage_id: str, request: Request) -> dict[str, Any]:
    _externen_zugriff_absichern(request)
    try:
        return team.team_bearbeiten(CONN, anfrage_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/freigaben")
def freigaben_liste() -> list[dict[str, Any]]:
    return [dict(r) for r in CONN.execute("SELECT * FROM freigaben ORDER BY erstellt_am DESC").fetchall()]


@app.post("/api/freigaben/{freigabe_id}/entscheiden")
def freigabe_entscheiden(freigabe_id: str, body: dict[str, Any], flowdesk_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    user = zugang.sitzung_pruefen(CONN, flowdesk_session)
    if user and not zugang.darf_zugreifen(user["rolle"], "freigaben_entscheiden"):
        raise HTTPException(status_code=403, detail="Nur die Rolle 'teamleitung' darf Freigaben entscheiden.")
    status_neu = str(body.get("status", ""))
    if status_neu not in {"freigegeben", "abgelehnt"}:
        raise HTTPException(status_code=422, detail="Status muss 'freigegeben' oder 'abgelehnt' sein.")
    entscheider = user["email"] if user else "teamleitung-demo"
    CONN.execute("UPDATE freigaben SET status = ?, entschieden_von = ? WHERE id = ?", (status_neu, entscheider, freigabe_id))
    CONN.commit()
    db.audit_schreiben(CONN, entscheider, f"freigabe_{status_neu}", freigabe_id, "erfolg")
    return {"id": freigabe_id, "status": status_neu, "entschieden_von": entscheider}


@app.post("/api/chat")
def chat_stream(request: Request, body: dict[str, Any]) -> StreamingResponse:
    _externen_zugriff_absichern(request)
    client_ip = request.client.host if request.client else "lokal"
    if not RATE_LIMITER.erlauben(client_ip):
        raise HTTPException(status_code=429, detail="Zu viele Anfragen pro Minute – bitte kurz warten.")
    nachrichten = body.get("nachrichten") or []
    stream = rag.wissen_chat_stream(
        CONN,
        nachrichten,
        pii_filter=lambda txt: betrieb.pii_maskieren(txt)["bereinigt"],
    )
    return StreamingResponse(stream, media_type="text/event-stream")


@app.post("/api/auth/login")
def login(body: dict[str, Any], response: Response) -> dict[str, Any]:
    res = zugang.anmelden(CONN, str(body.get("email", "")), str(body.get("passwort", "")))
    if not res:
        raise HTTPException(status_code=401, detail="Ungültige Zugangsdaten")
    response.set_cookie("flowdesk_session", res["token"], httponly=True, path="/", samesite="lax")
    return res["benutzer"]


@app.get("/api/auth/me")
def me(flowdesk_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    user = zugang.sitzung_pruefen(CONN, flowdesk_session)
    if not user:
        raise HTTPException(status_code=401, detail="Nicht angemeldet")
    return user


@app.post("/api/auth/logout")
def logout(response: Response, flowdesk_session: str | None = Cookie(default=None)) -> dict[str, str]:
    if flowdesk_session:
        zugang.abmelden(CONN, flowdesk_session)
    response.delete_cookie("flowdesk_session", path="/")
    return {"status": "abgemeldet"}


@app.get("/api/compliance/audit-export")
def audit_export(flowdesk_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    user = zugang.sitzung_pruefen(CONN, flowdesk_session)
    if not user:
        raise HTTPException(status_code=401, detail="Anmeldung erforderlich")
    try:
        return betrieb.compliance_audit_export(CONN, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


# Ausgeliefertes Frontend im Staging-Container (Tag 13)
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
