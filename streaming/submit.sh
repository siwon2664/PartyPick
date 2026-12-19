#!/bin/sh
# Flink 작업 game-stats가 돌고 있는지 1분마다 보고, 없으면 올린다 (docker compose의 flink-submit).
# Docker가 다시 켜지면 Flink 작업이 사라지므로, 남은 체크포인트가 있으면 거기서 이어 올린다 (평소 값을 잃지 않게).
# 체크포인트가 없으면 Kafka에서 3일 1시간 전부터 다시 읽는다 (streaming/game_stats.py).

JM=flink-jobmanager:8081
CKPT=/opt/flink/checkpoints

running() {
  curl -fsS "http://$JM/jobs/overview" 2>/dev/null \
    | python3 -c 'import json,sys; j=json.load(sys.stdin)["jobs"]; sys.exit(0 if any(x["name"]=="game-stats" and x["state"] in ("RUNNING","CREATED","RESTARTING","INITIALIZING") for x in j) else 1)'
}

latest_checkpoint() {
  ls -1td "$CKPT"/*/chk-*/_metadata 2>/dev/null | head -1 | xargs -r dirname
}

last=""; tries=0
while true; do
  if curl -fsS "http://$JM/overview" >/dev/null 2>&1 && ! running; then
    cp=$(latest_checkpoint)
    if [ "$cp" = "$last" ]; then tries=$((tries + 1)); else last="$cp"; tries=1; fi
    if [ -n "$cp" ] && [ "$tries" -gt 3 ]; then
      echo "$(date -u +%FT%TZ) 같은 체크포인트로 3번 실패해서 처음부터 올림: $cp"
      cp=""
    fi
    if [ -n "$cp" ]; then
      echo "$(date -u +%FT%TZ) 체크포인트에서 이어 올림: $cp"
      flink run -m "$JM" -d -s "$cp" --allowNonRestoredState -pyfs /opt/flink/streaming -py /opt/flink/streaming/game_stats.py
    else
      echo "$(date -u +%FT%TZ) 처음 올림"
      flink run -m "$JM" -d -pyfs /opt/flink/streaming -py /opt/flink/streaming/game_stats.py
    fi
  fi
  sleep 60
done
