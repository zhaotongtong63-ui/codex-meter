"""Read-only quota and aggregate usage through Codex App Server over stdio.

Protocol: https://learn.chatgpt.com/docs/app-server
Only the two account read requests are made after the initial handshake.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time


def _executable() -> Path | None:
    """Prefer a native executable over npm's shell shim for clean cancellation."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            package = Path(appdata) / "npm/node_modules/@openai/codex"
            for root in (package / "node_modules/@openai", package.parent):
                for exe in root.glob("codex-win32-*/vendor/*-pc-windows-msvc/bin/codex.exe"):
                    if exe.is_file():
                        return exe
            for exe in package.glob("vendor/*-pc-windows-msvc/codex.exe"):
                if exe.is_file():
                    return exe
    path = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if path and Path(path).is_absolute():
        return Path(path)
    return None


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _counter(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _read_limits(result: dict, out: dict) -> None:
    buckets = _object(result.get("rateLimitsByLimitId"))
    bucket = _object(buckets.get("codex")) or _object(result.get("rateLimits"))
    if bucket.get("limitId") not in (None, "codex"):
        return
    plan = bucket.get("planType")
    if isinstance(plan, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", plan):
        out["plan"] = plan
    for key in ("primary", "secondary"):
        item = _object(bucket.get(key))
        minutes = _counter(item.get("windowDurationMins"))
        used = item.get("usedPercent")
        if not minutes or type(used) not in (int, float) or not 0 <= used <= 100:
            continue
        out["windows"].append({
            "minutes": minutes, "used": float(used),
            "reset": _counter(item.get("resetsAt")) or None,
        })


def _read_usage(result: dict, out: dict) -> None:
    out["lifetime"] = _counter(_object(result.get("summary")).get("lifetimeTokens"))
    rows = result.get("dailyUsageBuckets")
    if not isinstance(rows, list):
        return
    days = {}
    for row in rows:
        day = _object(row).get("startDate")
        amount = _counter(_object(row).get("tokens"))
        if not isinstance(day, str) or amount is None:
            continue
        try:
            days[dt.date.fromisoformat(day).isoformat()] = amount
        except ValueError:
            continue
    out["daily"] = [{"day": d, "tokens": days[d]} for d in sorted(days)]


def _query(proc: subprocess.Popen, out: dict, include_usage: bool, include_limits: bool) -> None:
    def send(message: dict) -> None:
        proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        proc.stdin.flush()

    send({"method": "initialize", "id": 0, "params": {"clientInfo": {
        "name": "codex_usage_local", "title": "Local Codex Usage", "version": "1.0.0"
    }}})
    pending = {0}
    for line in proc.stdout:
        try:
            message = _object(json.loads(line))
        except (ValueError, UnicodeError):
            continue
        ident = message.get("id")
        if type(ident) is not int or ident not in pending or "method" in message:
            continue
        pending.remove(ident)
        result = _object(message.get("result"))
        if ident == 0:
            if "error" in message or "result" not in message:
                break
            send({"method": "initialized", "params": {}})
            if include_limits:
                send({"method": "account/rateLimits/read", "id": 6})
                pending.add(6)
            if include_usage:
                send({"method": "account/usage/read", "id": 7})
                pending.add(7)
        elif ident == 6:
            _read_limits(result, out)
            out["timestamp"] = int(time.time())
        elif ident == 7:
            _read_usage(result, out)
        if not pending:
            break


def fetch(include_usage: bool = True, timeout: float = 20, *, include_limits: bool = True) -> dict:
    """Return only public metric fields. Empty values never imply zero usage.

    Use include_usage=False for frequent checks. Retain the previous daily
    summary separately in that case. Use include_limits=False for history
    alone. These calls are independent. Account history can lag the local log.
    """
    out = dict(ok=False, timestamp=int(time.time()), windows=[], plan=None,
               lifetime=None, daily=[], error=None)
    expired = threading.Event()
    if not include_usage and not include_limits:
        out["error"] = "未选择查询项目"
        return out
    try:
        exe = _executable()
        if not exe:
            out["error"] = "未找到 Codex CLI"
            return out
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout")
        # Only this isolated CLI instance is ever signalled. No shell, no
        # WebSocket port, no extra transcript, and no access to auth files.
        with subprocess.Popen(
            [str(exe), "app-server", "--stdio"], cwd=Path.home(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            def stop() -> None:
                expired.set()
                try:
                    proc.kill()
                except OSError:
                    pass

            timer = threading.Timer(timeout, stop)
            timer.daemon = True
            timer.start()
            try:
                _query(proc, out, include_usage, include_limits)
            finally:
                try:
                    proc.stdin.close()
                    proc.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    proc.kill()
                finally:
                    timer.cancel()
                    timer.join()
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
        pass
    if not out["windows"]:
        out["timestamp"] = int(time.time())
    out["ok"] = bool(out["windows"] or out["lifetime"] is not None or out["daily"])
    if include_limits and not out["windows"]:
        out["error"] = "官方额度查询超时" if expired.is_set() else "未获取到官方额度，请检查 Codex 登录与网络"
    elif not out["ok"]:
        out["error"] = "官方用量查询超时" if expired.is_set() else "未获取到官方用量"
    return out
