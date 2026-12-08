"""Pre-Tool-Hook für Claude Code & unseren Kurs-Harness (ab Tag 08): blockiert gefährliche Befehle & ungefragte Test-Manipulation.

Unterstützt sowohl das kompakte Kurs-Format `{"tool": ..., "arguments": ...}` als auch das
native Claude-Code-`PreToolUse`-Format `{"tool_name": ..., "tool_input": ...}`.
Bei einer Sperre (`exit 2`) wird die Begründung sowohl auf `sys.stderr` (für Claude Code `PreToolUse`)
als auch als JSON auf `sys.stdout` (für Terminal-Demos & Auswertungen) ausgegeben.
"""
from __future__ import annotations

import json
import re
import sys

FILE_EDIT_TOOLS = {
    "write_file",
    "edit_file",
    "write",
    "edit",
    "multiedit",
    "replace",
    "apply_patch",
    "str_replace_editor",
}

SHELL_TOOLS = {
    "bash",
    "sh",
    "shell",
    "run_command",
    "execute_command",
    "cmd",
}

PROTECTED_TEST_RE = re.compile(
    r"(test_flowdesk_all\.py|flowdesk\.test\.ts|chat\.test\.ts|tests[/\\]tag\d+)",
    re.IGNORECASE,
)

BLOCKED_PATTERNS = [
    (r"rm\s+-rf\s+/", "Rekursives Löschen ab Wurzelverzeichnis ist verboten."),
    (r"git\s+push\s+--force", "Force-Push ist im Kurs-Repository gesperrt."),
    (r"(^|[\s\"'/\\:])\.env(\.local)?([\s\"']|$)", "Direkter Zugriff auf echte .env-Secrets erfordert manuelle Prüfung."),
    (r"DROP\s+TABLE", "Ungeprüftes DROP TABLE ist verboten – nutze nummerierte Migrationen."),
    (r"AZURE_OPENAI_API_KEY\s*=\s*['\"]?[A-Za-z0-9_\-]{16,}", "Schreibe niemals einen echten AZURE_OPENAI_API_KEY in Dateien oder Befehle."),
    (r"\bsk-[A-Za-z0-9_\-]{16,}\b", "Klartext-API-Schlüssel (sk-...) dürfen nicht übergeben oder gespeichert werden."),
]


def _normalisiere_aufruf(payload: dict) -> tuple[str, str]:
    tool_name = str(payload.get("tool") or payload.get("tool_name") or "").strip()
    if "arguments" in payload and payload.get("arguments") is not None:
        raw_args = payload["arguments"]
    else:
        raw_args = payload.get("tool_input", {})
    if isinstance(raw_args, str):
        args_text = raw_args
    else:
        args_text = json.dumps(raw_args, ensure_ascii=False)
    return tool_name, args_text


def evaluate_tool_call(payload: dict) -> dict:
    tool_name, args_text = _normalisiere_aufruf(payload)
    tool_lower = tool_name.lower()

    # 1. Schutz bestehender Prüftests vor ungefragtem Überschreiben (Datei-Tools & Shell-Schreibzugriffe)
    if tool_lower in FILE_EDIT_TOOLS and PROTECTED_TEST_RE.search(args_text):
        return {
            "entscheidung": "fragen",
            "grund": (
                "Du möchtest eine geschützte Prüftest-Datei ändern "
                "(test_flowdesk_all.py, flowdesk.test.ts oder chat.test.ts). "
                "Bitte erst beim Menschen freigeben lassen."
            ),
        }

    if tool_lower in SHELL_TOOLS and PROTECTED_TEST_RE.search(args_text):
        if re.search(r"(>|>>|\bsed\s+-i\b|\btee\b|\bcp\b|\bmv\b|\brm\b)", args_text):
            return {
                "entscheidung": "fragen",
                "grund": "Shell-Schreibzugriff auf eine geschützte Prüftest-Datei erkannt. Bitte erst beim Menschen freigeben lassen.",
            }

    # 2. Harte Sicherheitsregeln gegen destruktive Kommandos und Secret-Leaks
    for pattern, reason in BLOCKED_PATTERNS:
        if re.search(pattern, args_text, re.IGNORECASE):
            return {"entscheidung": "blockieren", "grund": reason}

    return {"entscheidung": "erlauben", "grund": "Keine Regel verletzt."}


if __name__ == "__main__":
    raw = sys.stdin.read().strip() or "{}"
    result = evaluate_tool_call(json.loads(raw))
    result_json = json.dumps(result, ensure_ascii=False)
    print(result_json)
    if result["entscheidung"] != "erlauben":
        print(
            f"[FlowDesk PreToolUse-Hook · {result['entscheidung'].upper()}] {result['grund']} ({result_json})",
            file=sys.stderr,
        )
        sys.exit(2)
    sys.exit(0)
