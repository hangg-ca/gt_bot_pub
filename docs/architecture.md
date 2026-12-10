# Architecture

## Design goals

1. **One brain, many doors.** A single chief-of-staff session owns context, tone
   and memory. Specialists (sub-agents, scripts, routines) do narrow work and
   hand results back to it.
2. **Memory outlives sessions.** Anything worth knowing next week goes into
   files (the wiki, SQLite), never only into the model's context.
3. **Code guarantees, prompts guide.** If a rule failed as a prompt more than
   once, it moves into a hook or a script.
4. **Unattended and observable.** No human answers permission prompts, so
   every failure needs an automatic recovery or an alert.

## Components

| Component | Runs as | Lifetime | Role |
|---|---|---|---|
| Telegram channel plugin | Bun MCP server, child of the chief | With the chief | Long-polls the Bot API, enforces the allowlist, exposes `reply` / `react` / `edit_message` / `download_attachment` |
| Chief session | `claude --channels …` | Days (restarted daily) | Every-turn loop, delegation, wiki curation, delivery |
| Sub-agents | `Agent` tool, defined in `.claude/agents/*.md` | One task | Domain rubrics: research analyst, job scout |
| Skills | `.claude/skills/<name>/SKILL.md` | On demand | Reusable workflows (e.g. wiki lint) |
| Hooks | Small scripts configured in `.claude/settings.json` | Per event | Hydration, reply guard, taint check, provenance check |
| Local scripts | PowerShell / Python | Per call | OCR, video, whisper, PDF, image gen, search, ledgers, fact-check |
| Routine dispatcher | Task Scheduler → PowerShell → `claude -p` | Per tick | Scheduled digests and maintenance |
| Supervisor + watchdogs | Task Scheduler / logon task | Always | Restart, health checks, alerts |
| Wiki | Markdown in a local git repo | Forever | Long-term memory (people, chats, projects, topics, routines) |
| Ledgers | SQLite files next to the wiki | Forever | Goals/threads, tasks, job dedup, feed dedup, causal graph |

## A live turn

```mermaid
sequenceDiagram
    autonumber
    participant U as Family member (Telegram)
    participant P as Telegram plugin
    participant C as Chief session
    participant H as Hooks
    participant W as Wiki + ledgers
    participant X as Tools / sub-agents / web

    U->>P: message
    P->>C: <channel source="telegram" chat_id user message_id>
    C->>P: react 👀
    C->>C: resolve speaker from user id (identity table)
    opt long task
        C->>P: reply "on it, ~2 min"
        C->>W: task start (ledger)
    end
    C->>W: read chat page / person page / wiki_search
    C->>X: work (search, scripts, Gmail read, sub-agent…)
    X-->>C: outside content → turn is now TAINTED
    opt recommendation list
        C->>X: verify_output.py (separate sandboxed checker)
        X-->>C: pass / fix / block
    end
    C->>H: PreToolUse(reply) → sentinel: same chat, allowed
    C->>P: reply(chat_id, answer)
    P->>U: answer
    C->>W: ingest facts (+ provenance tags) · goals ledger · turn_log.py
    C->>H: Stop → reply guard: reply was sent ✔
```

## A routine run

```mermaid
sequenceDiagram
    autonumber
    participant TS as Task Scheduler
    participant D as Dispatcher
    participant R as claude -p (child)
    participant V as Fact-checker
    participant T as Telegram Bot API

    TS->>D: tick (every 15 min)
    D->>D: lock · parse wiki/routines/*.md · is_due?
    D->>T: pre_message (optional)
    D->>R: prompt + execution contract (+ chrome self-check), empty bot token
    R-->>D: JSON {result, cost, turns}
    opt verify: true
        D->>V: check(result)
        V-->>D: pass / fix / block
    end
    D->>T: sendMessage / sendDocument
    D->>D: mark success · run ledger · release lock
```

## Process tree

```
Task Scheduler
├── launcher (at logon) ─ supervisor loop ─ cmd /c claude --channels … (chief)
│                                             └── bun (Telegram plugin)
├── routine dispatcher (15 min) ─ claude -p (one per due routine)
├── watchdog (hourly) · routine SLA watchdog (hourly)
├── daily restart · wiki backup · podcast prefetch (heavy, outside Claude)
└── boot alert (at startup, pre-login)
```

## Data layout

```
repo/      (private GitHub: code + config only)
  CLAUDE.md, .claude/{agents,skills,settings.json}, scripts/, wiki_seed/

sandbox/   (local only, NOT cloud-synced, NOT in the code repo)
  wiki/                     own local git, nightly commit + snapshot
    schema.md               wiki conventions (the delegated part of CLAUDE.md)
    identities.md           id → person map, injected every session
    recent.md               rolling ~48 h turn log
    people/ chats/ projects/ topics/ routines/
    goals.md                generated view of goals.db
  goals.db  jobs.db  feed.db  causal_kb.db  wiki_index.db  wiki_vectors.db
  tmp/                      downloads (deleted after use), logs, run records
  CLAUDE.md                 tiny always-loaded essentials (identity table)

secrets/   (outside both, outside any synced folder)
  bot token, API keys, OAuth tokens
```

Why the sandbox isn't in a cloud-synced folder: sync clients fight with rapid
file writes, and the wiki holds family-private data. It gets its own git history
plus a nightly snapshot instead.

## Why Claude Code Channels instead of a custom bot server

The first version was a Python `python-telegram-bot` process that shelled out
to `claude -p` for every message. That works, but you rebuild everything
yourself: context between messages, tool access, attachments, groups,
allowlists. With **Channels**, one long-lived Claude Code session *is* the bot.
Conversation context is native, every Claude Code feature (sub-agents, skills,
hooks, MCP, browser) is available mid-chat, and the plugin handles Telegram
auth and pairing. The trade-off is that the session must stay alive, which is
why the survival stack exists.

## Effort and cost

- The chief runs at the highest practical effort. Most of its turns are
  multi-tool, accuracy-critical work, and in this household accuracy beats
  token cost.
- Sub-agents pin their own `effort:` in frontmatter, so a change to the chief's
  default doesn't silently raise their cost.
- Routines default to `medium` and opt up per file.
- A run ledger records cost and turns for every routine, and a weekly ops-health
  routine reports them.
