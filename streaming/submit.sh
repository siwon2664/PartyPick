#!/bin/sh
# Flink 작업이 돌고 있는지 1분마다 보고, 없으면 올린다 (docker compose의 flink-submit).
# Docker가 다시 켜지면 Flink 작업이 사라지므로, 남은 체크포인트가 있으면 거기서 이어 올린다 (상태를 잃지 않게).
# 같은 체크포인트로 3번 실패하면 처음부터 올린다 (각 작업이 정한 시각부터 Kafka를 다시 읽음).
#
#   작업 이름   체크포인트 폴더                 파일
#   game-stats  /opt/flink/checkpoints          game_stats.py   (방송·동접 1분 집계)
#   prices      /opt/flink/checkpoints/prices   prices_job.py   (가격 반영·할인 시작)
#   live-streams /opt/flink/checkpoints/live-streams live_streams_job.py (지금 방송 목록)

JM=flink-jobmanager:8081
JOBS="game-stats:/opt/flink/checkpoints:game_stats.py prices:/opt/flink/checkpoints/prices:prices_job.py live-streams:/opt/flink/checkpoints/live-streams:live_streams_job.py"

running() {
  curl -fsS "http://$JM/jobs/overview" 2>/dev/null \
    | python3 -c 'import json,sys; j=json.load(sys.stdin)["jobs"]; sys.exit(0 if any(x["name"]==sys.argv[1] and x["state"] in ("RUNNING","CREATED","RESTARTING","INITIALIZING") for x in j) else 1)' "$1"
}

latest_checkpoint() {
  ls -1td "$1"/*/chk-*/_metadata 2>/dev/null | head -1 | xargs -r dirname
}

submit() {  # 이름 폴더 파일
  name=$1; dir=$2; file=$3
  cp=$(latest_checkpoint "$dir")
  last=$(cat "/tmp/$name.last" 2>/dev/null); tries=$(cat "/tmp/$name.tries" 2>/dev/null || echo 0)
  if [ "$cp" = "$last" ]; then tries=$((tries + 1)); else tries=1; fi
  echo "$cp" > "/tmp/$name.last"; echo "$tries" > "/tmp/$name.tries"
  if [ -n "$cp" ] && [ "$tries" -gt 3 ]; then
    echo "$(date -u +%FT%TZ) $name: 같은 체크포인트로 3번 실패해서 처음부터 올림: $cp"
    cp=""
  fi
  if [ -n "$cp" ]; then
    echo "$(date -u +%FT%TZ) $name: 체크포인트에서 이어 올림: $cp"
    flink run -m "$JM" -d -s "$cp" --allowNonRestoredState -pyfs /opt/flink/streaming -py "/opt/flink/streaming/$file"
  else
    echo "$(date -u +%FT%TZ) $name: 처음 올림"
    flink run -m "$JM" -d -pyfs /opt/flink/streaming -py "/opt/flink/streaming/$file"
  fi
}

while true; do
  if curl -fsS "http://$JM/overview" >/dev/null 2>&1; then
    for job in $JOBS; do
      name=${job%%:*}; rest=${job#*:}; dir=${rest%%:*}; file=${rest#*:}
      running "$name" || submit "$name" "$dir" "$file"
    done
  fi
  sleep 60
done
