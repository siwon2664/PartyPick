"""가공이 빈 건수 일별 기록 (README 4.6). B 담당, 12/21.

Spark 일 배치 (daily_clean.py)가 그날 /raw를 세어 넘긴 값을 정리하고, Elasticsearch `pipeline-checks`에 넣을 문서로 바꾼다.
Spark 없이 시험할 수 있게 계산은 여기 둔다.

방송 줄의 매핑 상태 (매핑 표 category_map 기준)
- steam        게임이고 스팀 app_id가 있음 → 트렌드·일 집계에 들어감
- not_steam    게임이지만 스팀에 없음 (콘솔 전용 등)
- not_game     게임이 아님 (Just Chatting, 음악 등)
- unconfirmed  표에 있지만 아직 확인 전 (is_game = null)
- unknown      표에 아예 없는 카테고리 (새로 생김)
- no_category  방송자가 카테고리를 정하지 않음 (category_id = null. 치지직에 많음, 매핑할 수 없음)
"매핑 확인 전" = unconfirmed + unknown. 이 비율이 높으면 트렌드가 시청자를 덜 세고 있다는 뜻이다.

원본별 두 가지 (12/21 실제 데이터를 보고 나눔)
- 변환 실패 (fail): 줄이 깨졌거나 자료형이 틀림 (Spark _corrupt_record), 시각 형식이 틀림, 줄을 가리키는 번호가 없음.
  정상이면 0이어야 한다
- 값 없음 (empty): 원본이 원래 null로 준 값 (무료 게임의 가격, 스팀이 동접을 안 준 게임, 카테고리 없는 방송).
  잘못이 아니라 모름이라 0으로 바꾸지 않고 세기만 한다
"""

CLASSES = ("steam", "not_steam", "not_game", "unconfirmed", "unknown", "no_category")
UNMAPPED = ("unconfirmed", "unknown")
PARSE_SOURCES = ("stream_viewers", "player_counts", "prices", "reviews", "user_events")


def ratio(part, whole):
    """0~1. 전체가 0이면 모름 (null, 0과 구분)."""
    return round(part / whole, 6) if whole else None


def summarize(groups, fails, totals, top, empty=None):
    """groups: [(platform, cls, rows, viewers)], fails·totals: {원본: 줄 수}, empty: {원본: {항목: 줄 수}},
    top: 확인 전 카테고리 시청자 순.

    수집기가 그날 돌지 않은 플랫폼은 넣지 않는다 (0줄과 구분)."""
    sv = {}
    for platform, cls, rows, viewers in groups:
        p = sv.setdefault(platform, {"rows": 0, "viewers": 0, **{c: {"rows": 0, "viewers": 0} for c in CLASSES}})
        p[cls]["rows"] += rows
        p[cls]["viewers"] += viewers or 0
        p["rows"] += rows
        p["viewers"] += viewers or 0
    for p in sv.values():
        un_rows = sum(p[c]["rows"] for c in UNMAPPED)
        un_viewers = sum(p[c]["viewers"] for c in UNMAPPED)
        p["unmapped_rows"], p["unmapped_viewers"] = un_rows, un_viewers
        p["unmapped_ratio"] = ratio(un_rows, p["rows"])
        p["unmapped_viewer_ratio"] = ratio(un_viewers, p["viewers"])
    empty = empty or {}
    parse = {s: {"rows": totals.get(s, 0), "fail": fails.get(s, 0), "fail_ratio": ratio(fails.get(s, 0), totals.get(s, 0)),
                 "empty": {k: v for k, v in empty.get(s, {}).items() if v}}
             for s in PARSE_SOURCES}
    return {"stream_viewers": sv, "parse": parse, "unmapped_top": top}


def docs(quality, dt, hour_at, now):
    """pipeline-checks 문서 (kind=quality). ok는 넣지 않는다: 대조 실패 칸 수에 섞이지 않게 (null)."""
    base = {"kind": "quality", "dt": dt, "hour_at": hour_at, "hour": None, "checked_at": now, "ok": None, "collected": True}
    out = []
    for platform, p in sorted(quality["stream_viewers"].items()):
        out.append({**base, "source": f"stream_viewers/{platform}", "total_rows": p["rows"],
                    "unmapped_rows": p["unmapped_rows"], "unmapped_ratio": p["unmapped_ratio"],
                    "unmapped_viewer_ratio": p["unmapped_viewer_ratio"],
                    "unconfirmed_rows": p["unconfirmed"]["rows"], "unknown_rows": p["unknown"]["rows"],
                    "no_category_rows": p["no_category"]["rows"]})
    for s, c in quality["parse"].items():
        out.append({**base, "source": f"parse/{s}", "total_rows": c["rows"], "parse_fail": c["fail"],
                    "parse_fail_ratio": c["fail_ratio"], "empty_rows": sum(c["empty"].values())})
    return out


def lines(quality):
    """로그용 짧은 요약."""
    out = []
    for platform, p in sorted(quality["stream_viewers"].items()):
        r = p["unmapped_viewer_ratio"]
        out.append(f"{platform} 확인 전 시청자 {'모름' if r is None else f'{r:.1%}'} ({p['unmapped_rows']}/{p['rows']}줄)")
    bad = {s: c["fail"] for s, c in quality["parse"].items() if c["fail"]}
    out.append(f"변환 실패 {bad if bad else '없음'}")
    empty = {s: c["empty"] for s, c in quality["parse"].items() if c["empty"]}
    out.append(f"값 없음 {empty if empty else '없음'}")
    return out
