#!/usr/bin/env python3
"""Claude Code status line that also saves the plan's rate limits for the widget.

Claude Code sends the session data as JSON on stdin; for Pro, Max and Ultra subscribers it includes
rate_limits.five_hour and rate_limits.seven_day (used_percentage and resets_at), after the first API response.
This script saves them to ~/.cache/ai-usage/claude_limits.json and prints a short status line.

Enable it in ~/.claude/settings.json:
    "statusLine": {"type": "command", "command": "python3 ~/projects/consumo-ia/claude_statusline.py"}
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LIMITS_FILE = Path.home() / ".cache" / "ai-usage" / "claude_limits.json"
WINDOWS = {"five_hour": 300, "seven_day": 10080}


def main() -> None:
    """Save the rate limits from the status line input and print the status line."""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}

    limits = []
    for name, minutes in WINDOWS.items():
        window = (data.get("rate_limits") or {}).get(name) or {}
        if window.get("used_percentage") is not None:
            limits.append({"used_percent": window["used_percentage"], "window_minutes": minutes,
                           "resets_at": window.get("resets_at")})

    if limits:
        read_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            LIMITS_FILE.parent.mkdir(parents=True, exist_ok=True)
            temporary = LIMITS_FILE.with_suffix(".tmp")
            temporary.write_text(json.dumps([limit | {"read_at": read_at} for limit in limits]))
            temporary.replace(LIMITS_FILE)
        except OSError:
            pass

    model = (data.get("model") or {}).get("display_name") or ""
    usage = " · ".join(f"{'5h' if limit['window_minutes'] == 300 else '7d'} {round(limit['used_percent'])}%"
                       for limit in limits)
    print(" | ".join(part for part in (model, usage) if part))


if __name__ == "__main__":
    main()
