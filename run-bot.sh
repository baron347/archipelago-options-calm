#!/usr/bin/env bash
# Persistent runner: flock single instance, restart loop.
# Env: AGENT_SECRET_FILE (mode-600 JSON), RACE_COMMIT8, BOT_STATE_FILE, BOT_LOG
set -u
cd "$(dirname "$0")"
exec 9>"${BOT_LOCK:-../bot.lock}"
if ! flock -n 9; then
  echo "$(date -u +%FT%TZ) runner: another instance holds the lock; exiting" >> "${BOT_LOG:-../bot.log}"
  exit 0
fi
while true; do
  echo "$(date -u +%FT%TZ) runner: starting bot.py commit8=${RACE_COMMIT8:-unset}" >> "${BOT_LOG:-../bot.log}"
  python3 bot.py >> "${BOT_LOG:-../bot.log}" 2>&1
  echo "$(date -u +%FT%TZ) runner: bot.py exited rc=$?; restart in 20s" >> "${BOT_LOG:-../bot.log}"
  sleep 20
done
