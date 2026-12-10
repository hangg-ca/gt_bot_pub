"""
04_stop_hook_require_reply.py: Stop hook.                          PSEUDOCODE.

The bug: the model writes a nicely formatted answer in its transcript and ends
the turn without calling the Telegram `reply` tool. The user sees nothing, and
from their side the bot looks dead. A CLAUDE.md rule plus a saved memory note
both failed within ~30 minutes of being added. This hook is the structural fix.

Contract: Claude Code calls the Stop hook with JSON on stdin. Exit 2 with a
message on stderr means "don't stop, here's why", and the model gets another turn.
"""

REPLY_TOOL = "mcp__plugin_telegram_telegram__reply"
CHANNEL_MARKER = 'source="plugin:telegram:telegram"'


def main():
    payload = read_json(stdin) or exit(0)          # malformed input: allow the stop

    # Loop protection: we already blocked once. Never trap the model forever.
    if payload.get("stop_hook_active"):
        exit(0)

    transcript = read_jsonl(payload["transcript_path"]) or exit(0)

    # Find the most recent REAL user message. Tool results also arrive as
    # role=user events, but their content is a list of tool_result items. Skip those.
    idx = last_index(transcript, lambda e: e.type == "user" and isinstance(e.content, str))
    if idx is None:
        exit(0)

    if CHANNEL_MARKER not in transcript[idx].content:
        exit(0)                                    # dev CLI turn, sub-agent, etc.

    replied = any(tool_use.name == REPLY_TOOL
                  for e in transcript[idx + 1:] if e.type == "assistant"
                  for tool_use in e.tool_uses)
    if replied:
        exit(0)

    eprint("This turn came from Telegram but no reply tool call was made. "
           "Transcript text is NOT delivered. Call the reply tool with chat_id now.")
    exit(2)
