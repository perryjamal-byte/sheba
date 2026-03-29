#!/bin/zsh
cd /Users/soulospaid/.openclaw/workspace/ops/sheba
echo "=== STATUS ==="
tail -n 5 data/logs/sheba_status.log
echo
echo "=== MEMORY ==="
tail -n 5 data/memory/sheba_memory.jsonl
echo
echo "=== LAUNCH AGENTS ==="
launchctl list | grep sheba
