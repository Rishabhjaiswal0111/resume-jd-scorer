#!/usr/bin/env python3
"""Answer manual-mode LLM prompts automatically with Claude Code (`claude -p`).

In manual mode (LLM_DEFAULT_MODEL=manual/...) the API writes each prompt to
backend/var/manual_llm/<hash>.request.md and waits for <hash>.response.json. This watches
that folder and answers each waiting prompt with headless Claude Code: the request's own
system prompt, no tools, and the request's JSON schema enforced by `--json-schema`.
It runs on your Claude Code sign-in; ANTHROPIC_API_KEY is removed from its environment.

    scripts/llm_answerer.py start     run in the background (pid in var/run/answerer.pid)
    scripts/llm_answerer.py stop
    scripts/llm_answerer.py status    running or not, and recent answers
    scripts/llm_answerer.py run       in the foreground (Ctrl+C to stop)
    scripts/llm_answerer.py once [--dir DIR]   answer what is waiting now, then exit (testing)

Settings (.env): MANUAL_ANSWER_MODEL (default sonnet), LLM_EFFORT (default medium).
Every answer is logged with its duration to var/logs/llm-answerer.jsonl.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "backend/var/manual_llm"
PID = ROOT / "var/run/answerer.pid"
LOG = ROOT / "var/logs/llm-answerer.log"
JSONL = ROOT / "var/logs/llm-answerer.jsonl"
WORKERS = 3  # the API asks for up to 3 at once (WORKER_CONCURRENCY)
TIMEOUT = 300  # seconds per prompt
RETRY_AFTER = 120  # seconds before a failed prompt is tried again

_failed: dict[str, float] = {}
_busy: set[str] = set()
_lock = threading.Lock()


def env_setting(name: str, default: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith(f"{name}="):
                value = line.split("=", 1)[1].split("#", 1)[0].strip()
                if value:
                    return value
    return default


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def parse_request(text: str) -> tuple[str, str, str, dict]:
    """-> (purpose, system, user, schema) from a <hash>.request.md."""
    purpose = text.splitlines()[0].lstrip("# ").strip()
    m = re.search(r"^## system\n(.*?)^## user\n(.*?)^## answer format\n(.*)\Z", text, re.S | re.M)
    if not m:
        raise ValueError("request is missing its system / user / answer format sections")
    system, user, fmt = m.group(1).strip(), m.group(2).strip(), m.group(3)
    s = re.search(r"```json\n(.*?)\n```", fmt, re.S)
    if not s:
        raise ValueError("request has no JSON schema")
    return purpose, system, user, json.loads(s.group(1))


def pending(folder: Path) -> list[Path]:
    out = []
    for req in sorted(folder.glob("*.request.md"), key=lambda p: p.stat().st_mtime):
        h = req.name.removesuffix(".request.md")
        if (folder / f"{h}.response.json").exists():
            continue
        if time.time() - _failed.get(h, 0) < RETRY_AFTER:
            continue
        out.append(req)
    return out


def answer(req: Path) -> None:
    h = req.name.removesuffix(".request.md")
    started = time.monotonic()
    model = env_setting("MANUAL_ANSWER_MODEL", "sonnet")
    effort = env_setting("LLM_EFFORT", "medium")
    record = {"at": datetime.now().isoformat(timespec="seconds"), "hash": h, "model": model}
    try:
        purpose, system, user, schema = parse_request(req.read_text())
        record["purpose"] = purpose
        log(f"answering  {purpose}  {h[:12]}")
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        cwd = Path(tempfile.gettempdir()) / "jd-scorer-answerer"  # no project CLAUDE.md
        cwd.mkdir(exist_ok=True)
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [  # noqa: S607 - claude is found on PATH like in a terminal
                "claude",
                "-p",
                "--tools",
                "",
                "--no-session-persistence",
                "--output-format",
                "json",
                "--model",
                model,
                "--effort",
                effort,
                "--system-prompt",
                system,
                "--json-schema",
                json.dumps(schema),
            ],
            input=user,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            env=env,
            cwd=cwd,
        )
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            tail = (proc.stderr or proc.stdout)[-400:]
            raise RuntimeError(f"claude exited {proc.returncode}: {tail}") from None
        if result.get("is_error") or "structured_output" not in result:
            raise RuntimeError(f"claude returned no answer: {str(result.get('result'))[-400:]}")
        tmp = req.with_name(f"{h}.response.json.tmp")
        tmp.write_text(json.dumps(result["structured_output"], ensure_ascii=False, indent=1))
        os.replace(tmp, req.with_name(f"{h}.response.json"))  # appears complete, never half-written
        record.update(
            ok=True,
            seconds=round(time.monotonic() - started, 1),
            cost_usd=result.get("total_cost_usd"),
        )
        log(f"answered   {purpose}  {h[:12]}  in {record['seconds']}s")
    except Exception as exc:  # log and retry later; never crash the loop
        _failed[h] = time.time()
        record.update(ok=False, seconds=round(time.monotonic() - started, 1), error=str(exc)[:500])
        what = record.get("purpose", "?")
        log(f"FAILED     {what}  {h[:12]}: {str(exc)[:300]}  (retry in {RETRY_AFTER}s)")
    finally:
        with _lock:
            _busy.discard(h)
        JSONL.parent.mkdir(parents=True, exist_ok=True)
        with JSONL.open("a") as f:
            f.write(json.dumps(record) + "\n")


def loop(folder: Path, once: bool = False) -> None:
    if not shutil.which("claude"):
        log("FAILED     claude (Claude Code) is not installed or not on PATH")
        sys.exit(1)
    folder.mkdir(parents=True, exist_ok=True)
    log(f"watching {folder} (model {env_setting('MANUAL_ANSWER_MODEL', 'sonnet')})")
    with ThreadPoolExecutor(WORKERS) as pool:
        while True:
            for req in pending(folder):
                h = req.name.removesuffix(".request.md")
                with _lock:
                    if h in _busy or len(_busy) >= WORKERS:
                        continue
                    _busy.add(h)
                pool.submit(answer, req)
            if once:
                break
            time.sleep(1)


def running_pid() -> int | None:
    try:
        pid = int(PID.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "run":
        loop(DIR)
    elif cmd == "once":
        folder = Path(sys.argv[sys.argv.index("--dir") + 1]) if "--dir" in sys.argv else DIR
        loop(folder, once=True)
    elif cmd == "start":
        if running_pid():
            print(f"already running (pid {running_pid()})")
            return
        PID.parent.mkdir(parents=True, exist_ok=True)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        out = open(LOG, "a")  # noqa: SIM115 - handed to the child
        # log() already writes to the log file; only a crash's traceback (stderr) goes there too.
        p = subprocess.Popen(  # noqa: S603 - this same script
            [sys.executable, __file__, "run"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=out,
            start_new_session=True,
            cwd=ROOT,
        )
        PID.write_text(str(p.pid))
        print(f"started (pid {p.pid}, log {LOG.relative_to(ROOT)})")
    elif cmd == "stop":
        pid = running_pid()
        if pid:
            os.killpg(pid, signal.SIGTERM)
            print("stopped answerer")
        PID.unlink(missing_ok=True)
    elif cmd == "status":
        pid = running_pid()
        print(f"answerer: {f'running (pid {pid})' if pid else 'not running'}")
        if JSONL.exists():
            for line in JSONL.read_text().splitlines()[-5:]:
                r = json.loads(line)
                state = "ok" if r.get("ok") else "FAILED"
                print(f"  {r['at']}  {r.get('purpose', '?'):<26} {state}  {r.get('seconds')}s")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
