"""
02_chief_turn.py: what the chief session does for EVERY inbound message.   PSEUDOCODE.

The real loop is not a program. It is the "Every turn" section of CLAUDE.md,
which the model follows. This file writes that contract down as code so the
order of operations is clear. The parts that kept failing as prose rules are
enforced by hooks (see 03, 04, 05) or moved into scripts (see 09).
"""

IDENTITY_TABLE = {            # lives in wiki/identities.md + sandbox CLAUDE.md
    "<owner_user_id>":  Person("Owner",  address="casual, concise, wiki footer OK"),
    "<family_user_id>": Person("Family", address="2nd person always, gentler, no backstage notes"),
}
FAMILY_GROUP_ID = "<group_chat_id>"


def on_telegram_event(chat_id, user_id, message_id, text, attachments):
    # 0. Proof of life. Without it, "thinking" and "dead" look the same.
    telegram.react(chat_id, message_id, "👀")

    # 0.5 Resolve the speaker from the EVENT, never from the topic. Two people
    #     talk about each other's projects all the time.
    speaker = IDENTITY_TABLE[user_id]

    # 1. Hydrate. The SessionStart hook already injected identities, recent.md
    #    and the goals brief (also after every compaction). If the previous
    #    exchange still feels missing, re-read it. Never answer from a "vibe".
    if cannot_recall_previous_exchange(chat_id):
        read("wiki/recent.md")
        read_tail(f"wiki/chats/{chat_id}.md", lines=15)

    plan = estimate(text, attachments)
    if plan.seconds > 30:
        eta = telegram.reply(chat_id, f"on it, ~{plan.human_eta}")
    if plan.seconds > 300:
        task_id = goals_state("task start", title=plan.title, chat=chat_id, msg=eta.id)

    # 2. Query long-term memory.
    if chat_id == FAMILY_GROUP_ID:
        context = read(f"wiki/chats/{chat_id}.md")      # group firewall: nothing else
    else:
        context = read_relevant_pages(speaker, chat_id, text)
        if target_page_unknown(text):
            context += wiki_search(text)                # hybrid FTS5 + embeddings

    # 3. Do the work: inline, script, or delegate.
    if plan.domain == "investment_research":
        draft = Agent("research-analyst", prompt=minimal_brief(text))  # no private data passed
    elif plan.domain == "job_search":
        draft = Agent("job-scout", prompt=minimal_brief(text))
    elif plan.kind in ("video", "podcast", "document", "image_gen", "screenshot"):
        draft = run_local_script(plan)                  # analyze_video, extract_text, ...
    else:
        draft = answer_inline(text, context)            # web search, Gmail/Calendar read, ...

    # Accuracy rules applied while drafting (abridged):
    #   - real-world status (open? still exists?) gets a web search every time
    #   - game/fandom meta is high-velocity: search every time
    #   - read structured documents field by field
    #   - don't guess a person's location, name characters or other proper nouns
    #   - mark uncertain answers as uncertain
    if draft.contains_real_world_recommendations:
        verdict = verify_output(draft, context="what it is, for whom")   # see 07
        if verdict == "block":
            draft = re_research(text)
        elif verdict == "fix":
            draft = verdict.corrected_text + note_what_was_dropped(verdict)

    # 4. Deliver. This MUST be a tool call: transcript text never reaches Telegram.
    #    The Stop hook (04) refuses to end the turn without it.
    fmt = "markdownv2" if draft.is_long_or_structured else "text"
    telegram.reply(chat_id, escape_if_markdownv2(draft, fmt), format=fmt)

    # 5. Bookkeeping, strictly AFTER the reply. The user never waits on it.
    if draft.has_durable_facts:
        write_wiki_facts(draft.facts, provenance_tag=True)   # PostToolUse hook checks tags
    update_goals_ledger(text, draft)                         # opened / moved / closed threads
    if plan.seconds > 300:
        goals_state("task done", task_id, note=draft.summary)
    turn_log(chat=chat_id, user=user_id,
             recent=f"{speaker.name}「{short(text)}」→ {short(draft)}; msg {message_id}",
             long=draft.durable_one_liner_or_none)       # one deterministic call
    cleanup_tmp_downloads(plan)                          # video_*/podcast_* scratch dirs


def update_goals_ledger(text, draft):
    for thread in draft.threads_opened:      # bot asked something, or someone owes a decision
        if not goals_state("find", thread.keyword):
            goals_state("add", title=thread.title, owner=thread.owner,
                        waiting=thread.waiting,           # user | bot | external
                        proactivity=thread.proactivity,   # pull | normal | high
                        next=thread.next_check)
    for thread in draft.threads_moved:
        goals_state("note", thread.id, thread.what_happened)
    for thread in draft.threads_closed:
        goals_state("done", thread.id, note=thread.outcome)
