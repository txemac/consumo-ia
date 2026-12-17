# Consumo IA

macOS menu bar app with two vertical bars, **Claude** and **ChatGPT / Codex**, that fill up with the share of your
plan's usage limit already used (the most used limit of each). Colors follow the % used: blue under 70 %, yellow from
70 % to 90 % and red over 90 %. A click opens a panel with one card per tool: every limit with its used and remaining
percentage and reset time, the tokens per day of the last 14 days, and the totals of today and the last 7 and 30 days.
The panel refreshes every time you open it (a spinner shows next to the update time) and every 5 minutes. A
right-click shows Refresh, Open at login and Quit. The interface is in Spanish.

It reads what both tools leave on this Mac, so it needs no API keys:

- Codex writes the plan limits into its session logs (`~/.codex/sessions`, `rate_limits`), so they update whenever you
  use Codex.
- Claude Code only gives them to its status line (`rate_limits.five_hour` and `seven_day`, for Pro, Max and Ultra
  plans, after the first response). `claude_statusline.py` is a status line that saves them to
  `~/.cache/ai-usage/claude_limits.json`, so they update whenever you use Claude Code.
- Tokens come from the session logs of both tools (`~/.claude/projects`, `~/.codex/sessions`).

Chats on claude.ai and chatgpt.com leave nothing on this Mac and neither company offers an API for subscription
usage, so they are not counted.

## Files

- `ConsumoIA.swift`: the app (status item, popover with a WKWebView).
- `panel.html`: the panel; the app calls its `render(data)` with the output of `ai_usage.py`.
- `ai_usage.py`: reads the logs and prints the summary as JSON (`python3 ai_usage.py --pretty` to read it yourself).
- `claude_statusline.py`: Claude Code status line that saves the Claude plan limits.
- `Info.plist`, `Makefile`: app bundle and build.

## Install

Needs the Xcode Command Line Tools (`swiftc`) and Python 3.10 or later.

1. Build the app, copy it to `~/Applications` and open it:

   ```bash
   make install
   ```

2. Enable the Claude status line in `~/.claude/settings.json`, with the path where you cloned this repository:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "python3 ~/projects/consumo-ia/claude_statusline.py"
     }
   }
   ```

   If you already have a status line, keep it and save the limits from it instead: the file format is in
   `claude_statusline.py`.

3. Right-click the icon and choose "Abrir al iniciar sesión". If macOS refuses it (the app is only ad-hoc signed),
   add it in System Settings > General > Login Items.

The app refreshes every 5 minutes and every time you open the panel. Parsed logs are cached in
`~/.cache/ai-usage/cache.json`; delete it to parse everything again.

Token totals include context-cache tokens (cache reads are most of Claude Code's tokens), so they are much bigger than
the text actually written.
