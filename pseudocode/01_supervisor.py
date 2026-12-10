"""
01_supervisor.py: keep the chief Claude session alive.            PSEUDOCODE, not runnable.

The real thing is a PowerShell script started by a thin launch.bat at logon.
It is PowerShell (not a .bat loop) on purpose: cmd.exe re-reads a .bat from disk
line by line, and a force-killed TUI once left the console in raw VT mode. cmd
then ran half-lines as commands, wedged the restart loop and caused a multi-day
outage. PowerShell parses the whole script up front, so a trashed console can't
corrupt its control flow.
"""

CLAUDE_CMD = [
    "claude",
    "--channels", "plugin:telegram@claude-plugins-official",   # Telegram in/out
    "--add-dir", SANDBOX,             # wiki + ledgers + tmp live outside the repo
    "--add-dir", EXTRA_READ_DIRS,     # per-need read folders (never creds/finance/ID)
    "--permission-mode", "bypassPermissions",   # unattended: nobody answers y/n prompts
    "--effort", "xhigh",
    "--chrome",                       # drive the real, logged-in Chrome profile
]
ENV["CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"] = "1"   # load sandbox CLAUDE.md too


def main():
    # Only one launcher at a time. A second launcher would spawn a competing
    # bot that fights the plugin's single-poller lock.
    if not acquire_global_mutex("gt_bot_launcher"):
        exit(0)

    assert exists(SANDBOX / "wiki"), "run setup first"
    restart_streak = 0

    while True:
        rotate(STDERR_LOG)           # the watchdog must only see THIS run's errors
        reap_orphan_plugin_processes()   # only when no live bot exists
        if restart_streak:
            reset_console()          # leave alt-screen, show cursor, etc.

        started = now()
        exit_code = run(CLAUDE_CMD, stderr_append=STDERR_LOG)   # blocks for hours/days
        ran_minutes = minutes_since(started)

        if exit_code == 0:           # user typed /exit: a deliberate stop
            break

        reset_console()
        reap_orphan_plugin_processes()

        # The daily preventive restart is not a crash. It drops a fresh sentinel
        # file just before it kills the bot.
        if planned_restart_sentinel_is_fresh(max_age_min=5):
            consume_sentinel()
            restart_streak = 0
            sleep(5)
            continue

        # The cap is for CRASH LOOPS, not lifetime restarts. A long healthy run
        # starts a new streak. (Without this, ordinary kills marched a healthy bot
        # into the give-up cap over ~10 days.)
        if ran_minutes > 10:
            restart_streak = 0
        restart_streak += 1

        if restart_streak >= 10:
            write_file(GAVE_UP_SENTINEL, now())   # watchdog sees this and respawns later
            break

        sleep(5 if restart_streak < 3 else 30)


# Detection contract (shared with the watchdogs and the daily restart):
#   launcher = cmd.exe whose command line contains "launch.bat"
#   bot      = claude.exe whose command line contains "--channels ... plugin:telegram"
# Keep these strings stable, or the watchdogs go blind.
