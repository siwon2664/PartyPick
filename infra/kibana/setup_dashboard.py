"""Kibana 대시보드 "파티픽 데이터 파이프라인"을 만든다 (README 4.6, 발표용). 다시 돌리면 같은 id로 덮어쓴다.

    docker compose --profile kibana up -d kibana
    python -X utf8 infra/kibana/setup_dashboard.py              # 데이터 보기·시각화·대시보드
    python -X utf8 infra/kibana/setup_dashboard.py --fill-names # + 지난 문서에 게임 이름 채우기 (1회)

화면: http://127.0.0.1:5601/app/dashboards#/view/partypick-pipeline
윗줄은 파이프라인이 끊기지 않는지 (단계별 건수 대조), 아랫줄은 그 데이터로 나온 결과 (트렌드·알림·방송·일 집계).
"""

import argparse
import json
import sys

import requests

KIBANA = "http://127.0.0.1:5601"
ES = "http://127.0.0.1:9200"
H = {"kbn-xsrf": "partypick", "Content-Type": "application/json"}

DATA_VIEWS = {  # id: (색인, 시간 필드, 이름)
    "pp-ts": ("game-stats-ts-*", "ts", "game-stats-ts (1분 기록)"),
    "pp-stats": ("game-stats", "updated_at", "game-stats (지금)"),
    "pp-live": ("live-streams", "polled_at", "live-streams (지금 방송)"),
    "pp-alerts": ("alerts", "detected_at", "alerts (알림)"),
    "pp-daily": ("game-daily", "dt", "game-daily (일 집계)"),
    "pp-checks": ("pipeline-checks", "hour_at", "pipeline-checks (건수 대조)"),
}


# ---------- Lens 열 ----------

def date_col(field, label, interval="auto", empty=False):
    """empty=True: 데이터가 없는 칸도 만든다 (수집이 멈춘 시간을 선으로 잇지 않고 비워 보이려고)."""
    return {"label": label, "dataType": "date", "operationType": "date_histogram", "sourceField": field,
            "isBucketed": True, "scale": "interval", "customLabel": True,
            "params": {"interval": interval, "includeEmptyRows": empty}}


def terms_col(field, label, order_by, size=5, dtype="string"):
    return {"label": label, "dataType": dtype, "operationType": "terms", "sourceField": field, "isBucketed": True,
            "scale": "ordinal", "customLabel": True, "params": {"size": size, "orderBy": {"type": "column", "columnId": order_by},
                                           "orderDirection": "desc", "otherBucket": False, "missingBucket": False}}


def metric_col(op, field, label, fmt=None):
    c = {"label": label, "dataType": "number", "operationType": op, "sourceField": field, "isBucketed": False,
         "scale": "ratio", "customLabel": True}
    if fmt:
        c["params"] = {"format": {"id": fmt, "params": {"decimals": 1 if fmt == "percent" else 0}}}
    return c


def count_col(label):
    return {"label": label, "dataType": "number", "operationType": "count", "sourceField": "___records___",
            "isBucketed": False, "scale": "ratio", "customLabel": True}


def last_col(field, sort_field, label, dtype="date"):
    return {"label": label, "dataType": dtype, "operationType": "last_value", "sourceField": field,
            "isBucketed": False, "scale": "ratio" if dtype == "number" else "interval", "customLabel": True,
            "params": {"sortField": sort_field, "showArrayValues": False}}


def lens(vid, title, view, columns, order, vis_type, visualization, query=""):
    layer = {"columns": columns, "columnOrder": order, "incompleteColumns": {}}
    return {"id": vid, "type": "lens", "attributes": {
        "title": title, "visualizationType": vis_type,
        "state": {"datasourceStates": {"formBased": {"layers": {"l1": layer}}},
                  "visualization": visualization, "query": {"query": query, "language": "kuery"}, "filters": []}},
        "references": [{"type": "index-pattern", "id": view, "name": "indexpattern-datasource-layer-l1"}]}


def xy(series, x, ys, split=None, legend="right", y_title=None):
    layer = {"layerId": "l1", "layerType": "data", "seriesType": series, "xAccessor": x, "accessors": ys}
    if split:
        layer["splitAccessor"] = split
    v = {"legend": {"isVisible": True, "position": legend}, "preferredSeriesType": series,
         "valueLabels": "hide", "fittingFunction": "None", "layers": [layer]}
    if y_title:
        v["yTitle"] = y_title
    return v


def table(cols, sort=None):
    t = {"layerId": "l1", "layerType": "data", "columns": [{"columnId": c} for c in cols]}
    if sort:
        t["sorting"] = {"columnId": sort, "direction": "desc"}
    return t


def metric(col, subtitle=""):
    return {"layerId": "l1", "layerType": "data", "metricAccessor": col, "subtitle": subtitle}


def donut(group, value):
    return {"shape": "donut", "layers": [{"layerId": "l1", "layerType": "data", "primaryGroups": [group],
                                          "metrics": [value], "numberDisplay": "percent",
                                          "categoryDisplay": "default", "legendDisplay": "show"}]}


def visualizations():
    v = []
    # ---- 윗줄: 파이프라인 건강 ----
    v.append(lens("pp-checks-bad", "대조 실패 칸 (1% 넘게 다름)", "pp-checks",
                  {"c": count_col("실패 칸")}, ["c"], "lnsMetric", metric("c", "수집기→파일→Kafka→HDFS, Kafka→Elastic"),
                  "ok : false"))
    v.append(lens("pp-checks-table", "단계별 건수 대조 (한 시간씩)", "pp-checks",
                  {"t": date_col("hour_at", "시간", "1h"), "s": terms_col("source", "원본", "f", 10),
                   "f": metric_col("max", "file_rows", "파일"), "k": metric_col("max", "kafka_msgs", "Kafka"),
                   "h": metric_col("max", "hdfs_rows", "HDFS /raw"), "km": metric_col("max", "kafka_minutes", "Kafka (게임·분)"),
                   "e": metric_col("max", "es_docs", "Elastic 문서"), "d": metric_col("max", "max_diff", "최대 차이", "percent")},
                  ["t", "s", "f", "k", "h", "km", "e", "d"], "lnsDatatable", table(["t", "s", "f", "k", "h", "km", "e", "d"], "t"),
                  "kind : hourly and collected : true"))
    v.append(lens("pp-checks-rows", "원본별 한 시간 줄 수 (파일 기준)", "pp-checks",
                  {"t": date_col("hour_at", "시간", "1h"), "s": terms_col("source", "원본", "f", 10),
                   "f": metric_col("max", "file_rows", "줄 수")},
                  ["t", "s", "f"], "lnsXY", xy("bar_stacked", "t", ["f"], "s"), "kind : hourly and collected : true"))
    # ---- 아랫줄: 결과 ----
    v.append(lens("pp-platform-viewers", "플랫폼별 시청자 (스팀 게임에 이어진 방송, 5분)", "pp-ts",
                  {"t": date_col("ts", "시각", "5m", True), "tw": metric_col("sum", "viewers.twitch", "Twitch"),
                   "cz": metric_col("sum", "viewers.chzzk", "치지직"), "so": metric_col("sum", "viewers.soop", "SOOP")},
                  ["t", "tw", "cz", "so"], "lnsXY", xy("line", "t", ["tw", "cz", "so"], y_title="시청자")))
    v.append(lens("pp-top-games", "시청자 많은 게임 5개", "pp-ts",
                  {"t": date_col("ts", "시각", "5m", True), "g": terms_col("name", "게임", "v", 5),
                   "v": metric_col("max", "viewers_now", "시청자")},
                  ["g", "t", "v"], "lnsXY", xy("line", "t", ["v"], "g")))
    v.append(lens("pp-status", "지금 상태 (hot·stream·calm)", "pp-stats",
                  {"s": terms_col("status", "상태", "c", 5), "c": count_col("게임 수")},
                  ["s", "c"], "lnsPie", donut("s", "c"), "not status : stale"))
    v.append(lens("pp-hot", "급상승 게임 (배율 순)", "pp-stats",
                  {"g": terms_col("name", "게임", "r", 10), "r": metric_col("max", "viewer_ratio", "시청자 배율"),
                   "p": metric_col("max", "player_ratio", "동접 배율"), "v": metric_col("max", "viewers_now", "시청자"),
                   "n": metric_col("max", "players_now", "동접"),
                   "rp": metric_col("max", "recent_positive_ratio", "최근 30일 긍정", "percent")},
                  ["g", "r", "p", "v", "n", "rp"], "lnsDatatable", table(["g", "r", "p", "v", "n", "rp"], "r"),
                  "status : hot or status : stream"))
    v.append(lens("pp-alerts", "알림 (급상승·할인 시작, 7일)", "pp-alerts",
                  {"g": terms_col("name", "게임", "at", 20), "ty": terms_col("type", "종류", "at", 3),
                   "at": metric_col("max", "detected_at", "감지 시각"), "val": metric_col("max", "value", "값")},
                  ["g", "ty", "at", "val"], "lnsDatatable", table(["g", "ty", "at", "val"], "at")))
    v.append(lens("pp-live", "지금 방송 수 (플랫폼별, 스팀 게임만)", "pp-live",
                  {"p": terms_col("platform", "플랫폼", "c", 3), "c": count_col("방송 수"),
                   "v": metric_col("sum", "viewer_count", "시청자")},
                  ["p", "c", "v"], "lnsXY", xy("bar", "p", ["c"], legend="bottom")))
    v.append(lens("pp-daily", "일 집계: 동접 평균 상위 게임 (Spark)", "pp-daily",
                  {"d": date_col("dt", "날짜", "1d"), "a": terms_col("name", "게임", "p", 5),
                   "p": metric_col("max", "players_avg", "동접 평균")},
                  ["a", "d", "p"], "lnsXY", xy("bar", "d", ["p"], "a")))
    # ---- 맨 아래: 가공이 빈 건수 (일별, Spark 일 배치, 12/21) ----
    v.append(lens("pp-quality", "가공이 빈 건수 (일별): 매핑 확인 전 시청자 비율, 변환 실패, 값 없음", "pp-checks",
                  {"d": date_col("hour_at", "날짜 (한국)", "1d"), "s": terms_col("source", "원본", "n", 10),
                   "n": metric_col("max", "total_rows", "줄 수"),
                   "u": metric_col("max", "unmapped_viewer_ratio", "확인 전 시청자", "percent"),
                   "nc": metric_col("max", "no_category_rows", "카테고리 없음"),
                   "pf": metric_col("max", "parse_fail", "변환 실패"), "e": metric_col("max", "empty_rows", "값 없음")},
                  ["d", "s", "n", "u", "nc", "pf", "e"], "lnsDatatable", table(["d", "s", "n", "u", "nc", "pf", "e"], "d"),
                  "kind : quality"))
    return v


PANEL_TIME = {"pp-quality": "now-14d"}   # 하루에 한 번 쌓이는 값이라 대시보드 기본 24시간보다 길게 본다

LAYOUT = [  # (id, x, y, w, h)  한 줄 너비 48
    ("pp-checks-bad", 0, 0, 10, 8), ("pp-checks-rows", 10, 0, 38, 8),
    ("pp-checks-table", 0, 8, 48, 14),
    ("pp-platform-viewers", 0, 22, 24, 12), ("pp-top-games", 24, 22, 24, 12),
    ("pp-status", 0, 34, 12, 12), ("pp-hot", 12, 34, 36, 12),
    ("pp-alerts", 0, 46, 24, 12), ("pp-live", 24, 46, 24, 12),
    ("pp-daily", 0, 58, 48, 12),
    ("pp-quality", 0, 70, 48, 12),
]


def dashboard():
    panels, refs = [], []
    for i, (vid, x, y, w, h) in enumerate(LAYOUT):
        ref = f"panel_{i}"
        panels.append({"type": "lens", "panelIndex": str(i), "gridData": {"x": x, "y": y, "w": w, "h": h, "i": str(i)},
                       "embeddableConfig": {"enhancements": {},
                                            **({"timeRange": {"from": PANEL_TIME[vid], "to": "now"}} if vid in PANEL_TIME else {})},
                       "panelRefName": ref})
        refs.append({"type": "lens", "id": vid, "name": f"{i}:{ref}"})
    return {"id": "partypick-pipeline", "type": "dashboard", "attributes": {
        "title": "파티픽 데이터 파이프라인", "description": "README 4.6. 윗줄: 단계별 건수 대조. 아랫줄: 트렌드·알림·방송·일 집계. 맨 아래: 가공이 빈 건수 (일별)",
        "panelsJSON": json.dumps(panels, ensure_ascii=False), "timeRestore": True, "timeFrom": "now-24h", "timeTo": "now",
        "refreshInterval": {"pause": False, "value": 60000},
        "optionsJSON": json.dumps({"useMargins": True, "syncColors": True, "hidePanelTitles": False}),
        "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps({"query": {"query": "", "language": "kuery"}, "filter": []})}},
        "references": refs}


def put_data_views():
    for vid, (pattern, time_field, name) in DATA_VIEWS.items():
        requests.delete(f"{KIBANA}/api/data_views/data_view/{vid}", headers=H, timeout=30)
        r = requests.post(f"{KIBANA}/api/data_views/data_view", headers=H, timeout=30, json={
            "data_view": {"id": vid, "title": pattern, "timeFieldName": time_field, "name": name}, "override": True})
        r.raise_for_status()


def put_objects(objs):
    for o in objs:
        r = requests.post(f"{KIBANA}/api/saved_objects/{o['type']}/{o['id']}?overwrite=true", headers=H, timeout=30,
                          json={"attributes": o["attributes"], "references": o["references"]})
        if r.status_code >= 300:
            sys.exit(f"{o['id']} 실패: http {r.status_code} {r.text[:300]}")


def fill_names():
    """지난 game-stats-ts·game-stats·alerts 문서에 게임 이름을 넣는다 (적재기는 12/20부터 넣음)."""
    ids = set()
    for idx in ("game-stats-ts-*", "game-stats", "alerts"):
        r = requests.post(f"{ES}/{idx}/_search", json={"size": 0, "aggs": {"a": {"terms": {"field": "app_id", "size": 50000}}}},
                          timeout=120).json()
        ids |= {int(b["key"]) for b in r["aggregations"]["a"]["buckets"]}
    names = {}
    ids = sorted(ids)
    for i in range(0, len(ids), 1000):
        r = requests.post(f"{ES}/games/_mget", params={"_source": "name"}, json={"ids": [str(a) for a in ids[i:i + 1000]]},
                          timeout=120).json()
        names.update({d["_id"]: d["_source"].get("name") for d in r["docs"] if d.get("found") and d["_source"].get("name")})
    for idx in ("game-stats-ts-*", "game-stats", "alerts"):
        r = requests.post(f"{ES}/{idx}/_update_by_query", params={"conflicts": "proceed", "refresh": "true",
                                                                  "wait_for_completion": "true"}, timeout=1800, json={
            "query": {"bool": {"must_not": [{"exists": {"field": "name"}}]}},
            "script": {"lang": "painless", "params": {"n": names},
                       "source": "String k = String.valueOf(ctx._source.app_id); if (params.n.containsKey(k)) "
                                 "{ ctx._source.name = params.n.get(k) } else { ctx.op = 'noop' }"}}).json()
        print(f"이름 채움 {idx}: {r.get('updated')}건")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fill-names", action="store_true")
    args = ap.parse_args()
    if args.fill_names:
        fill_names()
    put_data_views()
    objs = visualizations() + [dashboard()]
    put_objects(objs)
    print(f"데이터 보기 {len(DATA_VIEWS)}개, 시각화 {len(objs) - 1}개, 대시보드 1개")
    print(f"{KIBANA}/app/dashboards#/view/partypick-pipeline")


if __name__ == "__main__":
    main()
