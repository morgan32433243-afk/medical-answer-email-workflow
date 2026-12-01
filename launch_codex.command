#!/bin/zsh
set -eu
cd /Users/morgan/medical-answer-email-workflow
CODEX=/Users/morgan/.codex/packages/standalone/current/bin/codex
PROMPT=$(<RESEARCH_TASK.md)
exec "$CODEX" "$PROMPT"
