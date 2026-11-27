#!/bin/sh
# One headless Claude Code session: this repository, three read-only tools, nothing else.
#
#   sh docs/agent/session/run.sh haiku > transcript.jsonl      (run it in the repository folder)
#
# It needs the Claude Code command-line tool, the virtual environment in .venv (see the README),
# and a sign-in token in the variable CLAUDE_CODE_OAUTH_TOKEN (made once with `claude setup-token`).
# The token is read from the environment and is never written to a file.
#
# What the agent gets: the tools Read, Grep and Glob on this folder, and the three tools of
# `ledger mcp`. No shell, no internet tool, no user settings, no memory, no other MCP server.
set -eu
MODEL="${1:-haiku}"
EMPTY="$(mktemp -d)"
exec env -i HOME="$EMPTY" PATH="$PATH" LANG=en_US.UTF-8 TERM=dumb \
  CLAUDE_CONFIG_DIR="$EMPTY" CLAUDE_CODE_OAUTH_TOKEN="$CLAUDE_CODE_OAUTH_TOKEN" \
  DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  claude -p "$(cat docs/agent/session/prompt.txt)" --model "$MODEL" \
    --output-format stream-json --verbose \
    --setting-sources "" --strict-mcp-config --mcp-config docs/agent/session/mcp.json \
    --tools "Read,Grep,Glob" \
    --allowedTools "Read,Grep,Glob,mcp__runway-ledger__which_runway,mcp__runway-ledger__why_flagged,mcp__runway-ledger__ruled_out" \
    --permission-mode dontAsk
