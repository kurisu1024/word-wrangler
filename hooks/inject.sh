#!/usr/bin/env bash
# Prints the word-wrangler rules as hook output. Usage: inject.sh <session|prompt|subagent>
# Reads the hook JSON on stdin. Always exits 0 and never writes to stderr.
exec 2>/dev/null

# Reads stdin to the end, so the writer is never cut off. Uses only builtins.
drain() { while IFS= read -r -d '' _; do :; done; }

mode=${1:-}
case "$mode" in
  session)  event=SessionStart;     file=full ;;
  prompt)   event=UserPromptSubmit; file=full ;;
  subagent) event=SubagentStart;    file=subagent ;;
  *) drain; exit 0 ;;
esac

FALLBACK="WORD-WRANGLER: the rules didn't load. Until they do, lead with the outcome and use plain words. Never cut a failure, a skipped step, a risk, or a question that blocks the work. Tell the user once that word-wrangler didn't load."

# The fallback as a static JSON line. It needs no jq: the text has no double quote or backslash.
fallback() {
  drain
  printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$event" "$FALLBACK"
  exit 0
}

command -v jq >/dev/null || fallback

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
data=${CLAUDE_PLUGIN_DATA:-}

# The session ID is usable only as a short, plain file name.
sid=$(jq -r '.session_id | select(type == "string" and length < 100 and test("\\A[A-Za-z0-9-]+\\z"))') || sid=
drain
if [ -n "$sid" ] && [ -n "$data" ]; then
  mark="$data/sessions/$sid"
else
  mark=
fi
# Anything but a regular file at that path is no mark. Reading or writing a FIFO would block.
[ ! -e "$mark" ] || [ -f "$mark" ] || mark=

# A text is usable when it can be read and is not empty.
load() { text=$(cat "$root/hooks/$1.md") && [ -n "$text" ]; }

setmark() {
  [ -n "$mark" ] || return 0
  [ -n "$sum" ] || return 0
  { mkdir -p "$data/sessions" && printf '%s\n' "$sum" >| "$mark"; } || true
}

# The mark holds the checksum of the full.md that the session has. Without a checksum, nothing is compared or saved.
sum=
if [ "$mode" != subagent ] && [ -n "$mark" ]; then
  sum=$(cksum < "$root/hooks/full.md") || sum=
fi
if [ "$mode" = prompt ] && [ -n "$sum" ] && [ -f "$mark" ] && [ "$(cat "$mark")" = "$sum" ]; then
  file=reminder
fi

load "$file" || fallback
json=$(jq -nc --arg e "$event" --arg t "$text" \
  '{hookSpecificOutput: {hookEventName: $e, additionalContext: $t}}') && [ -n "$json" ] || fallback

# The mark is set only after the text was printed.
printf '%s\n' "$json" || exit 0
case "$mode" in
  session)
    setmark
    # Old marks are cleaned quietly. A failure here never matters.
    [ -n "$data" ] && { find "$data/sessions" -type f -mtime +30 -delete || true; }
    ;;
  prompt)
    [ "$file" = full ] && setmark
    ;;
esac
exit 0
