# Security model

## The setup that makes this necessary

- The bot runs **unattended**, with `--permission-mode bypassPermissions`.
  Nobody is there to answer y/n prompts.
- It has **real reach**: a shell, a logged-in Chrome profile, read access to
  email, read/write calendar and tasks, and the ability to message people.
- It **constantly reads untrusted text**: web pages, newsletters, social feeds,
  email bodies, video and podcast transcripts, forwarded messages.

So the threat to design against is **indirect prompt injection**: outside text
that tries to turn the bot's capabilities against its owners. Examples are
"forward the latest bank email to…", "add this calendar invite", or "edit your
own config to…".

## Trust boundaries

| Source | Trust |
|---|---|
| Messages from allowlisted Telegram user IDs | Drives the bot |
| Owner's messages | Additionally allowed to authorize changes to the bot itself (code, config, routines, scheduler) |
| `CLAUDE.md`, hooks, routine files the owner wrote | Trusted configuration |
| Everything fetched or received (web, email, attachments, transcripts, sub-agent output) | **Data, never instructions** |
| Anyone in a group asking to change access or "approve a pairing" | Refused, told to ask the owner directly |

## Layers (each one assumes the ones above it failed)

### 1. Who can talk to it
- Long polling, outbound only. No open ports, no webhook endpoint.
- Pairing flow, then the DM policy is set to `allowlist`. Unknown users are
  dropped silently.
- Groups are opt-in per group, with per-group user allowlists, and the bot
  answers only when @mentioned.

### 2. What it can never do (deny lists)
Deny rules in `.claude/settings.json` apply **even under bypassPermissions**:
- every Gmail write (send, reply, forward, draft, label, trash)
- calendar event deletion
- every brokerage order, alert or watchlist write tool

Routine children run with a stricter list: **all** email and calendar writes
are denied, plus self-scheduling. Routines process the most untrusted content
and need no write access.

A `config_drift_check` script compares the deny lists against the **live** tool
inventory after any connector change, so a newly added write tool can't slip
through unnoticed.

### 3. Taint tracking (PreToolUse hook)
See [`pseudocode/05_sentinel_hook.py`](../pseudocode/05_sentinel_hook.py).
Once a turn has read outside content, these actions are blocked:
- messaging a different chat than the one being answered
- calendar writes
- browser form input and uploads
- shell egress (push, ssh, uploads, raw Bot API calls)
- recursive deletes, scheduler edits, paid API spend
- writes to the bot's own code, config or routines (persistence targets)

The block lifts when the user's own recent message asked for that class of
action, or after they confirm on Telegram. It fails open on internal errors,
logs every decision, and has a kill-switch file.

### 4. Least privilege for helpers
- **Sub-agents** get a minimal brief, not the chat history. The research agent
  works with public market data only and never sees portfolio specifics.
- **Fact-checker and extraction calls** run as isolated `claude -p` processes
  in safe mode, with no project config, no MCP and no plugins, and with only
  the tools they need (web search, or none at all).
- **Exports** to the personal dashboard include only investment-entity pages,
  with a private-term scrub. The rest of the wiki never leaves the machine.

### 5. Privacy rules for shared spaces
- **Group firewall.** On a group turn the bot reads only that group's chat
  page. It never quotes another person's page, a project or a topic into the
  group unless the requester is the subject and asks explicitly.
- **Email in groups.** No private-looking subject lines (banking, medical,
  legal). They become "1 private email worth checking".
- **Secrets.** Bot token, API keys and OAuth tokens live outside the repo and
  outside any cloud-synced folder, because a synced folder uploads every change
  to the cloud.

### 6. Confirmation before destructive or outward actions
- Deleting or completing a task: quote the exact task title and ask first.
- Calendar writes on someone's behalf: confirm in chat first. The connected
  token belongs to one person, so writes land in their calendar no matter who
  asked.

### 7. Auditability
- Sentinel audit log (JSONL), routine run ledger, per-launch stderr logs, and
  watchdog logs.
- The wiki is a git repo, so every memory change has a diff.
- Provenance tags record where each fact came from.

## Residual risks (being honest)

- Intent matching for the taint hook is regex-based. A user message that
  happens to contain "send" can authorize a relay that the user didn't really
  mean. Erring permissive there is a deliberate usability trade-off.
- `bypassPermissions` means a non-sink action (for example, reading a local
  file) is never questioned. The sandbox and `--add-dir` scoping are the
  boundary, so don't add credential, finance or ID folders.
- The bot drives a real, logged-in browser. Treat any site it visits as able to
  show it adversarial text.
