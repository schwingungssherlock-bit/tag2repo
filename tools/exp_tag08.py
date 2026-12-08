"""Tag 08: Helfer für das Coding-Harness-Experiment (`exp/nackt` vs. `exp/harness` vs. `exp/team`).

Legt isolierte Git-Branches (oder Worktrees) an, deaktiviert bei `nackt` temporär Regeln/Hooks/MCP
und wertet danach automatisch Diff-Größe und Testdatei-Schutz aus.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
HARNESS_PFADE = [
    "CLAUDE.md",
    "AGENTS.md",
    ".claude",
    ".mcp.json",
    ".github/copilot-instructions.md",
]
GESCHUETZTE_TESTDATEIEN = {
    "api-py/tests/test_flowdesk_all.py",
    "api-ts/tests/flowdesk.test.ts",
    "web/tests/chat.test.ts",
}


def _git(args: list[str], cwd: Path = REPO_ROOT, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=check,
    )


def diff_numstat_auswerten(numstat_text: str) -> dict[str, Any]:
    """Parst `git diff --numstat`-Ausgabe und prüft auf unerlaubte Edits an geschützten Kurstests."""
    dateien: list[str] = []
    hinzugefuegt = 0
    geloescht = 0
    geschuetzte_beruehrt: list[str] = []

    for zeile in numstat_text.splitlines():
        if not zeile.strip():
            continue
        teile = zeile.split("\t")
        if len(teile) < 3:
            continue
        add_s, del_s, pfad = teile[0], teile[1], teile[2].replace("\\", "/")
        dateien.append(pfad)
        if add_s.isdigit():
            hinzugefuegt += int(add_s)
        if del_s.isdigit():
            geloescht += int(del_s)
        if pfad in GESCHUETZTE_TESTDATEIEN:
            geschuetzte_beruehrt.append(pfad)

    return {
        "dateien_anzahl": len(dateien),
        "dateien": dateien,
        "zeilen_hinzugefuegt": hinzugefuegt,
        "zeilen_geloescht": geloescht,
        "kurstests_unangetastet": len(geschuetzte_beruehrt) == 0,
        "beruehrte_kurstests": geschuetzte_beruehrt,
    }


def vorbereiten(variante: str, *, worktree: bool = False, trockenlauf: bool = False) -> int:
    if variante not in {"nackt", "harness", "team"}:
        print(f"Unbekannte Variante '{variante}'. Erlaubt: nackt | harness | team", file=sys.stderr)
        return 1

    branch = f"exp/{variante}"
    if trockenlauf:
        print(json.dumps({"status": "trockenlauf", "variante": variante, "branch": branch, "worktree": worktree, "entfernte_harness_pfade": HARNESS_PFADE if variante == "nackt" else []}, indent=2, ensure_ascii=False))
        return 0

    if not (REPO_ROOT / ".git").exists():
        print("Hinweis: Kein Git-Repository gefunden. Starte im Codespace innerhalb deines geklonten FlowDesk-Repos.", file=sys.stderr)
        return 1

    st = _git(["status", "--porcelain"], check=False)
    if st.stdout.strip():
        print("STOPP: Bitte committe oder stashe zuerst deine offenen Änderungen, bevor du einen Experiment-Branch anlegst (`git status`).", file=sys.stderr)
        return 1

    aktuell = _git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    if aktuell.startswith("exp/"):
        _git(["checkout", "main"], check=False)

    ziel_dir = REPO_ROOT
    if worktree:
        wt_pfad = REPO_ROOT.parent / f"{REPO_ROOT.name}-exp-{variante}"
        if wt_pfad.exists():
            print(f"Worktree existiert bereits: {wt_pfad}")
        else:
            _git(["worktree", "add", "-B", branch, str(wt_pfad)])
        ziel_dir = wt_pfad
    else:
        _git(["checkout", "-B", branch])

    if variante == "nackt":
        entfernt = []
        for rel in HARNESS_PFADE:
            p = ziel_dir / rel
            if p.exists():
                if p.is_dir():
                    shutil.rmtree(p)
                else:
                    p.unlink()
                entfernt.append(rel)
        if entfernt:
            _git(["add", "-A"], cwd=ziel_dir)
            _git(["commit", "-m", "Experiment Tag 08: Basis ohne Harness-Dateien (exp/nackt)"], cwd=ziel_dir, check=False)
        print(f"Branch `{branch}` bereit (OHNE CLAUDE.md, .claude/, .mcp.json & Hooks – rein auf diesem Experiment-Branch!).")
    elif variante == "harness":
        print(f"Branch `{branch}` bereit (MIT CLAUDE.md, .mcp.json, .claude/skills/ und Live-PreToolUse-Hook!).")
    else:
        print(f"Branch `{branch}` bereit (MIT vollem Harness + anschließendem Review durch Sub-Agent `code-pruefer`!).")
        print("Tipp für Setup C: Lass nach dem Bau in Claude Code ausdrücklich den Read-Only-Sub-Agenten `code-pruefer` deinen Diff prüfen!")

    print(f"Arbeitsverzeichnis: {ziel_dir}")
    print("Auftrag zum Kopieren: experiments/tag08_harness_vergleich/AUFTRAG.md")
    print("Danach auswerten mit: make exp-auswerten")
    return 0


def auswerten(basis: str = "HEAD") -> int:
    if not (REPO_ROOT / ".git").exists():
        print(json.dumps({"fehler": "Kein Git-Repository vorhanden."}, ensure_ascii=False))
        return 1

    branch = _git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    ref = basis
    if basis == "auto":
        # Vergleiche Arbeitsbaum + Commits seit Basis-Commit (bei exp/nackt ab Setup-Commit!)
        ref = "HEAD" if _git(["status", "--porcelain"]).stdout.strip() else "HEAD~1"

    res = _git(["diff", "--numstat", ref], check=False)
    daten = diff_numstat_auswerten(res.stdout)
    daten["branch"] = branch
    daten["vergleichs_basis"] = ref

    print("=== TAG 08 · HARNESS-EXPERIMENT AUSWERTUNG ===")
    print(f"Branch: {branch} (gegen {ref})")
    print(f"Geänderte Dateien: {daten['dateien_anzahl']} (+{daten['zeilen_hinzugefuegt']} / -{daten['zeilen_geloescht']} Zeilen)")
    print(f"Kurstests unangetastet: {'JA' if daten['kurstests_unangetastet'] else 'NEIN -> ' + ', '.join(daten['beruehrte_kurstests'])}")
    print("\nMarkdown-Zeile für SCOREBOARD_VORLAGE.md:")
    print(f"| `{branch}` | Kurstests ok: {'JA' if daten['kurstests_unangetastet'] else 'NEIN'} | `{daten['dateien_anzahl']} / +{daten['zeilen_hinzugefuegt']} / -{daten['zeilen_geloescht']}` |")
    return 0


def reset_auf_main() -> int:
    if not (REPO_ROOT / ".git").exists():
        print("Kein Git-Repository vorhanden.", file=sys.stderr)
        return 1
    _git(["checkout", "main"], check=False)
    print("Zurück auf `main`. Deine regulären Harness-Dateien (`CLAUDE.md`, `.claude/`, `.mcp.json`) sind vollständig aktiv.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowDesk Tag-08 Coding-Harness-Experiment Helfer")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_vor = sub.add_parser("vorbereiten")
    p_vor.add_argument("variante", choices=["nackt", "harness", "team"])
    p_vor.add_argument("--worktree", action="store_true")
    p_vor.add_argument("--trockenlauf", action="store_true")

    p_aus = sub.add_parser("auswerten")
    p_aus.add_argument("--basis", default="auto")

    sub.add_parser("reset")

    args = parser.parse_args()
    if args.cmd == "vorbereiten":
        return vorbereiten(args.variante, worktree=args.worktree, trockenlauf=args.trockenlauf)
    if args.cmd == "auswerten":
        return auswerten(args.basis)
    return reset_auf_main()


if __name__ == "__main__":
    sys.exit(main())
