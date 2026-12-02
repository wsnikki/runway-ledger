#!/bin/sh
# One headless Claude Code session of the second measure, in an empty folder made for it.
#
#   sh docs/agent/measure-2/run.sh a|b MODEL FOLDER > transcript.jsonl   (in the repository folder)
#
# Arm a: FOLDER holds the raw files and GUIDE.md (made by key.py); tools Read, Grep, Glob.
# Arm b: FOLDER holds only AGENTS.md; tools Read, Grep, Glob and the three tools of `ledger mcp`.
# Both: no shell, no internet, no user settings, no memory, no other MCP server. The same
# harness as ../measure/run.sh. The token comes from CLAUDE_CODE_OAUTH_TOKEN and is never written.
set -eu
ARM="$1"; MODEL="$2"; DIR="$3"; RL="$(pwd)"; HERE="$RL/docs/agent/measure-2"
EMPTY="$(mktemp -d)"
PROMPT="$(cat "$HERE/prompt-$ARM.txt" "$HERE/questions.txt")"
TOOLS="Read,Grep,Glob"; MCP=""
if [ "$ARM" = b ]; then
  sed "s#RL#$RL#g" "$HERE/mcp.json" > "$EMPTY/mcp.json"
  MCP="--mcp-config $EMPTY/mcp.json"
  TOOLS="$TOOLS,mcp__runway-ledger__which_runway,mcp__runway-ledger__why_flagged,mcp__runway-ledger__ruled_out"
fi
cd "$DIR"
exec env -i HOME="$EMPTY" PATH="$PATH" LANG=en_US.UTF-8 TERM=dumb \
  CLAUDE_CONFIG_DIR="$EMPTY" CLAUDE_CODE_OAUTH_TOKEN="$CLAUDE_CODE_OAUTH_TOKEN" \
  DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  claude -p "$PROMPT" --model "$MODEL" --output-format stream-json --verbose \
    --setting-sources "" --strict-mcp-config $MCP \
    --tools "Read,Grep,Glob" --allowedTools "$TOOLS" --permission-mode dontAsk
