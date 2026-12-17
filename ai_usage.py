#!/usr/bin/env python3
"""Summarize local token usage of Claude Code and Codex as JSON.

Reads the session logs both tools write on this Mac (no API keys needed):

- Claude Code: ~/.claude/projects/**/*.jsonl (one usage block per API response).
- Codex: ~/.codex/sessions and ~/.codex/archived_sessions (token_usage_record events).

Parsed files are cached by size and modification time in ~/.cache/ai-usage, so only new or changed
logs are read again. Run it with --pretty to read the output yourself.
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HOME = Path.home()
CLAUDE_DIRS = [HOME / ".claude" / "projects"]
CODEX_DIRS = [HOME / ".codex" / "sessions", HOME / ".codex" / "archived_sessions"]
CACHE_FILE = HOME / ".cache" / "ai-usage" / "cache.json"
# Written by claude_statusline.py with the plan limits Claude Code reports to its status line.
CLAUDE_LIMITS_FILE = HOME / ".cache" / "ai-usage" / "claude_limits.json"
CACHE_VERSION = 2
FIELDS = ("input", "cache_write", "cache_read", "output")


def local_day(timestamp: str) -> str:
    """Convert an ISO UTC timestamp to the local calendar day.

    Args:
        timestamp: ISO 8601 timestamp, such as 2026-12-17T10:45:37.269Z.

    Returns:
        str: The local day as YYYY-MM-DD.
    """
    moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return moment.astimezone().date().isoformat()


def add(buckets: dict, key: str, counts: dict) -> None:
    """Add token counts to the bucket of one day and model.

    Args:
        buckets: Buckets keyed by "day|model".
        key: The "day|model" key.
        counts: Token counts by field.
    """
    bucket = buckets.setdefault(key, dict.fromkeys(FIELDS, 0) | {"requests": 0})
    for field in FIELDS:
        bucket[field] += counts.get(field, 0)
    bucket["requests"] += 1


def parse_claude_file(path: Path) -> dict:
    """Read the token usage of one Claude Code session log.

    Streaming writes the same response several times, so each response counts once (message id + request id).

    Args:
        path: The session's .jsonl file.

    Returns:
        dict: Buckets keyed by "day|model" with token counts and number of requests.
    """
    buckets: dict = {}
    seen: set = set()
    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            if '"usage"' not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = record.get("message")
            if not isinstance(message, dict) or not isinstance(message.get("usage"), dict):
                continue
            model = message.get("model") or "unknown"
            if model == "<synthetic>" or not record.get("timestamp"):
                continue
            response_key = (message.get("id"), record.get("requestId"))
            if response_key != (None, None):
                if response_key in seen:
                    continue
                seen.add(response_key)
            usage = message["usage"]
            add(buckets, f"{local_day(record['timestamp'])}|{model}", {
                "input": usage.get("input_tokens") or 0,
                "cache_write": usage.get("cache_creation_input_tokens") or 0,
                "cache_read": usage.get("cache_read_input_tokens") or 0,
                "output": usage.get("output_tokens") or 0,
            })
    return {"buckets": buckets}


def codex_counts(usage: dict) -> dict:
    """Map a Codex usage block to our fields (Codex input tokens include the cached ones).

    Args:
        usage: A Codex usage block.

    Returns:
        dict: Token counts by field.
    """
    cached = usage.get("cached_input_tokens") or 0
    return {
        "input": (usage.get("input_tokens") or 0) - cached,
        "cache_write": usage.get("cache_write_input_tokens") or 0,
        "cache_read": cached,
        "output": usage.get("output_tokens") or 0,
    }


def parse_codex_file(path: Path) -> dict:
    """Read the token usage and the latest plan limits of one Codex session log.

    Uses token_usage_record events (one per response). Older logs without them fall back to token_count events,
    counting a turn only when the session total grows.

    Args:
        path: The session's .jsonl file.

    Returns:
        dict: Buckets keyed by "day|model", plus the last rate limits seen and their timestamp.
    """
    records: dict = {}
    fallback: dict = {}
    rate_limits, rate_limits_at = None, None
    model, last_total = "unknown", None
    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            if not any(marker in line for marker in ("token_usage_record", "token_count", "turn_context")):
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = record.get("payload") or {}
            kind = record.get("type")
            timestamp = record.get("timestamp")
            if kind == "turn_context":
                model = payload.get("model") or model
            elif kind == "token_usage_record" and timestamp and isinstance(payload.get("usage"), dict):
                key = payload.get("response_id") or f"{timestamp}-{len(records)}"
                records[key] = (f"{local_day(timestamp)}|{model}", codex_counts(payload["usage"]))
            elif kind == "event_msg" and payload.get("type") == "token_count" and timestamp:
                limits = payload.get("rate_limits") or {}
                # Codex also reports limit groups without windows (such as "premium"); keep the ones with a window.
                if limits.get("primary") or limits.get("secondary"):
                    rate_limits, rate_limits_at = limits, timestamp
                info = payload.get("info") or {}
                total = (info.get("total_token_usage") or {}).get("total_tokens")
                if total is not None and total != last_total and info.get("last_token_usage"):
                    last_total = total
                    fallback[f"{timestamp}-{len(fallback)}"] = (
                        f"{local_day(timestamp)}|{model}", codex_counts(info["last_token_usage"]))
    buckets: dict = {}
    for key, counts in (records or fallback).values():
        add(buckets, key, counts)
    return {"buckets": buckets, "rate_limits": rate_limits, "rate_limits_at": rate_limits_at}


def scan(directories: list[Path], parser, cached: dict, fresh: dict) -> list[dict]:
    """Parse every log in some folders, reusing the cached result of unchanged files.

    Args:
        directories: Folders to search for .jsonl logs.
        parser: Function that parses one log.
        cached: Previous cache, keyed by path.
        fresh: New cache being built, keyed by path.

    Returns:
        list[dict]: The parsed result of every log.
    """
    results = []
    for directory in directories:
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.jsonl"):
            try:
                stat = path.stat()
            except OSError:
                continue
            signature = [stat.st_size, stat.st_mtime]
            entry = cached.get(str(path))
            if not entry or entry.get("signature") != signature:
                try:
                    entry = {"signature": signature, "data": parser(path)}
                except OSError:
                    continue
            fresh[str(path)] = entry
            results.append(entry["data"])
    return results


def summarize(results: list[dict], days: int) -> dict:
    """Total the usage of one tool by period, day and model.

    Args:
        results: Parsed logs of the tool.
        days: Number of days in the daily series.

    Returns:
        dict: Totals for today, the last 7 and 30 days, a daily series and the top models of the last 30 days.
    """
    by_day: dict = defaultdict(lambda: dict.fromkeys(FIELDS, 0) | {"requests": 0})
    by_model: dict = defaultdict(int)
    for result in results:
        for key, counts in result["buckets"].items():
            day, model = key.split("|", 1)
            for field in (*FIELDS, "requests"):
                by_day[day][field] += counts[field]
            if day >= (date.today() - timedelta(days=29)).isoformat():
                by_model[model] += sum(counts[field] for field in FIELDS)

    def period(length: int) -> dict:
        first = (date.today() - timedelta(days=length - 1)).isoformat()
        total = dict.fromkeys(FIELDS, 0) | {"requests": 0}
        for day, counts in by_day.items():
            if day >= first:
                for field in total:
                    total[field] += counts[field]
        total["total"] = sum(total[field] for field in FIELDS)
        return total

    series = []
    for offset in range(days - 1, -1, -1):
        day = (date.today() - timedelta(days=offset)).isoformat()
        counts = by_day.get(day, {})
        series.append({"day": day, "total": sum(counts.get(field, 0) for field in FIELDS),
                       "output": counts.get("output", 0)})
    models = sorted(by_model.items(), key=lambda item: item[1], reverse=True)[:3]
    return {
        "today": period(1),
        "week": period(7),
        "month": period(30),
        "series": series,
        "models": [{"model": model, "total": total} for model, total in models],
    }


def codex_limits(results: list[dict]) -> list[dict]:
    """Read the plan limits from the most recent Codex log that reports them.

    Args:
        results: Parsed Codex logs.

    Returns:
        list[dict]: One entry per limit window (used_percent, window_minutes, resets_at as epoch seconds and
        read_at), or an empty list when no log reports limits.
    """
    dated = [result for result in results if result.get("rate_limits_at")]
    if not dated:
        return []
    latest = max(dated, key=lambda result: result["rate_limits_at"])
    windows = (latest["rate_limits"].get(name) for name in ("primary", "secondary"))
    return [
        {"used_percent": window["used_percent"], "window_minutes": window.get("window_minutes"),
         "resets_at": window.get("resets_at"), "read_at": latest["rate_limits_at"]}
        for window in windows if window and window.get("used_percent") is not None
    ]


def claude_limits() -> list[dict]:
    """Read the Claude plan limits last saved by the status line script.

    Returns:
        list[dict]: One entry per limit window, or an empty list when the status line has not saved any.
    """
    try:
        return json.loads(CLAUDE_LIMITS_FILE.read_text())
    except (OSError, ValueError):
        return []


def main() -> None:
    """Print the usage summary of Claude Code and Codex as JSON."""
    parser = argparse.ArgumentParser(description="Local token usage of Claude Code and Codex.")
    parser.add_argument("--days", type=int, default=14, help="Days in the daily series (default 14).")
    parser.add_argument("--pretty", action="store_true", help="Indent the JSON output.")
    arguments = parser.parse_args()

    cached: dict = {}
    try:
        stored = json.loads(CACHE_FILE.read_text())
        if stored.get("version") == CACHE_VERSION:
            cached = stored["files"]
    except (OSError, ValueError, KeyError):
        pass

    fresh: dict = {}
    claude = scan(CLAUDE_DIRS, parse_claude_file, cached, fresh)
    codex = scan(CODEX_DIRS, parse_codex_file, cached, fresh)

    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = CACHE_FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps({"version": CACHE_VERSION, "files": fresh}))
        temporary.replace(CACHE_FILE)
    except OSError as exception:
        print(f"Could not write the cache: {exception}", file=sys.stderr)

    output = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "claude": summarize(claude, arguments.days) | {"sessions": len(claude), "limits": claude_limits()},
        "codex": summarize(codex, arguments.days) | {"sessions": len(codex),
                                                      "limits": codex_limits(codex)},
    }
    print(json.dumps(output, indent=2 if arguments.pretty else None))


if __name__ == "__main__":
    main()
