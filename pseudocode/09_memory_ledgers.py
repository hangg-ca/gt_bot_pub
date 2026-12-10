"""
09_memory_ledgers.py: deterministic memory bookkeeping.            PSEUDOCODE.

Lesson: when the model does bookkeeping freehand, it gets creative. It deletes
fresh turns to hit a line target, lets open threads rot as prose bullets for
months, and answers "what's the progress?" from vibes. So everything that must
be EXACT moved into small scripts with fixed rules and atomic writes. The model
keeps the judgment calls: what's durable, is it worth a nudge, what to say.

Three pieces:
  turn_log.py     one call per turn -> recent.md (+ chat page + audit log)
  goals_state.py  SQLite ledger of open threads + in-flight tasks
  provenance.py   every fact about a person says where it came from
"""

# ---------------------------------------------------------------- turn_log.py

KEEP_MIN, MAX_AGE_H, WARN_LINES = 15, 48, 80

def turn_log(chat, user, recent, long=None, pages=None):
    old = read("wiki/recent.md")
    turns = parse_turn_section(old) + [f"- {now_iso()} | chat {chat} | {recent}"]
    # Prune old turns, but ALWAYS keep the newest 15. A quiet chat must not
    # wake up to an empty memory.
    turns = [t for i, t in enumerate(turns)
             if age_hours(t) <= MAX_AGE_H or i >= len(turns) - KEEP_MIN]
    atomic_write("wiki/recent.md", rebuild(old, turns), old=old, must_contain="## Turn log")

    if long:                                         # durable turns only
        append_under_heading(f"wiki/chats/{chat}.md", "## Log", f"- {now()} user={user}: {long}")
        append("wiki/log.md", f"{now()} chat {chat}: {long} [{pages}]")


def atomic_write(path, text, old, must_contain):
    # Guard rails from a real incident: a bad edit once truncated recent.md to empty.
    if must_contain not in text:
        refuse("missing header")
    if old and len(text) < 0.5 * len(old):
        refuse("would shrink >50%")
    write(path + ".tmp", text)
    os.replace(path + ".tmp", path)


# ---------------------------------------------------------------- goals_state.py

GOAL = dict(
    title=str,
    owner="owner | family | household | bot",
    waiting="user | bot | external | none",       # who must act next
    proactivity="pull | normal | high",           # pull: never nudge, wait for them
                                                  # normal: <= 1 nudge / 7 days, only if news
                                                  # high: daily, deadline reminders
    kind="followup | goal | promise",             # promise = the bot committed to something
    next_check="YYYY-MM-DD",
    due="YYYY-MM-DD [HH:MM] | None",
)
TASK = dict(title=str, chat=str, status="queued | running | paused | done | failed",
            eta=str, notes=list)

# CLI used by the chief after each reply and by routines:
#   add / note / done / drop / find / list
#   due    -> items to look at today, each with nudge_ok + why (rules live HERE, not in the prompt)
#   sweep  -> reschedule 'pull' and third-party items nobody may be nudged about
#   brief  -> compact view injected by the SessionStart hook
#   task start / update / done / fail, and `status` (answers "进度?" from data)

def due(today):
    for g in open_goals():
        if g.next_check <= today or due_within(g, hours=48) or (g.kind == "promise" and overdue(g)):
            yield g, nudge_policy(g, today)

def nudge_policy(g, today):
    if g.proactivity == "pull":
        return False, "pull: wait for them to bring it up"
    if g.proactivity == "normal" and days_since(g.last_nudged) < 7:
        return False, "cooldown"
    return True, "deadline" if g.due else "new info / decision needed"


# ---------------------------------------------------------------- provenance.py

TAGS = ["[said:<who> <date>]",       # the person told us
        "[src:<source> <date>]",     # website, document, email sender
        "[verified:<source> <date>]",  # the bot checked it just now
        "[inferred <date>]"]         # the bot's own reading: say it as an inference later

def provenance_post_tool_use_hook(event):
    # After a Write/Edit to people/, projects/ or chats/ pages, list the ADDED fact
    # lines that have no tag and feed them back, so the model tags them right away.
    added = diff_added_lines(event)
    missing = [l for l in added if is_fact_line(l) and not has_tag(l)]
    if missing:
        feedback_to_model("Add a provenance tag to:\n" + "\n".join(missing))
