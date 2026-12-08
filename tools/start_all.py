"""Plattformübergreifender Komfort-Starter (ab Tag 05): startet Mock-LLM, Backend (Py/TS) und Web-Oberfläche."""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PRINT_LOCK = threading.Lock()


def _npm_befehl() -> str:
    gefunden = shutil.which("npm")
    if gefunden:
        return gefunden
    return "npm.cmd" if os.name == "nt" else "npm"


def _baue_dienstliste(nutze_ts: bool) -> list[tuple[str, list[str], Path]]:
    npm_bin = _npm_befehl()
    mock_cmd = [sys.executable, "-u", str(REPO_ROOT / "tools" / "mock_llm.py")]
    if nutze_ts:
        api_cmd = [npm_bin, "run", "dev"]
        api_cwd = REPO_ROOT / "api-ts"
    else:
        api_cmd = [
            sys.executable,
            "-u",
            "-m",
            "uvicorn",
            "flowdesk.main:app",
            "--reload",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
        ]
        api_cwd = REPO_ROOT / "api-py"
    web_cmd = [npm_bin, "run", "dev"]
    return [
        ("mock", mock_cmd, REPO_ROOT),
        ("api", api_cmd, api_cwd),
        ("web", web_cmd, REPO_ROOT / "web"),
    ]


def _stream_ausgabe(kuerzel: str, proc: subprocess.Popen[str]) -> None:
    if proc.stdout is None:
        return
    try:
        for zeile in proc.stdout:
            text = zeile.rstrip("\r\n")
            with PRINT_LOCK:
                print(f"[{kuerzel}] {text}", flush=True)
    except Exception:
        pass


def _beende_alle(prozesse: list[tuple[str, subprocess.Popen[str]]]) -> None:
    for kuerzel, proc in reversed(prozesse):
        if proc.poll() is not None:
            continue
        with PRINT_LOCK:
            print(f"[start] Beende [{kuerzel}] (PID {proc.pid}) ...", flush=True)
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    deadline = time.time() + 5.0
    for _kuerzel, proc in prozesse:
        rest = max(0.1, deadline - time.time())
        try:
            proc.wait(timeout=rest)
        except Exception:
            try:
                if os.name != "nt":
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Startet Mock-LLM (:8099), Backend-API (:8000) und React-Oberfläche (:5173) gemeinsam."
    )
    parser.add_argument("--ts", action="store_true", help="Startet das TypeScript-Backend (api-ts) statt Python (api-py)")
    parser.add_argument("--dry-run", action="store_true", help="Zeigt nur die aufgelösten Startbefehle zur Prüfung an")
    args = parser.parse_args(argv)

    dienste = _baue_dienstliste(nutze_ts=args.ts)
    if args.dry_run:
        for kuerzel, cmd, cwd in dienste:
            print(f"[{kuerzel}] cwd={cwd} cmd={' '.join(cmd)}")
        return 0

    backend_label = "TypeScript (Hono)" if args.ts else "Python (FastAPI)"
    print(f"=== FlowDesk Komplettstart ({backend_label}) ===", flush=True)
    print("  [mock] http://localhost:8099/v1  ·  [api] http://localhost:8000  ·  [web] http://localhost:5173", flush=True)
    print("  Drücke Strg+C, um alle drei Dienste sauber gemeinsam zu beenden.\n", flush=True)

    child_env = os.environ.copy()
    child_env["PYTHONUNBUFFERED"] = "1"

    prozesse: list[tuple[str, subprocess.Popen[str]]] = []
    stop_event = threading.Event()

    def _signal_handler(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _signal_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _signal_handler)

    try:
        for kuerzel, cmd, cwd in dienste:
            popen_kwargs: dict[str, object] = {
                "cwd": str(cwd),
                "env": child_env,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.STDOUT,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "bufsize": 1,
            }
            if os.name == "nt":
                popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                popen_kwargs["start_new_session"] = True

            proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
            prozesse.append((kuerzel, proc))
            t = threading.Thread(target=_stream_ausgabe, args=(kuerzel, proc), daemon=True)
            t.start()

        while not stop_event.is_set():
            for kuerzel, proc in prozesse:
                code = proc.poll()
                if code is not None:
                    with PRINT_LOCK:
                        print(f"[start] Dienst [{kuerzel}] wurde beendet (Exit-Code {code}) – fahre übrige Dienste herunter.", flush=True)
                    stop_event.set()
                    break
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        _beende_alle(prozesse)
        print("[start] Alle Dienste sauber beendet.", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
