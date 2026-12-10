# gt_bot: a family "chief of staff" agent built on Claude Code + Telegram

<p align="center">
  <img src="assets/bot_life.png" width="480" alt="A day in the life of gt_bot" /><br/>
  <sub>A day in the life of the bot (illustration made with an image model)</sub>
</p>

> **This is a showcase repo.** It covers the architecture, main processes and
> design decisions of a personal assistant bot I run at home. The code here is
> **high-level pseudocode, not the production source.** The real bot touches
> private accounts and family data, so that repo stays private. Copy the
> *patterns*. If you build something similar, I'd like to hear about it.
>
> Companion project: [pa_monitor_pub](https://github.com/hangg-ca/pa_monitor_pub),
> the self-hosted portfolio terminal whose research hub and knowledge base this
> bot feeds.

---

## What it is

One Claude Code session runs all the time on a home Windows PC. It acts as a
**chief of staff** for a two-person household. We talk to it on Telegram, in
direct messages and in a family group chat.

- **Conversational front door.** Telegram messages arrive through Claude Code
  **Channels** (the official Telegram channel plugin). Replies go back through
  the plugin's `reply` tool.
- **Long-term memory it maintains itself.** This is a markdown wiki, following
  Karpathy's *LLM Wiki* pattern: people, chats, projects, topics. It sits in
  git and gets backed up every night. Small **SQLite ledgers** hold anything
  that needs exact bookkeeping (open threads, task progress, dedup state).
- **Specialist sub-agents** handle domain work (an investment research analyst,
  a job-search scout). Each one carries its own rubric, so the chief's prompt
  stays small.
- **~20 scheduled routines** run as isolated one-shot `claude -p` processes:
  a morning newspaper PDF, feed and podcast scans, proactive nudges, a weekly
  self-audit and wiki lint.
- **Guardrails written as code, not only as prompts.** Hooks make sure every
  turn sends a reply, block injected actions with taint tracking, tag where
  each memory fact came from, and run a separate fact-checker before
  recommendations go out.
- **It heals itself on a plain Windows box.** A supervisor loop, two watchdogs,
  a daily restart and an alarm for reboots that happen before anyone logs in.

## What you can ask it

| Ask | What happens under the hood |
|---|---|
| "Find a quiet brunch place near X for Saturday" | Web research, then a **decoupled fact-check** that confirms each venue is still open before the list is sent |
| "What does this PDF / screenshot say?" | Auto-routed extraction: pandoc / tesseract OCR (EN + 中文) / pdftotext |
| "Summarize this video / podcast" | yt-dlp, then scene-cut frames plus a GPU whisper transcript, then the agent reads both |
| "What's on my calendar / any important email?" | Read-only Gmail and Calendar connectors. Writes need confirmation, and some are denied outright |
| "Remind me to …" | Google Tasks, which roll forward automatically |
| "Remember that we decided …" | Written to the wiki with a provenance tag (`[said:<who> <date>]`) |
| "Send me a digest of X every morning" | The bot writes a routine file, and the dispatcher picks it up with no restart |
| "Research ticker / theme Y" | Delegated to the research sub-agent. Output is research only, never buy/sell calls |
| "Draw / edit this picture" | Image generation and editing API, result attached in Telegram |
| "进度？" / "what's the status?" | Answered from the task ledger, not from model memory |

## Architecture

```mermaid
flowchart TB
    subgraph TG[Telegram]
        DM1[DM: owner]
        DM2[DM: family member]
        GRP[Family group]
    end

    subgraph HOST[Home PC, always on]
        PLUGIN[Telegram channel plugin<br/>Bun, long-polling, allowlist]
        subgraph CHIEF[Chief-of-staff Claude Code session]
            RULES[CLAUDE.md<br/>every-turn loop + accuracy rules]
            HOOKS[Hooks<br/>SessionStart hydrate · PreToolUse sentinel<br/>PostToolUse provenance · Stop reply-guard]
        end
        AGENTS[Sub-agents<br/>research analyst · job scout]
        TOOLS[Local scripts<br/>OCR · video · whisper · PDF · image gen<br/>wiki search · ledgers · fact-checker]
        CHROME[Real Chrome profile<br/>Claude in Chrome extension]
        WIKI[(Markdown wiki<br/>git-versioned)]
        DB[(SQLite ledgers<br/>goals · jobs · feed · causal KB)]
        SCHED[Task Scheduler]
        DISPATCH[Routine dispatcher<br/>one-shot claude -p per routine]
        SURV[Supervisor + watchdogs<br/>daily restart · boot alert]
    end

    CLOUD[claude.ai connectors<br/>Gmail · Calendar · travel]

    DM1 & DM2 & GRP <--> PLUGIN <--> CHIEF
    CHIEF --> AGENTS
    CHIEF --> TOOLS
    CHIEF --> CHROME
    CHIEF <--> WIKI
    CHIEF <--> DB
    CHIEF --> CLOUD
    SCHED --> DISPATCH --> WIKI
    DISPATCH -- Bot API --> TG
    SCHED --> SURV --> CHIEF
```

Two processes never share a lifecycle:

1. **The live chief session.** It is interactive and long-lived, and every
   inbound message drives it. A PowerShell supervisor restarts it if it crashes.
2. **Routine children.** The dispatcher starts a fresh `claude -p` for each
   scheduled job and delivers the output itself through the Telegram Bot API.
   If a routine crashes, the live bot stays up.

CPU-heavy work that has to outlive a Claude process, such as overnight podcast
transcription, runs as its own scheduled task outside any Claude session.

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Agent runtime | **Claude Code CLI** (`--channels`, `--chrome`, `--add-dir`, `--effort`) | Tool orchestration, sub-agents, skills and hooks come built in |
| Chat channel | Official **Telegram channel plugin** for Claude Code (Bun) | Outbound long-polling (no open ports), pairing plus user-ID allowlist, group support |
| Reasoning depth | Chief at `xhigh` effort. Sub-agents and routines override it per file | Multi-tool turns need depth. Formulaic jobs don't |
| Browser | **Claude in Chrome** extension driving my real Chrome profile | Logged-in sites (social feeds, newsletters) where plain fetch hits a login wall |
| Private accounts | claude.ai managed connectors (Gmail, Calendar, travel) + Google Tasks API | OAuth handled outside the repo. No local secrets for most integrations |
| Long-term memory | Markdown wiki (Karpathy LLM-Wiki pattern), git + nightly snapshot | Human-readable, diffable, survives any session |
| Structured state | **SQLite** (Python stdlib): goals/threads, task progress, job dedup, feed dedup, causal-claims graph | Things that must be exact, not paraphrased |
| Wiki search | **SQLite FTS5** (CJK bigram indexing) + **bge-m3** dense embeddings, fused with reciprocal-rank fusion | Sub-second ranked recall over hundreds of bilingual pages. Paraphrase queries still hit |
| Scheduling | **Windows Task Scheduler** + PowerShell 7 dispatcher | Already on the box, survives reboots, no extra daemon |
| Supervision | PowerShell supervisor (mutex + restart loop) + watchdog + routine SLA watchdog + boot alert | Every failure mode gets an alert path |
| Media | yt-dlp, ffmpeg, **faster-whisper** (`large-v3-turbo`, GPU with CPU fallback) | Video frames + transcripts, code-switched Chinese/English speech |
| Documents | pandoc, tesseract (eng + chi_sim), poppler, ImageMagick | Handles the file types family members actually send |
| PDF rendering | Headless Chrome `--print-to-pdf` + a PDF shrink pass | Print-quality morning newspaper with no remote service |
| Image generation | OpenAI image API (generate / edit / inpaint / multi-reference) | "Make this photo look like …" requests |
| Fact-checking | A separate, sandboxed `claude -p` with web tools only | The agent that wrote a draft is the worst judge of it |

## Main processes

### 1. The live turn (every inbound Telegram message)

Full pseudocode: [`pseudocode/02_chief_turn.py`](pseudocode/02_chief_turn.py)

```
on telegram message (chat_id, user_id, message_id, text, attachments):
    react 👀                                  # proof of life within seconds
    speaker = IDENTITY_TABLE[user_id]          # never inferred from topic
    if task > 30 s: reply "on it, ~N min"      # plus a ledger row if > 5 min
    context = hydrated recent state + wiki pages for this speaker/chat
    if group chat: read ONLY this group's page (privacy firewall)
    answer = inline work | delegate to sub-agent | run a local script
    if answer recommends real-world things: fact-check it first
    reply(chat_id, answer)                     # Stop hook blocks the turn without this
    after reply: ingest durable facts → wiki (with provenance tags)
                 update goals ledger (opened / moved / closed threads)
                 turn_log.py (one deterministic call for all logs)
```

### 2. Memory: short term, long term and ledgers

| Store | Holds | Written by |
|---|---|---|
| `wiki/identities.md` | Telegram id → person + how to address them | Owner, rarely |
| `wiki/recent.md` | Rolling ~48 h turn log (always keeps the newest 15 turns) | `turn_log.py` |
| `wiki/people/ chats/ projects/ topics/` | Durable facts, each line tagged with provenance | The agent, after replying |
| `goals.db` | Open threads: owner, who acts next, nudge policy, next check date | `goals_state.py` |
| `jobs.db / feed.db / causal_kb.db` | Domain dedup + knowledge graphs | Scripts + routines |

A **SessionStart hook** injects `identities.md`, `recent.md` and a goals brief
at session start **and after every auto-compaction**. That fixed the worst bug
we had: forgetting who you're talking to mid-conversation.
→ [`pseudocode/03_session_hydrate.py`](pseudocode/03_session_hydrate.py),
[`pseudocode/09_memory_ledgers.py`](pseudocode/09_memory_ledgers.py),
[`pseudocode/10_wiki_search.py`](pseudocode/10_wiki_search.py)

### 3. Scheduled routines

A routine is a markdown file with frontmatter (`schedule`, `target_chat`,
`effort`, `output_kind`, `chrome`, `verify`, …) and a prompt body. The
dispatcher runs every 15 minutes, picks the routines that are due, and runs
each one in a fresh `claude -p`. It adds an execution contract and safety
directives to the prompt, optionally fact-checks the output, delivers it as
text or as a document, and writes a run record.
→ [`pseudocode/06_routine_dispatcher.py`](pseudocode/06_routine_dispatcher.py),
[`templates/routines/morning-digest.md.example`](templates/routines/morning-digest.md.example)

| Routine (examples) | Cadence |
|---|---|
| Morning newspaper PDF: markets, world, local, email signals, tasks, calendar | Daily, early morning |
| Feed scan (social timeline + newsletter inbox) → knowledge-base digest | Daily |
| Podcast scan (prefetch + transcription outside Claude, then digest) | Nightly |
| Proactive nudges, silent when there's nothing worth saying | Twice daily |
| Nightly "sleep": memory consolidation, ledger sweep | Nightly |
| Wiki lint, self-audit, ops health + cost report | Weekly |
| Event-bounded (trip daily digest with `start_date` / `end_date`) | As needed |

### 4. Survival stack

```
Task Scheduler
 ├─ at logon      → launcher → supervisor loop (mutex, restart with backoff, orphan sweep)
 ├─ every 15 m    → routine dispatcher
 ├─ hourly        → watchdog (backstop): plugin PID alive? Telegram queue draining? stderr transport errors?
 ├─ hourly        → routine SLA watchdog: dispatcher alive? each routine delivered by its deadline?
 ├─ daily 03:52   → preventive restart (writes a planned-restart sentinel so it isn't counted as a crash)
 ├─ daily 03:00   → wiki git commit + snapshot (alerts on failure)
 ├─ daily 01:15   → podcast prefetch + transcription, outside any Claude session
 └─ at startup    → boot alert (runs pre-login): "PC rebooted, bot is down until someone logs in"
```

→ [`pseudocode/01_supervisor.py`](pseudocode/01_supervisor.py),
[`pseudocode/08_watchdogs.py`](pseudocode/08_watchdogs.py)

### 5. Safety layers

The bot runs unattended with full tools, so permission prompts are off. Safety
comes from layers that work **even when the model is wrong**:

1. **Telegram allowlist.** Unpaired users are dropped silently, and groups are
   opt-in.
2. **Deny lists** in `settings.json` still apply under bypass mode: no email
   sending or labeling, no calendar deletes, no brokerage order tools. Routine
   children deny every write tool.
3. **Sentinel taint hook (PreToolUse).** Once a turn has read outside content
   (web, email, attachments, sub-agent output), state-changing calls the user
   didn't ask for are blocked until the user confirms. →
   [`pseudocode/05_sentinel_hook.py`](pseudocode/05_sentinel_hook.py)
4. **Decoupled fact-checker.** A separate sandboxed model checks every claim
   in a recommendation list and returns pass / fix / block. →
   [`pseudocode/07_verify_output.py`](pseudocode/07_verify_output.py)
5. **Provenance tags (PostToolUse).** Every fact written about a person is
   tagged `said` / `src` / `verified` / `inferred`, so a guess never comes
   back later as something the person said.
6. **Reply guard (Stop hook).** A Telegram turn cannot end without a `reply`
   call. →
   [`pseudocode/04_stop_hook_require_reply.py`](pseudocode/04_stop_hook_require_reply.py)
7. **Config drift check.** It compares the deny lists against the live tool
   inventory after any connector change.

Details: [`docs/security-model.md`](docs/security-model.md)

## Repo layout (this showcase)

```
gt_bot_pub/
├── README.md                     ← you are here
├── docs/
│   ├── architecture.md           ← components, sequence diagrams, data flow
│   ├── security-model.md         ← threat model + the seven layers above
│   └── lessons-learned.md        ← failure modes I hit and what fixed them
├── pseudocode/                   ← high-level, Python-flavored, NOT runnable
│   ├── 01_supervisor.py
│   ├── 02_chief_turn.py
│   ├── 03_session_hydrate.py
│   ├── 04_stop_hook_require_reply.py
│   ├── 05_sentinel_hook.py
│   ├── 06_routine_dispatcher.py
│   ├── 07_verify_output.py
│   ├── 08_watchdogs.py
│   ├── 09_memory_ledgers.py
│   ├── 10_wiki_search.py
│   └── 11_causal_kb.py
└── templates/                    ← sanitized skeletons to start from
    ├── CLAUDE.md.example
    ├── settings.json.example
    ├── agents/research-analyst.md.example
    ├── routines/morning-digest.md.example
    └── wiki/schema.md.example
```

The real (private) repo looks like this:

```
gt_bot/                       # code + config, git → private GitHub
├── CLAUDE.md                 # chief behavior: every-turn loop + accuracy rules
├── .claude/agents/*.md       # sub-agents
├── .claude/skills/lint/      # wiki health-check skill
├── .claude/settings.json     # hooks + deny lists
├── scripts/                  # ~60 PowerShell / Python helpers
└── wiki_seed/                # starting wiki layout
bot_sandbox/                  # runtime state, NOT in any repo, NOT cloud-synced
├── wiki/                     # the live knowledge base (own local git)
├── *.db                      # SQLite ledgers
└── tmp/                      # downloads, logs, run records
```

## Build your own: the order I'd do it in

1. **Get a Telegram round trip working.** Create a bot with @BotFather, install
   the Telegram channel plugin in Claude Code, start
   `claude --channels plugin:telegram@claude-plugins-official`, pair your
   account, then switch the DM policy to `allowlist`.
2. **Write `CLAUDE.md`** with the every-turn loop and a short list of accuracy
   rules. Start from [`templates/CLAUDE.md.example`](templates/CLAUDE.md.example).
3. **Add the reply-guard Stop hook right away.** "Answered in the transcript
   but never called `reply`" is the first bug you'll hit.
4. **Add the wiki and `schema.md`**, plus the SessionStart hydration hook.
   Memory that only reloads when the model remembers to reload it will fail.
5. **Add the supervisor and a watchdog**, so it survives crashes and restarts.
6. **Add the routine dispatcher**, so routines become markdown files the bot can
   create when you ask for them.
7. **Add sub-agents** once a domain's rubric starts bloating `CLAUDE.md`.
8. **Harden it** as soon as the bot reads web pages or email: deny lists, the
   taint hook, provenance tags and the fact-checker.

## Top lessons (full list in [`docs/lessons-learned.md`](docs/lessons-learned.md))

- **Prompts are suggestions. Hooks are guarantees.** Every rule that mattered
  and failed as a prompt (send a reply, re-read memory after compaction, don't
  act on injected text) became reliable once it moved into a hook or a script.
- **Hallucination is the #1 failure mode, so verify every item in a list.** The
  first recommendation gets checked and the "decoration" items don't. People act
  on the decoration too.
- **Speaker identity comes from the event's `user` attribute, never from the
  topic.** Two people talk about each other's projects all the time.
- **Make bookkeeping deterministic.** Logs, pruning, dedup and progress tracking
  belong in small scripts with atomic writes, not in the model's freehand edits.
- **One-shot `claude -p` processes kill their background jobs on exit.** Long
  jobs belong in their own scheduled task.
- **Every failure needs an alert path.** A silent failure builds false
  confidence, and that is worse than a loud one.

## Notes

- This repo contains **no credentials, IDs, personal data or production code.**
  Names of family members, chat IDs, account details and private wiki content
  are deliberately left out.
- Built on Claude Code's **Channels** feature, which was a research preview when
  this bot was built. Flags and plugin names may have changed since then.
  Check the current Claude Code docs.
- License: [CC BY-NC 4.0](LICENSE). You're welcome to learn from and adapt
  these patterns for non-commercial use, with credit and a link back to this
  repo. Commercial use needs my written permission.
