"""
08_watchdogs.py: the outer survival layers.                        PSEUDOCODE.

The supervisor (01) restarts a crashed bot within seconds. These catch what the
supervisor cannot see:

  A. bot watchdog      hourly   process alive but plugin transport broken; launcher dead or wedged
  B. routine watchdog  hourly   dispatcher dead; a routine missed its deliver-by window
  C. daily restart     03:52    fresh MCP connections before the morning routines
  D. boot alert        startup  PC rebooted unattended and the bot can't start until someone logs in
"""

# ---------------------------------------------------------------- A. bot watchdog

def bot_watchdog():
    if exists("tmp/bot_disabled"):              # manual off switch
        return

    signals = {
        "plugin_pid_alive": process_alive(read("~/.claude/channels/telegram/bot.pid")),
        "queue_draining":   not telegram_getWebhookInfo().pending_stuck_across_checks(),
        # The nasty one: the plugin keeps polling Telegram (so the queue drains, the
        # PID is alive), but it can't hand messages to Claude. Messages vanish. It
        # leaves one recognizable line in claude's stderr. Tail for it.
        "transport_ok":     "failed to deliver inbound to Claude" not in tail(STDERR_LOG, minutes=10),
    }
    healthy = all(signals.values())
    if healthy:
        return state.clear_unhealthy()
    if not state.unhealthy_last_run():          # need TWO consecutive bad checks
        return state.mark_unhealthy(signals)

    bot = find_process("claude.exe", cmdline_like="*--channels*plugin:telegram*")
    launcher = find_process("cmd.exe", cmdline_like="*launch.bat*")

    if bot:
        tree_kill(bot)                          # supervisor relaunches the whole stack
    elif launcher and not launcher_is_zombie(launcher):
        pass                                    # mid-backoff, it will retry by itself
    else:
        if launcher:
            tree_kill(launcher)                 # childless > 4 min, or gave up
        if not launched_within(minutes=10):     # throttle fresh launches
            start("launch.bat")
    alert_owner_dm(f"watchdog restarted bot: {signals}")


# ---------------------------------------------------------------- B. routine SLA watchdog

def routine_watchdog():
    # The dispatcher logs "Skip X: not due" for every routine on every tick, so the
    # log's mtime is a reliable liveness heartbeat.
    if minutes_since(mtime("tmp/routines.log")) > 2 * DISPATCH_CADENCE + MARGIN:
        alert_once("dispatcher_stale", today())

    for r in active_daily_routines():
        deadline = r.scheduled_today + minutes(r.sla_window_minutes or 90)
        if now() > deadline and not state.succeeded_today(r.name):
            alert_once("sla_miss", r.name, today())     # deduped per (kind, routine, date)

    # Born from two silent misses: a PDF built fine but the send threw, and a BOM
    # broke frontmatter parsing. Both times the family noticed before the bot did.


# ---------------------------------------------------------------- C. daily restart

def daily_restart():
    write_file("tmp/planned_restart", now())    # supervisor: "not a crash, don't count it"
    tree_kill(find_bot())                       # supervisor relaunches in ~5 s
    # Scheduled off the watchdog's tick second. A same-second collision once caused a crash.


# ---------------------------------------------------------------- D. boot alert

def boot_alert():                               # runs AtStartup, before any login (S4U task)
    sleep(minutes(10))
    if not find_bot():
        send_telegram(OWNER_DM, "PC rebooted and nobody is logged in. Bot is down until login.")
    # The bot needs an interactive session (browser, GPU), so it can't fully
    # self-start pre-login. This turns a silent outage into a ping.
