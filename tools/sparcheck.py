"""Kompakter 1-Sekunden-Ressourcen-Check für Codespaces, Claude Code & Azure Runtime (`make sparcheck`)."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


def _ordner_groesse_mb(pfad: Path) -> float:
    if not pfad.exists():
        return 0.0
    if pfad.is_file():
        return round(pfad.stat().st_size / (1024 * 1024), 2)
    gesamt = 0
    for root, dirs, files in os.walk(pfad):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            try:
                gesamt += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return round(gesamt / (1024 * 1024), 2)


def _env_lesen(env_pfad: Path) -> dict[str, str]:
    daten: dict[str, str] = {}
    if not env_pfad.exists():
        return daten
    for zeile in env_pfad.read_text(encoding="utf-8", errors="ignore").splitlines():
        z = zeile.strip()
        if not z or z.startswith("#") or "=" not in z:
            continue
        k, v = z.split("=", 1)
        daten[k.strip()] = v.strip().strip('"').strip("'")
    return daten


def _kosten_lesen(repo_root: Path) -> dict[str, Any]:
    kandidaten = [
        repo_root / "data" / "kosten.jsonl",
        repo_root / "kosten.jsonl",
        repo_root / "api-py" / "kosten.jsonl",
    ]
    aufrufe = 0
    tokens = 0
    usd = 0.0
    quelle = None
    for p in kandidaten:
        if p.exists():
            quelle = str(p.relative_to(repo_root))
            for zeile in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                z = zeile.strip()
                if not z:
                    continue
                try:
                    obj = json.loads(z)
                    aufrufe += 1
                    tokens += int(obj.get("total_tokens", 0) or (int(obj.get("input_tokens", 0)) + int(obj.get("output_tokens", 0))))
                    usd += float(obj.get("kosten_usd", 0.0) or 0.0)
                except Exception:
                    pass
            break
    return {"datei": quelle, "aufrufe": aufrufe, "tokens": tokens, "kosten_usd": round(usd, 6)}


def sparcheck_ausfuehren(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    env_daten = _env_lesen(repo_root / ".env")
    provider = os.environ.get("LLM_PROVIDER") or env_daten.get("LLM_PROVIDER") or "mock"
    budget_stopp = os.environ.get("LLM_BUDGET_STOPP") or env_daten.get("LLM_BUDGET_STOPP") or "1"

    claudeignore_ok = (repo_root / ".claudeignore").exists()
    usage_skill_ok = (repo_root / ".claude" / "skills" / "usage-disziplin" / "SKILL.md").exists()
    settings_pfad = repo_root / ".claude" / "settings.json"
    modell = "unbekannt"
    if settings_pfad.exists():
        try:
            modell = str(json.loads(settings_pfad.read_text(encoding="utf-8")).get("model", "unbekannt"))
        except Exception:
            pass

    grosse_ordner: dict[str, float] = {}
    for rel in ("api-ts/node_modules", "web/node_modules", "node_modules", "data", "api-py", "api-ts", "web"):
        p = repo_root / rel
        if p.exists():
            grosse_ordner[rel] = _ordner_groesse_mb(p)
    workspace_mb = _ordner_groesse_mb(repo_root)
    kosten_info = _kosten_lesen(repo_root)

    hinweise: list[str] = []
    if provider != "mock":
        hinweise.append("Achtung: LLM_PROVIDER steht auf 'azure' (kostenpflichtig). Nach dem Live-Test mit `make ki-mock` zurückschalten!")
    if not claudeignore_ok:
        hinweise.append("`.claudeignore` fehlt – große Ordner wie `node_modules/` könnten unnötig Claude-Kontext verbrauchen.")
    if not usage_skill_ok:
        hinweise.append("Skill `.claude/skills/usage-disziplin/SKILL.md` fehlt.")
    if modell != "sonnet":
        hinweise.append(f"Standardmodell in `.claude/settings.json` ist '{modell}' – fürs 5h-Kontingent wird 'sonnet' empfohlen.")
    if workspace_mb > 600:
        hinweise.append(f"Workspace belegt {workspace_mb:.0f} MB – prüfe alte Traces, Builds oder `docker system prune -f`.")
    if not hinweise:
        hinweise.append("Alles sparsam konfiguriert! Denk in Pause & um 16:15 an `Codespaces: Stop Current Codespace` und `/clear` nach Teilaufgaben.")

    return {
        "repo": repo_root.name,
        "workspace_mb": workspace_mb,
        "ordner_mb": grosse_ordner,
        "llm_provider": provider,
        "budget_stopp": budget_stopp,
        "kosten": kosten_info,
        "claude_modell": modell,
        "claudeignore_aktiv": claudeignore_ok,
        "usage_skill_aktiv": usage_skill_ok,
        "hinweise": hinweise,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ressourcen- & Kontingent-Check (Codespaces, Claude Pro & Azure Runtime)")
    parser.add_argument("--json", action="store_true", help="Ausgabe als JSON")
    args = parser.parse_args()

    res = sparcheck_ausfuehren()
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    print(f"=== Sparcheck ({res['repo']}) ===")
    print(f"1. Codespace Workspace:  {res['workspace_mb']:.1f} MB (ohne .git)")
    for k, v in sorted(res["ordner_mb"].items(), key=lambda kv: -kv[1])[:4]:
        print(f"   - {k:<22} {v:>7.1f} MB")
    print(f"2. Claude Code Setup:    model={res['claude_modell']} | .claudeignore={'OK' if res['claudeignore_aktiv'] else 'FEHLT'} | usage-skill={'OK' if res['usage_skill_aktiv'] else 'FEHLT'}")
    k = res["kosten"]
    print(f"3. App-Laufzeit-KI:      LLM_PROVIDER={res['llm_provider']} | BUDGET_STOPP={res['budget_stopp']} | Aufrufe={k['aufrufe']} | Tokens={k['tokens']} | USD={k['kosten_usd']:.6f}")
    print("Empfehlungen:")
    for h in res["hinweise"]:
        print(f"  - {h}")


if __name__ == "__main__":
    main()
