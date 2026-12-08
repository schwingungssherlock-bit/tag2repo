"""Tag 13 (Betriebsschutz, Mock-Bridge, Public-Port-Guard) & Tag 14 (DSGVO PII-Redaktion & Audit-Export)."""
from __future__ import annotations

import hmac
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from collections import deque
from typing import Any

from . import llm, webhooks, zugang

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IBAN_RE = re.compile(r"\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b")
_PHONE_RE = re.compile(r"(?:\+49|0)(?:\s?[\(\)\/\-]?\s?\d){8,13}\b")
_LOKALE_HOSTS = ("localhost", "127.0.0.1", "[::1]", "testserver", "0.0.0.0")


class SlidingWindowRateLimiter:
    def __init__(self, max_pro_minute: int | None = None) -> None:
        self.max_pro_minute = max_pro_minute or int(os.environ.get("RATE_LIMIT_PRO_MINUTE", "30"))
        self._fenster: dict[str, deque[float]] = {}

    def erlauben(self, schluessel: str, jetzt: float | None = None) -> bool:
        now = jetzt if jetzt is not None else time.monotonic()
        q = self._fenster.setdefault(schluessel, deque())
        while q and (now - q[0]) > 60.0:
            q.popleft()
        if len(q) >= self.max_pro_minute:
            return False
        q.append(now)
        return True


def readiness_pruefen(conn: sqlite3.Connection) -> tuple[int, dict[str, Any]]:
    try:
        conn.execute("SELECT COUNT(*) FROM vertraege").fetchone()
        db_ok = True
    except Exception:
        db_ok = False
    cfg = llm.einstellungen()
    umgebung = os.environ.get("FLOWDESK_UMGEBUNG", "entwicklung")
    budget_ok = True if umgebung != "produktion" else (cfg.tagesbudget > 0 and cfg.budget_stopp)
    bereit = db_ok and budget_ok
    return (200 if bereit else 503), {
        "bereit": bereit,
        "datenbank": db_ok,
        "budget_schutz": budget_ok,
        "umgebung": umgebung,
    }


def externer_llm_zugriff_erlaubt(
    conn: sqlite3.Connection,
    *,
    host: str = "",
    forwarded_host: str = "",
    session_token: str | None = None,
    secret_header: str | None = None,
) -> tuple[bool, str]:
    """Schützt öffentliche Codespace-Ports im Live-Azure-Modus vor unbefugten externen KI-Aufrufen."""
    codespace = os.environ.get("CODESPACE_NAME", "").strip()
    if not codespace:
        return True, "lokal_ohne_codespace"
    if llm.einstellungen().provider != "azure":
        return True, "mock_oder_lokal"

    eff_host = (forwarded_host or host).strip().lower()
    ist_lokal = (not eff_host) or any(eff_host == h or eff_host.startswith(f"{h}:") for h in _LOKALE_HOSTS)
    if ist_lokal:
        return True, "lokaler_aufruf"

    if secret_header and hmac.compare_digest(secret_header.strip(), webhooks.webhook_secret()):
        return True, "webhook_secret"

    if zugang.sitzung_pruefen(conn, session_token) is not None:
        return True, "sitzung_gueltig"

    return (
        False,
        "Externer Zugriff auf kostenpflichtige KI-Endpunkte im öffentlichen Codespace-Port erfordert eine gültige Sitzung oder den Header X-Flowdesk-Secret.",
    )


def mock_ziel_basis_url() -> str:
    """Ermittelt die interne Basis-URL des lokalen Mock-LLM (Port 8099 bzw. Test-Server-Port)."""
    explizit = os.environ.get("MOCK_LLM_URL", "").strip()
    if explizit:
        return explizit.rstrip("/").removesuffix("/v1")
    kandidat = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/")
    if kandidat and ("127.0.0.1" in kandidat or "localhost" in kandidat) and "/mock" not in kandidat:
        return kandidat.removesuffix("/v1")
    return "http://127.0.0.1:8099"


def mock_proxy_weiterleiten(
    methode: str,
    pfad: str,
    body: bytes = b"",
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int, bytes, dict[str, str]]:
    """Leitet /mock/v1/*- und /mock/health-Anfragen von Port 8000 intern an 127.0.0.1:8099 weiter."""
    basis = mock_ziel_basis_url()
    ziel_url = f"{basis}{pfad}"
    eingehend = {k.lower(): v for k, v in (headers or {}).items()}
    req_headers = {
        "Content-Type": eingehend.get("content-type", "application/json"),
        "User-Agent": "FlowDesk-MockBridge/1.0",
    }
    auth = eingehend.get("authorization", "")
    if auth:
        req_headers["Authorization"] = auth
    elif pfad.endswith("/chat/completions"):
        req_headers["Authorization"] = "Bearer mock-key"

    req = urllib.request.Request(
        ziel_url,
        data=body if methode.upper() == "POST" else None,
        headers=req_headers,
        method=methode.upper(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_headers = {"Content-Type": resp.headers.get("Content-Type", "application/json; charset=utf-8")}
            if resp.headers.get("Retry-After"):
                resp_headers["Retry-After"] = str(resp.headers["Retry-After"])
            return resp.status, resp.read(), resp_headers
    except urllib.error.HTTPError as exc:
        err_headers = {"Content-Type": exc.headers.get("Content-Type", "application/json; charset=utf-8")}
        if exc.headers.get("Retry-After"):
            err_headers["Retry-After"] = str(exc.headers["Retry-After"])
        return exc.code, exc.read(), err_headers
    except Exception as exc:
        fehler_body = json.dumps(
            {
                "error": {
                    "message": f"Lokales Mock-LLM ({basis}) nicht erreichbar – bitte starte 'make mock' oder 'make start': {exc}",
                    "type": "proxy_error",
                }
            },
            ensure_ascii=False,
        ).encode("utf-8")
        return 502, fehler_body, {"Content-Type": "application/json; charset=utf-8"}


def pii_maskieren(text: str) -> dict[str, Any]:
    """Tag 14: Entfernt E-Mails, IBANs und Telefonnummern vor externen Modellaufrufen, behält aber Geräte-/Vertragscodes."""
    treffer: list[str] = []
    out = text

    def _repl(label: str):
        def _inner(_m: re.Match) -> str:
            treffer.append(label)
            return f"[{label}]"

        return _inner

    out = _EMAIL_RE.sub(_repl("EMAIL"), out)
    out = _IBAN_RE.sub(_repl("IBAN"), out)
    out = _PHONE_RE.sub(_repl("TELEFON"), out)
    return {"bereinigt": out, "maskierte_typen": treffer, "anzahl_maskierungen": len(treffer)}


def compliance_audit_export(conn: sqlite3.Connection, benutzer: dict[str, Any]) -> dict[str, Any]:
    if not zugang.darf_zugreifen(benutzer["rolle"], "compliance_export"):
        raise PermissionError("Compliance-Export ist nur für die Rolle 'teamleitung' erlaubt.")
    audit_rows = [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100").fetchall()]
    freigaben = [
        dict(r)
        for r in conn.execute(
            "SELECT id, anfrage_id, aktion, status, entschieden_von, erstellt_am FROM freigaben ORDER BY erstellt_am DESC"
        ).fetchall()
    ]
    return {
        "exportiert_von": benutzer["email"],
        "eu_ai_act_klassifizierung": "Transparenzpflichtig (Art. 50) – menschliche Aufsicht für schreibende Aktionen aktiv",
        "freigaben_gesamt": len(freigaben),
        "freigaben": freigaben,
        "audit_eintraege": audit_rows,
    }
