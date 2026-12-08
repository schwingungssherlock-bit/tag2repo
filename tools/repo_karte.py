"""Erzeugt eine kompakte Repository-Karte (docs/repo-karte.md) für den Coding-Assistenten."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "dist"}


def build_map() -> str:
    lines = ["# FlowDesk Repo-Karte", "", "Übersicht aller relevanten Dateien im Repository:", ""]
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or any(part in SKIP for part in p.parts):
            continue
        rel = p.relative_to(ROOT).as_posix()
        lines.append(f"- `{rel}`")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    out = ROOT / "docs" / "repo-karte.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_map(), encoding="utf-8")
    print(f"Repo-Karte aktualisiert: {out}")
