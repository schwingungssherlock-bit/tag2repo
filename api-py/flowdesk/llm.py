"""Anbieterneutraler OpenAI-kompatibler LLM-Client mit Azure-Unterstützung, Kosten-Log, Retry, Failover & SSE-Streaming."""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
KOSTEN_LOG = REPO_ROOT / "kosten.jsonl"
_GESAMT_KOSTEN_USD = 0.0
_OHNE_TEMPERATUR = ("mock-reasoning", "o1", "o3", "o4", "gpt-5", "gpt-6")


def dotenv_laden(pfad: Path | None = None, *, override: bool = False) -> None:
    """Lädt Schlüssel-Wert-Paare aus REPO_ROOT/.env ohne externe Pflichtpakete (override=False schützt Codespace-Secrets)."""
    target = pfad or (REPO_ROOT / ".env")
    if not target.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(target, override=override)
        return
    except Exception:
        pass

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].strip()
        if override or key not in os.environ:
            os.environ[key] = val


dotenv_laden(override=False)


@dataclass
class LLMEinstellungen:
    base_url: str
    api_key: str
    model: str
    fallback_model: str
    embedding_model: str
    temperature: float | None
    reasoning_effort: str | None
    preis_input_pro_mio: float | None
    preis_output_pro_mio: float | None
    tagesbudget: float
    budget_stopp: bool
    provider: str = "mock"
    embedding_base_url: str = ""
    embedding_api_key: str = ""


class BudgetUeberschrittenFehler(RuntimeError):
    pass


class LLMAufrufFehler(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"LLM-Fehler {status}: {message}")
        self.status = status
        self.message = message


def kosten_pfad() -> Path:
    raw = os.environ.get("FLOWDESK_KOSTEN_PFAD", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else REPO_ROOT / p
    return KOSTEN_LOG


def einstellungen() -> LLMEinstellungen:
    dotenv_laden(override=False)

    def _opt_float(key: str) -> float | None:
        v = os.environ.get(key, "").strip()
        return float(v) if v else None

    raw_provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    raw_llm_base = os.environ.get("LLM_BASE_URL", "").strip()

    ist_azure = raw_provider == "azure" or (
        not raw_provider
        and (".openai.azure.com" in raw_llm_base.lower() or ".services.ai.azure.com" in raw_llm_base.lower())
    )

    if ist_azure:
        provider = "azure"
        base_url = (
            os.environ.get("AZURE_OPENAI_BASE_URL", "").strip()
            or raw_llm_base
            or "http://127.0.0.1:8099/v1"
        ).rstrip("/")
        if ".openai.azure.com" in base_url.lower() and "/openai" not in base_url.lower():
            base_url = f"{base_url}/openai/v1"
        api_key = (
            os.environ.get("AZURE_OPENAI_API_KEY", "").strip()
            or os.environ.get("LLM_API_KEY", "").strip()
            or "mock-key"
        )
        model = (
            os.environ.get("AZURE_OPENAI_MODEL", "").strip()
            or os.environ.get("LLM_MODEL", "").strip()
            or "gpt-4.1-mini"
        )
        raw_fb = os.environ.get("LLM_FALLBACK_MODEL", "").strip()
        fallback_model = model if (not raw_fb or raw_fb == "mock-modell") else raw_fb
        az_emb = os.environ.get("AZURE_OPENAI_EMBEDDING_MODEL", "").strip()
        llm_emb = os.environ.get("LLM_EMBEDDING_MODEL", "").strip()
        if az_emb:
            emb = az_emb
        elif llm_emb and (model.startswith("mock") or llm_emb != "mock-embedding"):
            emb = llm_emb
        else:
            emb = "mock-embedding" if model.startswith("mock") else "text-embedding-3-small"
    else:
        base_url = (raw_llm_base or "http://127.0.0.1:8099/v1").rstrip("/")
        api_key = os.environ.get("LLM_API_KEY", "mock-key")
        model = os.environ.get("LLM_MODEL", "mock-modell").strip() or "mock-modell"
        fallback_model = os.environ.get("LLM_FALLBACK_MODEL", "mock-modell").strip() or "mock-modell"
        emb = os.environ.get("LLM_EMBEDDING_MODEL", "").strip()
        if not emb:
            emb = "mock-embedding" if model.startswith("mock") else "text-embedding-3-small"
        provider = raw_provider or ("mock" if model.startswith("mock") else "openai")

    emb_base = (os.environ.get("LLM_EMBEDDING_BASE_URL", "").strip() or base_url).rstrip("/")
    emb_key = os.environ.get("LLM_EMBEDDING_API_KEY", "").strip() or api_key

    return LLMEinstellungen(
        base_url=base_url,
        api_key=api_key,
        model=model,
        fallback_model=fallback_model,
        embedding_model=emb,
        temperature=_opt_float("LLM_TEMPERATURE"),
        reasoning_effort=os.environ.get("LLM_REASONING_EFFORT", "").strip() or None,
        preis_input_pro_mio=_opt_float("LLM_PREIS_INPUT_PRO_MIO"),
        preis_output_pro_mio=_opt_float("LLM_PREIS_OUTPUT_PRO_MIO"),
        tagesbudget=float(os.environ.get("LLM_TAGESBUDGET", "2.00")),
        budget_stopp=os.environ.get("LLM_BUDGET_STOPP", "1") == "1",
        provider=provider,
        embedding_base_url=emb_base,
        embedding_api_key=emb_key,
    )


def kosten_usd(input_tokens: int, output_tokens: int) -> float | None:
    cfg = einstellungen()
    if cfg.preis_input_pro_mio is None or cfg.preis_output_pro_mio is None:
        return None
    val = (input_tokens * cfg.preis_input_pro_mio + output_tokens * cfg.preis_output_pro_mio) / 1_000_000.0
    return round(val, 8)


def _kosten_protokollieren(
    modell: str,
    typ: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    global _GESAMT_KOSTEN_USD
    betrag = kosten_usd(prompt_tokens, completion_tokens) or 0.0
    _GESAMT_KOSTEN_USD += betrag
    eintrag = {
        "zeitpunkt": datetime.now(timezone.utc).isoformat(),
        "modell": modell,
        "typ": typ,
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "kosten_usd": betrag,
    }
    try:
        ziel = kosten_pfad()
        ziel.parent.mkdir(parents=True, exist_ok=True)
        with ziel.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return betrag


def budget_zuruecksetzen() -> None:
    global _GESAMT_KOSTEN_USD
    _GESAMT_KOSTEN_USD = 0.0


def budget_pruefen() -> float:
    cfg = einstellungen()
    if cfg.budget_stopp and _GESAMT_KOSTEN_USD >= cfg.tagesbudget:
        raise BudgetUeberschrittenFehler(
            f"Tagesbudget erreicht ({_GESAMT_KOSTEN_USD:.4f} USD >= {cfg.tagesbudget:.2f} USD)."
        )
    return _GESAMT_KOSTEN_USD


def _standard_headers(api_key: str, *, accept: str = "application/json") -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": accept,
        "User-Agent": "FlowDesk/1.0",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _post_json(url: str, api_key: str, payload: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=_standard_headers(api_key),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise LLMAufrufFehler(exc.code, body) from exc
    except Exception as exc:
        raise LLMAufrufFehler(503, str(exc)) from exc


def _build_chat_body(
    cfg: LLMEinstellungen,
    m_name: str,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    stream: bool = False,
) -> dict[str, Any]:
    body: dict[str, Any] = {"model": m_name, "messages": messages}
    if tools:
        body["tools"] = tools
    if response_format:
        body["response_format"] = response_format
    if cfg.reasoning_effort:
        body["reasoning_effort"] = cfg.reasoning_effort
    elif tools and m_name.startswith(("mock-reasoning", "mock-gpt6")):
        body["reasoning_effort"] = "none"
    if cfg.temperature is not None and not m_name.lower().startswith(_OHNE_TEMPERATUR):
        body["temperature"] = cfg.temperature
    if stream:
        body["stream"] = True
    return body


def chat_completion(
    messages: list[dict[str, Any]],
    *,
    model: str | None = None,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    timeout: float = 15.0,
    max_retries: int = 2,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    budget_pruefen()
    cfg = einstellungen()
    target_model = model or cfg.model

    url = f"{cfg.base_url}/chat/completions"
    last_err: LLMAufrufFehler | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = _post_json(
                url,
                cfg.api_key,
                _build_chat_body(cfg, target_model, messages, tools=tools, response_format=response_format),
                timeout=timeout,
            )
            usage = resp.get("usage", {})
            _kosten_protokollieren(
                str(resp.get("model") or target_model),
                "chat",
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
            )
            return resp
        except LLMAufrufFehler as err:
            last_err = err
            # Nur transiente Fehler wiederholen (429 / 502 / 503), NIEMALS 400/401/404!
            if err.status not in {429, 502, 503}:
                raise
            if attempt < max_retries:
                time.sleep(0.05 * (2**attempt) + random.uniform(0, 0.02))

    # Optionales Failover auf Ersatzmodell (Tag 13 Pro) inkl. Kosten-Erfassung
    if allow_fallback and cfg.fallback_model and cfg.fallback_model != target_model:
        resp = _post_json(
            url,
            cfg.api_key,
            _build_chat_body(cfg, cfg.fallback_model, messages, tools=tools, response_format=response_format),
            timeout=timeout,
        )
        resp["_failover_aktiv"] = True
        usage = resp.get("usage", {})
        _kosten_protokollieren(
            str(resp.get("model") or cfg.fallback_model),
            "chat",
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
        )
        return resp
    assert last_err is not None
    raise last_err


def chat_completion_stream(
    messages: list[dict[str, Any]],
    *,
    model: str | None = None,
    timeout: float = 30.0,
    allow_fallback: bool = True,
) -> Iterator[str]:
    """Echter SSE-Token-Stream (`stream: true`) gegen OpenAI-kompatible Endpunkte inkl. Kosten-Log."""
    budget_pruefen()
    cfg = einstellungen()
    target_model = model or cfg.model
    url = f"{cfg.base_url}/chat/completions"

    def _stream_von_modell(m_name: str) -> Iterator[str]:
        payload = _build_chat_body(cfg, m_name, messages, stream=True)
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=_standard_headers(cfg.api_key, accept="text/event-stream"),
            method="POST",
        )
        prompt_tok_est = sum(max(1, len(json.dumps(m, ensure_ascii=False)) // 4) for m in messages)
        gesammelt: list[str] = []
        usage_in: int | None = None
        usage_out: int | None = None
        eff_model = m_name
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/event-stream" not in ctype:
                    data = json.loads(resp.read().decode("utf-8"))
                    text = data.get("choices", [{}])[0].get("message", {}).get("content") or ""
                    u = data.get("usage", {})
                    _kosten_protokollieren(
                        str(data.get("model") or m_name),
                        "chat",
                        int(u.get("prompt_tokens", prompt_tok_est)),
                        int(u.get("completion_tokens", max(1, len(text) // 4))),
                    )
                    for idx, wort in enumerate(text.split(" ")):
                        if wort or idx > 0:
                            yield wort + (" " if idx < len(text.split(" ")) - 1 else "")
                    return

                for raw_bytes in resp:
                    line = raw_bytes.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except Exception:
                        continue
                    if chunk.get("model"):
                        eff_model = str(chunk["model"])
                    if chunk.get("usage"):
                        usage_in = int(chunk["usage"].get("prompt_tokens", prompt_tok_est))
                        usage_out = int(chunk["usage"].get("completion_tokens", 0))
                    choices = chunk.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        piece = delta.get("content")
                        if piece:
                            gesammelt.append(str(piece))
                            yield str(piece)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            raise LLMAufrufFehler(exc.code, body) from exc
        except LLMAufrufFehler:
            raise
        except Exception as exc:
            raise LLMAufrufFehler(503, str(exc)) from exc

        volltext = "".join(gesammelt)
        comp_tok = usage_out if usage_out is not None else (max(1, len(volltext) // 4) if volltext else 0)
        _kosten_protokollieren(eff_model, "chat", usage_in if usage_in is not None else prompt_tok_est, comp_tok)

    try:
        yield from _stream_von_modell(target_model)
    except LLMAufrufFehler as err:
        if allow_fallback and err.status in {429, 502, 503} and cfg.fallback_model and cfg.fallback_model != target_model:
            yield from _stream_von_modell(cfg.fallback_model)
            return
        raise


def embeddings_erzeugen(texte: list[str], timeout: float = 15.0) -> list[list[float]]:
    cfg = einstellungen()
    url = f"{cfg.embedding_base_url}/embeddings"
    resp = _post_json(url, cfg.embedding_api_key, {"model": cfg.embedding_model, "input": texte}, timeout=timeout)
    usage = resp.get("usage", {})
    prompt_tokens = int(usage.get("prompt_tokens", sum(max(1, len(t) // 4) for t in texte)))
    _kosten_protokollieren(str(resp.get("model") or cfg.embedding_model), "embedding", prompt_tokens, 0)
    return [item["embedding"] for item in resp["data"]]
