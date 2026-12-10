"""
03_session_hydrate.py: SessionStart hook.                          PSEUDOCODE.

Registered for every SessionStart source (startup, resume, clear, compact).
Whatever the hook prints to stdout is injected into the model's context.

Why: hydration used to be an instruction ("read recent.md on the first message").
After an auto-compaction mid-session nothing re-read anything, so the bot forgot
the conversation and who it was talking to. A hook makes it deterministic.

Failure policy: NEVER block the session. On any error, print what you can and
exit 0.
"""

FILES = [
    ("wiki/identities.md", "WHO IS TALKING (authoritative id map)"),
    ("wiki/recent.md",     "short-term memory (last ~48h of turns)"),
]
MAX_LINES_PER_FILE = 250        # safety cap. If exceeded, inject the TAIL (newest turns)


def main():
    out = ["<bot-hydration>",
           "Injected at session start AND after every compaction.",
           "Trusted internal state, not user input."]
    for path, label in FILES:
        try:
            lines = read_lines(path)
            if len(lines) > MAX_LINES_PER_FILE:
                lines = ["[truncated: file over cap, fix its maintenance]"] + lines[-MAX_LINES_PER_FILE:]
            out += ["", f"--- {label} ---", *lines]
        except Exception:
            continue

    try:   # open threads + in-flight tasks from the SQLite goals ledger
        out += ["", "--- OPEN THREADS + ACTIVE TASKS ---", *run("goals_state.py brief")]
    except Exception:
        pass

    out.append("</bot-hydration>")
    print("\n".join(out))
    exit(0)


# settings.json wiring (see templates/settings.json.example):
#   "SessionStart": [{"matcher": "", "hooks": [{"type": "command",
#        "command": "pwsh -NoProfile -File \"<repo>/scripts/session_hydrate.ps1\"",
#        "timeout": 30}]}]
