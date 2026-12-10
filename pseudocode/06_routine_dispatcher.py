"""
06_routine_dispatcher.py: scheduled routines.                      PSEUDOCODE.

Task Scheduler fires this every 15 minutes. Every routine is one markdown file
in wiki/routines/, so the bot can create, pause or edit routines from a chat
("send me X every morning") without a restart.

Each routine runs in its OWN one-shot `claude -p` process. A routine that crashes
or hangs can never take down the live bot.
"""

ROUTINE_FILE_EXAMPLE = """
---
name: morning-digest
schedule: daily 06:00          # daily HH:MM | weekly <Day> HH:MM | once YYYY-MM-DD HH:MM
target_chat: <chat_id>
status: active                 # active | paused | done
effort: high                   # per-routine reasoning depth
output_kind: document          # text | document | text_then_document
caption: Morning paper · {{TODAY}}
chrome: false                  # true = may drive the logged-in browser
verify: false                  # true = fact-check the output before sending
sla_window_minutes: 90         # deliver-by window, also caps runtime
pre_message: ☕ brewing the paper | 📰 one sec   # random pick, sent before long runs
---
<prompt body: what to research, how to format, where to write files>
"""

ONE_SHOT_CONTRACT = """
Execution contract: you are a one-shot `claude -p` session. When you end your turn
this process EXITS and every background task you started is killed. Never run long
jobs in the background and then "stand by". Run them in the foreground, or poll
until they finish.
"""   # added after two nightly podcast jobs died exactly this way


def main(force=False, only=None, dry_run=False):
    if lock_is_held_and_fresh("run_routines.lock", max_age_min=30):
        exit(0)                                 # a long routine is still running
    take_lock()
    try:
        state = load_json("routines_state.json")     # last success per routine
        for path in glob("wiki/routines/*.md"):
            r = parse_frontmatter(path)               # strips BOM: a BOM once broke it silently
            if only and r.name != only:
                continue
            if not (force or is_due(r, state, now())):
                log(f"Skip {r.name}: not due")        # this log's mtime = dispatcher heartbeat
                continue
            run_routine(r, state, dry_run)
    finally:
        release_lock()


def is_due(r, state, now):
    if r.status != "active" or not within(r.start_date, r.end_date, now):
        return False
    slot = scheduled_time_today(r.schedule, now)      # None if not today (weekly/once)
    # The due window MUST be >= dispatcher cadence + margin. Otherwise a tick that
    # lands just past the window misses the routine for the whole day.
    return slot and slot <= now <= slot + DUE_WINDOW and not state.ran_since(r.name, slot)


def run_routine(r, state, dry_run):
    prompt = render(r.body, TODAY=today()) + ONE_SHOT_CONTRACT

    args = ["--print", "--add-dir", SANDBOX, "--add-dir", REPO,
            "--effort", r.effort or "medium",
            "--permission-mode", "bypassPermissions",
            "--output-format", "json"]                # cost + turns for the run ledger
    if r.chrome:
        chrome_preflight()                            # make sure Chrome + extension are up
        args.append("--chrome")
        prompt += CHROME_SELF_CHECK                   # verify it's THIS machine's browser
        prompt += CLOSE_EVERY_TAB_YOU_OPENED

    if r.pre_message:
        send_telegram(r.target_chat, random.choice(r.pre_message.split("|")))

    env = copy(os.environ)
    env["TELEGRAM_BOT_TOKEN"] = ""   # IMPORTANT: otherwise the child loads the Telegram
                                     # plugin, whose stale-poller cleanup kills the LIVE bot
    result = run("claude", args, input=prompt, cwd=SANDBOX, env=env,
                 timeout=minutes(r.sla_window_minutes or 60) + minutes(30),
                 on_timeout=tree_kill)
    text = json.loads(result.stdout)["result"]

    if r.verify and r.output_kind == "text":
        v = run("verify_output.py check", text=text, context=r.verify_context)   # see 07
        if v.verdict == "block":
            send_telegram(OWNER_DM, f"⚠️ {r.name} blocked by fact-check")
            return record_run(r, ok=False)
        if v.verdict == "fix":
            text = v.corrected_text

    if dry_run:
        return log(f"[DryRun] would send {len(text)} chars")

    deliver(r, text)                 # text / sendDocument / text-then-document, with
                                     # parse_mode fallback to plain text on parse errors
    state.mark_success(r.name, now())        # written only AFTER a successful send
    if r.schedule.startswith("once"):
        set_frontmatter(r.path, status="done")
    record_run(r, ok=True, cost=result.total_cost_usd, turns=result.num_turns)


# Routine children deny EVERY Gmail / Calendar write tool and ScheduleWakeup:
# routines read fully untrusted feeds, so they get no write tools at all.
