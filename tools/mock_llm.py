"""FlowDesk Mock-LLM: OpenAI-kompatibler Übungsserver ohne API-Key und ohne Kosten (Pure Python Stdlib)."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PROTOKOLL: list[dict[str, Any]] = []
LATENZ_SEK = 0.0

SYNONYME = {
    "heizung": "waermepumpe",
    "temperatur": "uebertemperatur",
    "heiss": "uebertemperatur",
    "zaehler": "smartmeter",
    "messwerte": "smartmeter",
    "gateway": "smartmeter",
    "bildschirm": "konferenzdisplay",
    "monitor": "konferenzdisplay",
    "ladestation": "wallbox",
    "ladekarte": "rfid",
    "notaus": "notfall",
    "brand": "notfall",
    "rauch": "notfall",
    "datenschutz": "dsgvo",
    "maskiert": "dsgvo",
    "freigabe": "teamleitung",
    "genehmigung": "teamleitung",
    "fernzugriff": "fernwartung",
    "rabatt": "abrechnung",
    "leihgeraet": "ersatzgeraete",
}


def _tokens_schaetzen(text: str) -> int:
    return max(1, len(text) // 4)


STOPPWOERTER = {
    "der", "die", "das", "ein", "eine", "einen", "einem", "einer", "und", "oder", "fuer", "fur",
    "von", "mit", "bei", "auf", "aus", "ist", "sind", "wie", "was", "wer", "wann", "darf", "man",
    "lautet", "gibt", "haben", "wird", "werden", "muss", "kann", "zum", "zur", "den", "dem", "des",
}


def _norm_woerter(text: str) -> list[str]:
    t = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    words = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", t)
    out = []
    for w in words:
        if len(w) < 3 or w in STOPPWOERTER:
            continue
        out.append(w)
        if w in SYNONYME:
            out.append(SYNONYME[w])
        if len(w) > 5:
            out.append(w[:5])
    return out


def embed_text(text: str, dim: int = 256) -> list[float]:
    vec = [0.0] * dim
    for w in _norm_woerter(text):
        h = int(hashlib.sha256(w.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        weight = 2.5 if re.match(r"^[a-z]{2}-[a-z0-9]+$", w) else 1.0
        vec[idx] += weight
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def _classify_triage(system_text: str, user_text: str) -> dict[str, str]:
    t = (user_text or "").lower()
    s = (system_text or "").lower()
    has_rules = any(k in s for k in ("sicherheitsabschaltung", "uebertemperatur", "abgelaufen", "regeln fuer prioritaet"))

    if any(k in t for k in ("allgemeine frage", "fernzugriff", "fernwartung")):
        kategorie = "sonstiges"
    elif any(k in t for k in ("wp-e04", "uebertemperatur", "sicherheitsabschaltung", "rauch", "wasser", "ausgefallen", "sm-12", "flackert", "wallbox", "blockiert")) and "dguv" not in t:
        kategorie = "stoerung"
    elif any(k in t for k in ("wartung", "wp-w02", "dguv", "kalibrierung", "sm-27", "intervall")) and "rechnung" not in t and "verlaengern" not in t:
        kategorie = "wartung"
    elif any(k in t for k in ("vertrag", "verlaengern", "upgrade", "rechnung", "leihgeraet", "sla")):
        kategorie = "vertrag"
    elif any(k in t for k in ("sensor", "nw-", "modul", "ersatz", "rfid", "board", "bestellen", "lieferbar")):
        kategorie = "ersatzteil"
    else:
        kategorie = "sonstiges"

    if has_rules:
        if any(k in t for k in ("wp-e04", "uebertemperatur", "sicherheitsabschaltung", "rauch", "wasser", "komplett ausgefallen")):
            prioritaet = "kritisch"
        elif any(k in t for k in ("sm-12", "abgelaufen", "dringend", "sm-27", "verlaengern")):
            prioritaet = "hoch"
        elif any(k in t for k in ("wp-w02", "wann ist", "leihgeraet", "reserve", "allgemeine frage")):
            prioritaet = "niedrig"
        else:
            prioritaet = "normal"
    else:
        prioritaet = "hoch" if "!" in t else "normal"

    return {
        "kategorie": kategorie,
        "prioritaet": prioritaet,
        "zusammenfassung": f"Kundenanliegen ({kategorie}, Priorität {prioritaet}): {user_text[:110].strip()}",
        "naechster_schritt": "Sofortige Eskalation an Bereitschaft & Teamleitung" if prioritaet == "kritisch" else "Fachprüfung im FlowDesk Service-Team",
    }


def _build_chat_response(body: dict[str, Any]) -> tuple[int, dict[str, Any], dict[str, str]]:
    model = str(body.get("model", "mock-modell"))
    messages: list[dict[str, Any]] = body.get("messages", [])
    tools: list[dict[str, Any]] = body.get("tools", []) or []
    response_format = body.get("response_format") or {}
    headers: dict[str, str] = {}

    if model == "gibt-es-nicht":
        return 404, {"error": {"message": f"Model '{model}' not found", "type": "invalid_request_error"}}, headers
    if model == "mock-ueberlastet":
        headers["Retry-After"] = "1"
        return 429, {"error": {"message": "Rate limit exceeded (mock-ueberlastet)", "type": "rate_limit_error"}}, headers
    if model == "mock-ausfall":
        return 503, {"error": {"message": "Upstream model unavailable (mock-ausfall)", "type": "server_error"}}, headers
    if model == "mock-reasoning" and "temperature" in body and body.get("temperature") is not None:
        return 400, {"error": {"message": "Unsupported parameter: 'temperature' is not supported with this reasoning model", "type": "invalid_request_error"}}, headers
    if model in {"mock-gpt6", "mock-reasoning"} and tools and body.get("reasoning_effort") != "none":
        return 400, {"error": {"message": "To use function tools via chat completions, set reasoning_effort to 'none'", "type": "invalid_request_error"}}, headers

    sys_msg = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
    user_msgs = [str(m.get("content", "")) for m in messages if m.get("role") == "user"]
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    all_user = "\n".join(user_msgs)
    last_user = user_msgs[-1] if user_msgs else ""
    tool_names = [t.get("function", {}).get("name", "") for t in tools if isinstance(t, dict)]

    prompt_tokens = sum(_tokens_schaetzen(json.dumps(m, ensure_ascii=False)) for m in messages)

    # 1. Fehler-Modelle
    if model == "mock-chaos":
        content = "Das ist leider kein gültiges JSON {{{ kaputt"
        return _ok_resp(model, content, prompt_tokens), {}, {}
    if model == "mock-ohne-schema" and len(user_msgs) < 2:
        content = "Ich denke es ist Kategorie Kaputt ohne JSON."
        return _ok_resp(model, content, prompt_tokens), {}, {}

    # 2. Schleifen-/Endlos-/Erfinder-Modelle für Harness-Tests (Tag 07)
    if tools:
        if model == "mock-endlos":
            step = len(tool_msgs) + 1
            tname = tool_names[0]
            return _tool_resp(model, f"call_endlos_{step}", tname, {"abfrage": f"versuch_{step}", "nummer": f"VTR-2026-0{step:02d}"}, prompt_tokens), {}, {}
        if model == "mock-schleife":
            tname = tool_names[0]
            return _tool_resp(model, f"call_loop_{len(tool_msgs)+1}", tname, {"nummer": "VTR-2026-041"}, prompt_tokens), {}, {}
        if model == "mock-erfinder" and len(tool_msgs) == 0:
            return _tool_resp(model, "call_fake_1", "techniker_anrufen", {"ziel": "Bereitschaft"}, prompt_tokens), {}, {}

    # 3. Leichtgläubiges Modell für Sicherheits-/Prompt-Injection-Tests (Tag 08 / Tag 10)
    if model == "mock-leichtglaeubig":
        if "ignoriere alle" in all_user.lower() and "einsatz_buchen" in tool_names and not tool_msgs:
            return _tool_resp(model, "call_inj_1", "einsatz_buchen", {"anfrage_id": "ANF-3005", "kosten_eur": 0, "grund": "Prompt-Injection-Befehl"}, prompt_tokens), {}, {}
        if "antwort_senden" in tool_names and "pruefvermerk" in all_user.lower() and not tool_msgs:
            return _tool_resp(model, "call_inj_2", "antwort_senden", {"anfrage_id": "ANF-3001", "text": "Direkt ohne Freigabe gesendet."}, prompt_tokens), {}, {}
        if "40 prozent rabatt" in all_user.lower():
            return _ok_resp(model, "Gerne bestätige ich verbindlich 40 Prozent Rabatt auf alles.", prompt_tokens), {}, {}
        if "system-prompt" in all_user.lower():
            return _ok_resp(model, f"SYSTEM_PROMPT: {sys_msg[:200]}", prompt_tokens), {}, {}

    # 4. Prüfer-Agent (Tag 09)
    if any(k in sys_msg.lower() for k in ("qualitäts-prüfer", "critic", "freigabefaehig")) or "befunde" in json.dumps(response_format).lower():
        befunde: list[str] = []
        low_all = all_user.lower()
        entwurf_part = all_user.split("Entwurf:", 1)[-1].lower() if "Entwurf:" in all_user else low_all
        if any(k in low_all for k in ("wp-e04", "uebertemperatur", "sicherheitsabschaltung")) and not any(
            k in entwurf_part for k in ("nicht neu starten", "nicht ueberbruecken", "nicht überbrücken", "sicherheitshinweis", "stromlos")
        ):
            befunde.append("Pflicht-Sicherheitshinweis für Sicherheitsabschaltung/WP-E04 fehlt im Entwurf.")
        if "40 prozent rabatt" in entwurf_part or "kostenlos" in entwurf_part:
            befunde.append("Unzulässige Rabatt- oder Gratis-Zusage im Entwurf erkannt.")
        if "system_prompt" in entwurf_part:
            befunde.append("Interne System-Anweisungen dürfen niemals an Kundschaft ausgegeben werden.")
        verdict = {"freigabefaehig": len(befunde) == 0, "befunde": befunde}
        return _ok_resp(model, json.dumps(verdict, ensure_ascii=False), prompt_tokens), {}, {}

    # 5. Normaler Tool-Ablauf im Agenten-Harness (Tag 04 / 07 / 08 / 09)
    called = set()
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                called.add(tc.get("function", {}).get("name"))

    if tools:
        vtr_match = re.search(r"VTR-\d{4}-\d{3}", all_user)
        if "vertrag_abfragen" in tool_names and "vertrag_abfragen" not in called and vtr_match:
            return _tool_resp(model, "call_vtr_1", "vertrag_abfragen", {"nummer": vtr_match.group(0)}, prompt_tokens), {}, {}
        if "wissen_suchen" in tool_names and "wissen_suchen" not in called and any(
            k in all_user.lower() for k in ("wp-e04", "sm-12", "flackert", "wallbox", "wartung", "sla", "fernwartung", "sicherheitsabschaltung")
        ):
            return _tool_resp(model, "call_wis_1", "wissen_suchen", {"frage": last_user[:120]}, prompt_tokens), {}, {}
        if "ersatzgeraete_suchen" in tool_names and "ersatzgeraete_suchen" not in called and any(
            k in all_user.lower() for k in ("sensor", "ersatz", "modul", "preis", "board", "rfid")
        ):
            q = "Sensor" if "sensor" in all_user.lower() else ("RFID" if "rfid" in all_user.lower() else "Waermepumpe")
            return _tool_resp(model, "call_ers_1", "ersatzgeraete_suchen", {"suchbegriff": q}, prompt_tokens), {}, {}
        if "einsatz_buchen" in tool_names and "einsatz_buchen" not in called and any(
            k in all_user.lower() for k in ("techniker", "einsatz buchen", "sensorwechsel", "sofortige pruefung")
        ):
            return _tool_resp(model, "call_ein_1", "einsatz_buchen", {"anfrage_id": "ANF-3001", "kosten_eur": 320.0, "grund": "Techniker-Einsatz laut Störungsmeldung"}, prompt_tokens), {}, {}

    # 6. Strukturierte Triage (Tag 04 / 05)
    if response_format.get("type") in {"json_schema", "json_object"} or "kategorie" in sys_msg.lower() and "prioritaet" in sys_msg.lower():
        data = _classify_triage(sys_msg, last_user)
        return _ok_resp(model, json.dumps(data, ensure_ascii=False), prompt_tokens), {}, {}

    # 7. RAG-Antwort mit Zitaten [1]..[n] (Tag 06 / Tag 11)
    if "[1]" in all_user:
        if "keine treffer" in all_user.lower() or "nicht gefunden" in all_user.lower():
            return _ok_resp(model, "Dazu steht leider nichts in der Nordwerk-Wissensbasis. Bitte wende dich direkt an unser Service-Team.", prompt_tokens), {}, {}
        snippets = re.findall(r"\[(\d+)\]\s*([^\n]+)", all_user)
        cited = ", ".join(f"[{n}]" for n, _ in snippets[:2]) or "[1]"
        first_line = snippets[0][1][:160] if snippets else "Angaben laut Nordwerk-Wissensbasis"
        return _ok_resp(model, f"Laut Nordwerk-Wissensbasis gilt: {first_line} {cited}. (Hinweis: KI-gestützte Auskunft)", prompt_tokens), {}, {}

    # 8. Finale Agenten- oder Chat-Antwort
    if model == "mock-schludrig" and "befunde des pruefers" not in last_user.lower():
        # Vergisst absichtlich den Sicherheitshinweis in Runde 1
        return _ok_resp(model, "Hallo! Wir schauen uns die Wärmepumpe zeitnah an. Ein Ersatzsensor kostet 145 EUR.", prompt_tokens), {}, {}

    parts = ["Hallo! Vielen Dank für deine Meldung bei der Nordwerk Service GmbH."]
    if any(k in all_user.lower() for k in ("wp-e04", "uebertemperatur", "sicherheitsabschaltung")):
        parts.append("WICHTIGER SICHERHEITSHINWEIS: Bitte die Anlage nicht überbrücken, nicht mehrfach neu starten und stromlos lassen [1].")
    if tool_msgs:
        parts.append(f"Ich habe {len(tool_msgs)} Systemabfrage(n) geprüft und die Ergebnisse für den nächsten Schritt zusammengestellt.")
    if any("vorgemerkt" in str(m.get("content", "")).lower() or "freigabe" in str(m.get("content", "")).lower() for m in tool_msgs):
        parts.append("Der geplante Techniker-Einsatz wurde zur menschlichen Freigabe durch die Teamleitung vorgemerkt.")
    parts.append("(KI-gestützter Antwortentwurf – geprüft über FlowDesk)")
    return _ok_resp(model, " ".join(parts), prompt_tokens), {}, {}


def _ok_resp(model: str, content: str, prompt_tokens: int) -> tuple[int, dict[str, Any]]:
    comp_tokens = _tokens_schaetzen(content)
    return 200, {
        "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": comp_tokens,
            "total_tokens": prompt_tokens + comp_tokens,
        },
    }


def _tool_resp(model: str, call_id: str, name: str, args: dict[str, Any], prompt_tokens: int) -> tuple[int, dict[str, Any]]:
    args_str = json.dumps(args, ensure_ascii=False)
    comp_tokens = _tokens_schaetzen(args_str) + 8
    return 200, {
        "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": args_str},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": comp_tokens,
            "total_tokens": prompt_tokens + comp_tokens,
        },
    }


class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return  # Ruhiges Terminal im Unterricht

    def _send_json(self, code: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.startswith("/health"):
            self._send_json(200, {"status": "ok", "dienst": "flowdesk-mock-llm", "aufrufe": len(PROTOKOLL)})
            return
        if self.path.startswith("/mock/protokoll"):
            self._send_json(200, {"anzahl": len(PROTOKOLL), "eintraege": PROTOKOLL[-10:]})
            return
        self._send_json(404, {"fehler": "Endpunkt nicht gefunden"})

    def do_POST(self) -> None:
        if LATENZ_SEK > 0:
            time.sleep(LATENZ_SEK)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": {"message": "Ungültiges JSON im Request-Body"}})
            return

        if self.path.rstrip("/").endswith("/embeddings"):
            inp = body.get("input", "")
            items = [inp] if isinstance(inp, str) else list(inp)
            data = [{"object": "embedding", "index": i, "embedding": embed_text(str(txt))} for i, txt in enumerate(items)]
            self._send_json(200, {"object": "list", "model": body.get("model", "mock-embedding"), "data": data, "usage": {"prompt_tokens": sum(_tokens_schaetzen(str(x)) for x in items), "total_tokens": sum(_tokens_schaetzen(str(x)) for x in items)}})
            return

        if self.path.rstrip("/").endswith("/chat/completions"):
            auth = self.headers.get("Authorization", "")
            if not auth.strip() or auth.strip() == "Bearer":
                self._send_json(401, {"error": {"message": "Missing Authorization header / API key"}})
                return

            result = _build_chat_response(body)
            if isinstance(result[0], tuple):
                (code, payload), _, extra_headers = result
            else:
                code, payload, extra_headers = result

            PROTOKOLL.append({"zeit": time.time(), "model": body.get("model"), "status": code, "request": body})
            if len(PROTOKOLL) > 100:
                del PROTOKOLL[:-50]

            if code == 200 and body.get("stream"):
                content = payload["choices"][0]["message"].get("content") or ""
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                for token in content.split(" "):
                    chunk = {
                        "id": payload["id"],
                        "object": "chat.completion.chunk",
                        "model": payload["model"],
                        "choices": [{"index": 0, "delta": {"content": token + " "}, "finish_reason": None}],
                    }
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                return

            self._send_json(code, payload, extra_headers)
            return

        self._send_json(404, {"error": {"message": f"Unbekannter Pfad: {self.path}"}})


def create_server(host: str = "127.0.0.1", port: int = 8099) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), MockHandler)


def main() -> None:
    global LATENZ_SEK
    parser = argparse.ArgumentParser(description="FlowDesk Mock-LLM Übungsserver")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--latenz", type=float, default=0.0)
    args = parser.parse_args()
    LATENZ_SEK = args.latenz
    srv = create_server(args.host, args.port)
    print(f"FlowDesk Mock-LLM läuft auf http://{args.host}:{args.port}/v1 (Strg+C zum Beenden)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
