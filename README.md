# 파티픽 (PartyPick)

> 스팀 프로필을 넣으면 혼자 또는 친구 2~8명이 함께 할 게임을 AI가 고르고, 이유와 지금 뜨는 분위기까지 보여 주는 웹 서비스

| 항목 | 내용 |
|---|---|
| 팀 | 박상범 (팀장, B · 데이터 엔지니어링), 김시원 (A · 추천 서비스: AI · 백엔드 · 프론트) |
| 기간 | 2026-12-10 ~ 2026-12-24 (발표) · 데이터 수집 및 계획 12/10~14, 구현 시작 12/16 |
| 추천 방식 | **점수 순위 + RAG**: 태그·문서 벡터·같이 하는 게임·인기·플레이 기록 SVD를 더한 점수로 10개와 순서를 정하고, LLM은 게임 정보를 근거로 이유를 씀 (4.8) |
| 기술 | Kafka, Flink, Elasticsearch, Kibana, HDFS, Spark, Airflow, PostgreSQL, Django, Vue + LLM API (SSAFY GMS), Steam Web API |
| 함께 보는 자료 | [`서비스 흐름_RAG.html`](서비스%20흐름_RAG.html): 단계별 흐름, RAG 추천 구조, 실험 · [`데모_RAG.html`](데모_RAG.html): 화면 프로토타입 (프로필·LLM 답·실험 순위는 가짜) · 이전 학습 버전: [`서비스 흐름.html`](서비스%20흐름.html), [`데모.html`](데모.html) |

**표기 규칙**: ✅ 확인한 사실 (직접 받아 보거나 문서로 확인) · 🔸 가정 또는 초기값 (검증 후 확정) · ❓ 미확인

**목차**
1. [서비스 개요](#1-서비스-개요-f1201)
2. [기능과 화면](#2-기능과-화면-f1202)
3. [데이터 설계](#3-데이터-설계-f1203)
4. [데이터 처리와 서비스 구성](#4-데이터-처리와-서비스-구성-f1204)
5. [API 명세](#5-api-명세-f1205)
6. [구현 계획과 결정 기록](#6-구현-계획과-결정-기록-f1206)
7. [화면 와이어프레임](#7-화면-와이어프레임-f1207-선택)

---

## 1. 서비스 개요 (F1201)

### 1.1 대표 사용자

**민준 (24세, 대학생)**. 주말 밤마다 디스코드에서 친구 3~4명과 모여 스팀 게임을 한다. 모이면 "뭐 하지?"로 20~30분을 쓰고, 결국 늘 하던 게임을 하거나 한 명이 안 맞아서 일찍 흩어진다.

- **언제 여는가**: 금요일 밤 디스코드에 모였을 때, 또는 새 게임을 같이 사기 전
- **왜 여는가**: 네 명이 모두 할 만하고, 가진 사람이 많아 추가 비용이 적고, 요즘 뜨는 게임을 빨리 고르고 싶어서

### 1.2 문제와 원인

| 불편 | 원인 |
|---|---|
| 같이 할 게임을 고르는 데 시간이 오래 걸린다 | 각자의 취향과 보유 게임을 한눈에 비교할 방법이 없다 |
| 고른 게임이 한 명에게는 안 맞는다 | 스팀 추천은 개인 기준이라 그룹 전체의 만족을 보지 않는다 |
| 새로 뜨는 게임을 늦게 안다 | 방송·동접 흐름이 플랫폼마다 흩어져 있다 |
| 사도 될지 판단이 어렵다 | 멤버별 보유 여부와 가격·할인을 따로 찾아봐야 한다 |

### 1.3 문제 정의

> **스팀으로 친구들과 게임을 하는 사람이 함께 할 게임을 고를 때 멤버마다 취향·보유 게임이 달라 고르기 어려우므로, 스팀 플레이 기록·리뷰와 방송 시청자·동접·가격을 모아 파티 전원이 만족할 게임 순위와 그 이유, 지금 뜨는 정도를 제공한다.**

점검: 대표 사용자 한 명으로 좁힘 ✅ · 데이터로 풀 수 있음 (취향 = 플레이 기록, 그룹 만족 = 멤버별 취향 순위 합산) ✅ · 지금 받을 수 있고 계속 갱신됨 (Steam·Twitch·SOOP API 응답 확인) ✅ · 화면에 보여 주는 것 = 추천 카드·멤버별 취향 유사도·트렌드 ✅

### 1.4 제공 가치와 주요 기능

| 가치 | 주요 기능 |
|---|---|
| 고르는 시간 단축 | 프로필만 넣으면 파티 추천 10개 (멤버별 취향 유사도, 추천 이유) |
| 아무도 소외되지 않음 | 한 명이라도 크게 안 맞으면 뒤로 보내는 합산 공식 |
| 비용 판단 | 멤버별 보유 여부, 추가로 사야 할 금액, 할인 배지 |
| 지금 분위기 | Twitch·치지직·SOOP 시청자와 스팀 동접으로 "뜨는 게임" 표시 |
| 납득 가능한 이유 | 검색으로 찾은 근거만 보고 LLM이 쓴 추천 이유. 문장 속 숫자는 근거와 대조 |

### 1.5 주제 안에서 각 요소의 역할

명세 1.1 목표가 요구하는 요소가 파티픽에서 무엇이 되는지 정리한다.

| 요소 | 파티픽에서 |
|---|---|
| 외부 데이터 반복 수집 | Twitch·치지직·SOOP 라이브 목록 (5분), Twitch 채팅 수 (상시), 스팀 동접·리뷰·가격 (5분~하루) |
| 실시간 가공 | Flink: 플랫폼 카테고리 → 스팀 게임 매핑, 1분 집계, 급상승·할인 시작 감지 |
| 정기 집계 | Spark: 일 단위 게임 통계, "같이 하는 게임" 통계 / Airflow: 매일 정제, 바뀐 게임 문서만 다시 임베딩 |
| 서비스 원본 저장 | PostgreSQL: 세션, 플레이어, 파티, 추천 결과, 사용자 이벤트, 찜 |
| 검색 저장 | Elasticsearch: 게임 검색·필터, 게임 문서 벡터, 최신 게임 통계, 방송 목록, 알림 |
| 장기 보관 | HDFS: `/raw` 원본 → `/clean` 정제·일 집계 (실험 학습도 여기서 읽음) |
| 추천 결과물 | 조건 필터 → 멤버별 점수 → 파티 합산으로 10개와 순서 → LLM이 이유 작성 (개인·파티 추천) |
| 검색 결과물 | 조건·자연어로 게임 찾기 |
| 분석 결과물 · 기간 분석 | 트렌드 화면: 최근 1시간·7일·30일 시청자·동접 추이, 플랫폼별 급상승, 이번 주 뜬 게임 (Spark 일 집계 기반) |
| **RAG** | **추천 이유**: 점수로 고른 게임 10개의 태그·인원·상점 설명과 멤버가 오래 한 게임을 근거로 붙여 LLM에 건네고, LLM은 게임마다 이유를 한 문장 씀. 순서는 바꾸지 않음. 게임을 찾을 때도 문서 임베딩 (벡터)을 점수 재료로 씀 |
| **Agent** | **자연어 검색**: LLM이 문장을 해석해 `게임 검색`·`트렌드 조회`·`파티 추천` 도구 중 필요한 것을 골라 호출하고 결과를 정리 |
| **학습 (SVD)** | 학습용 사용자 16,166명의 플레이 기록에서 취향 벡터 64개를 뽑아 점수에 더함. 파일을 한 번 만들어 두고 씀. HGB는 비교 실험을 한 뒤 뺌 (4.8) |

### 1.6 타당성 검토

| 구분 | 결과 | 근거 |
|---|---|---|
| **데이터** | **가능** | 추천 후보 24,274개의 태그·설명·리뷰·가격 ✅ · 보유 게임 공개 사용자 20,140명 ✅ · Kaggle 리뷰 4,115만 건 (CC0) ✅ · 실시간: Twitch Helix·SOOP·치지직 Open API 응답 확인 ✅ · 이용 조건은 3.2에 정리. 플레이 기록이 없는 신작은 설명과 태그로 찾음 |
| **기술** | **가능** | 기술 10개마다 역할이 있음 (1.5, 4.7). 추천은 미리 만든 파일 (임베딩, 같이 하는 게임, SVD)과 LLM 호출로 돌아감. 직접 학습하는 것은 SVD 하나이고 PC에서 몇 초 걸림 ✅. 응답 시간과 JSON 오류 비율은 만들면서 잼 ❓ |
| **비용** | **가능** | 추천 1회당 LLM 1회 (claude-haiku-5-5, 1 credit), 자연어 검색 1회당 1~2회. 하루 추정 4.5절. GMS 크레딧은 넉넉함 (12/16 박상범 확인) |
| **일정** | **가능 (빠듯함)** | 구현은 12/16~12/23, 8일. 여유가 거의 없어 트렌드 기준을 2주에서 7일로 줄임 (6.5). 방송 수집기를 12/17 오전까지 켜야 발표일에 7일이 참 (6.1). 기본 추천과 실시간 파이프라인을 먼저 만들고, 실험은 늦어지면 가장 먼저 줄임 (6.2) |

### 1.7 시연 목표와 순서

구현 후 이 순서대로 동작하면 시연 준비 완료로 본다.

| # | 화면 | 사용자 동작 | 보이는 데이터 결과 |
|---|---|---|---|
| 1 | 홈 | 접속 | 지금 뜨는 게임 (플랫폼별 시청자 배율, 1분 전 갱신 시각), 방금 할인 시작 |
| 2 | 파티 추천 | 내 스팀 프로필 URL 입력 | 보유 게임 수, 많이 한 게임 상위 3개 |
| 3 | 파티 추천 | 친구 3명 추가 (1명은 비공개 → 직접 입력 전환 안내) | 멤버 4명 카드, "직접 입력한 플레이어는 취향 정확도가 낮아요" |
| 4 | 파티 추천 | 조건 (4명, 예산 2만 원) → 추천 받기 | 점수 순서대로 10개와 LLM이 쓴 이유가 나옴. 멤버별 취향 유사도, 추가 비용, 뜨는 게임 배지, 카드를 펼치면 LLM에 건넨 근거 |
| 5 | 파티 추천 | "이 게임으로 할게요" | 최종 선택 기록 → 홈 "파티픽에서 많이 고르는 게임"에 즉시 반영 |
| 6 | 게임 찾기 | "4명이서 30분 안에 끝나는 협동 게임" 입력 | LLM이 바꾼 필터 칩과 결과 목록 |
| 7 | 트렌드 | 7일 보기 | 플랫폼별 시청자 추이, 이번 주 뜬 게임 |
| 8 | Kibana | 대시보드 열기 | 단계별 처리 건수, 최신 수집 시각, 처리 지연 |
| 9 | 발표 자료 | 평가 결과 보기 | 인기순 · SVD 넣기 전 · 지금 방식 · SVD + HGB 비교표 (4.8) ✅ |

---

## 2. 기능과 화면 (F1202)

### 2.1 기능 목록 (MoSCoW)

| ID | 기능 | 우선순위 | 담당 |
|---|---|---|---|
| M1 | 플레이어 등록 (스팀 프로필 / 비공개·스팀 없음 → 직접 입력) | Must | A |
| M2 | 파티 추천 (2~8명): 조건 필터 → 멤버별 점수 → 파티 합산으로 10개 선택 → LLM이 이유 작성 | Must | A |
| M3 | 개인 추천 (1명) | Must | A |
| M4 | 추천 이유 (RAG: 근거를 건네고 LLM이 작성, 숫자 확인) | Must | A |
| M5 | 실시간 트렌드 (방송 시청자·동접 수집 → 1분 집계 → 뜨는 게임) | Must | B |
| M6 | 게임 찾기 (조건 검색·필터) | Must | A (화면) · B (색인) |
| M7 | 사용자 이벤트 (클릭·최종 선택·좋아요·제외) 수집과 반영 | Must | A (발행) · B (처리) |
| M8 | 정기 배치 (정제·일 집계·문서 임베딩) 와 기간 분석 (7일·30일 추이) | Must | B (데이터) · A (임베딩) |
| S1 | 자연어 검색 (Agent) | Should | A |
| S2 | 비교 (게임 2~3개) | Should | A |
| S3 | 찜·화면 안 알림 (할인 시작·급상승) | Should | A (API·화면) · B (감지) |
| S4 | Steam 로그인 (OpenID) | Should | A |
| S5 | 추천 평가 (인기순 · SVD 넣기 전 · 지금 방식) | Should | A |
| S6 | 모니터링 대시보드 (Kibana) | Should | B |
| C1 | SVD + HGB 실험 (4.8) ✅ | Could | A |
| C2 | 임베딩 모델 비교 (3 small · 3 large, 한국어 질문) | Could | A |
| C3 | 트렌드 보정을 순위에 반영 (효과 검증 후) | Could | B |
| C4 | 파티 초대 링크 | Could | A |
| W1 | 싱글 게임 추천 | Won't | 데이터를 넓힌 뒤 |
| W2 | 콘솔·스팀 외 보유 게임 자동 연동 | Won't | 공식 API 없음 |
| W3 | 푸시·메일 알림 | Won't | 화면 안 알림만 |
| W4 | YouTube 라이브 수집 | Won't | 게임 카테고리 없음, 호출 한도 작음 |
| W5 | LLM 리뷰 요약 | Won't | 추천 이유와 겹침 |

### 2.2 사용자 스토리와 수용 조건 (Must)

**M1 플레이어 등록**
As a 친구들과 게임하는 사람 / I want 스팀 프로필만 넣어 멤버를 등록하고 / so that 취향을 일일이 입력하지 않는다.
- [ ] 프로필 URL·ID·커스텀 URL 모두 인식하고, 등록 후 보유 게임 수와 많이 한 게임 3개가 보인다
- [ ] 비공개 프로필이면 공개 방법 안내와 "직접 입력으로 전환" 버튼이 보인다
- [ ] 직접 입력 멤버는 장르·플랫폼·보유 게임을 고를 수 있고 "취향 정확도가 낮아요"가 표시된다
- [ ] 파티는 최대 8명, 한 세션의 하루 프로필 조회는 50회까지이며 넘으면 안내가 뜬다
- [ ] **데이터 반영**: 등록하는 순간 Steam Web API로 받아 즉시 반영 (10분 캐시)

**M2 파티 추천**
As a 파티장 / I want 멤버 전원이 만족할 게임 10개를 받고 / so that 고르는 시간을 줄인다.
- [ ] 2~8명, 인원·플랫폼·언어·예산 조건으로 추천 10개가 나온다
- [ ] 카드마다 멤버별 취향 유사도 (상위 %), 보유 인원, 추가 비용 (원)이 보인다
- [ ] 정렬 탭: 추천 순 / 낮은 가격 순 / 바로 가능 (전원 보유)
- [ ] 조건에 맞는 게임이 없으면 빈 목록과 "조건을 넓혀 보세요" 안내가 보인다
- [ ] "이 게임으로 할게요"를 누르면 파티당 하나만 선택되고 다시 누르면 취소된다
- [ ] 카드는 검색 순서로 3초 안에 먼저 보이고, LLM 답이 오면 고른 게임·순서·이유가 한 번에 바뀐다. 8초 안에 안 오면 검색 순서와 간단한 이유를 쓴다
- [ ] LLM이 고른 게임은 건넨 후보 50개 안에 있는 것만, 중복 없이 보인다
- [ ] **데이터 반영**: 가격·할인은 1시간, 리뷰 수·긍정 비율은 하루, 게임 문서와 벡터는 하루 1회 (바뀐 게임만)

**M3 개인 추천**
As a 혼자 할 게임을 찾는 사람 / I want 내 기록 기반 추천을 받고 / so that 안 해 본 취향 게임을 찾는다.
- [ ] 1명이면 파티 합산 없이 같은 검색을 쓰고, "상위 3%"처럼 내 후보 중 취향 유사도 순위로 보인다
- [ ] 보유 게임은 빼고 "덜 해본 보유 게임"으로 따로 보인다
- [ ] 좋아요·제외를 누르면 새로고침 없이 목록에 바로 반영된다
- [ ] **데이터 반영**: 좋아요·제외는 즉시 (취향 요약과 검색에 반영), 이유 문장은 다시 검색할 때 새로 씀

**M4 추천 이유**
As a 사용자 / I want 왜 이 게임인지 알고 / so that 추천을 믿고 고른다.
- [ ] 카드마다 1~2문장 이유가 보이고, 펼치면 LLM에 건넨 근거(f1~f6)와 이유에 쓴 근거가 보인다
- [ ] 문장 속 숫자는 LLM이 적어 낸 근거에 있는 값만 쓴다. 다르면 그 카드만 간단한 이유로 바꾼다
- [ ] LLM이 실패하거나 8초를 넘기면 간단한 이유가 대신 보이고 카드는 그대로 나온다
- [ ] 스팀 ID와 닉네임은 LLM에 보내지 않는다 (멤버 A, B로 바꿔 보내고 화면에서 되돌림)
- [ ] **데이터 반영**: 추천을 받을 때 생성 (추천 결과와 같은 시점의 근거 사용)

**M5 실시간 트렌드**
As a 사용자 / I want 지금 뜨는 게임을 보고 / so that 친구들과 새 게임을 빨리 시작한다.
- [ ] 홈과 트렌드에 플랫폼별 시청자 배율과 스팀 동접 변화가 보이고, 갱신 시각이 표시된다
- [ ] 시청자와 동접이 함께 오른 게임만 "뜨는 게임" 배지가 붙는다
- [ ] 수집이 15분 넘게 끊기면 "데이터 지연" 안내가 보인다
- [ ] **데이터 반영**: 수집 후 1분 안에 집계 반영. 방송 목록은 5분 폴링이라 화면까지 최대 6분

**M6 게임 찾기**
As a 사용자 / I want 이름·태그·인원·가격으로 게임을 찾고 / so that 원하는 조건의 게임을 바로 본다.
- [ ] 검색어와 필터 칩 (인원·플랫폼·가격·할인 중)으로 결과가 바뀐다
- [ ] 인원 필터는 IGDB 최대 인원 기준이며, 정보가 없는 게임은 "인원 정보 없음"으로 표시된다
- [ ] 결과가 없으면 빈 목록과 비슷한 검색어 제안이 보인다
- [ ] **데이터 반영**: 게임 정보 하루, 가격·할인 1시간

**M7 사용자 이벤트**
As a 운영자 / I want 클릭·최종 선택을 모아 / so that 인기와 추천 품질을 확인한다.
- [ ] 클릭·최종 선택·좋아요·제외·찜이 PostgreSQL과 Kafka `user-events`에 남는다
- [ ] 홈 "파티픽에서 많이 고르는 게임"이 1분 안에 바뀐다
- [ ] **데이터 반영**: 즉시 발행, 1분 집계

**M8 정기 배치와 기간 분석**
As a 운영자·사용자 / I want 매일 정제된 통계와 7일·30일 추이를 보고 / so that 하루짜리 반짝 인기와 꾸준한 상승을 구분한다.
- [x] 매일 새벽 Airflow가 전날 `/raw` → `/clean` 일 집계를 만들고, 다시 실행하면 같은 날짜를 덮어쓴다 (12/20 ✅ 12/19를 두 번 돌려 같은 24,566건)
- [ ] 트렌드 화면에서 7일·30일 추이를 고를 수 있고, 데이터가 없는 날은 빈 칸으로 보인다 (0으로 채우지 않음)
- [ ] Airflow가 내용이 바뀐 게임 문서와 신작만 다시 임베딩하고, 실패하면 전날 색인을 그대로 쓴다
- [ ] **데이터 반영**: 하루 1회 (전날 데이터)

### 2.3 비기능 요구사항

| 구분 | 기준 |
|---|---|
| 최신성 | 실시간 지표: 수집 후 1분 안에 Elastic 반영 (방송 목록 폴링 5분 포함 시 최대 6분) · 가격 1시간 · 일 집계와 게임 문서·벡터 매일 06:00 (KST) |
| 신뢰성 | 같은 데이터는 식별자로 갱신 (중복 없음), 가공 실패 시 원본 보존 후 재시도, 배치 재실행은 같은 날짜 덮어쓰기 (4.4). LLM·Steam·Elastic 장애 시 대체 동작 (5.4) |
| 보안 | API 키·비밀값은 `.env`에만 두고 저장소에 올리지 않음 (`.gitignore`) · 프런트엔드로 키를 보내지 않음 (Steam·LLM 호출은 Django에서만) · Steam 로그인은 OpenID라 비밀번호를 받지 않음 · 수집한 리뷰어 steamid는 원본 미저장, salt+SHA-256 해시만 (salt 비공개) · LLM에는 스팀 ID와 닉네임을 보내지 않음 · 화면 하단에 저장 항목 안내 (Steam 약관) |
| 확장성 | 방송 플랫폼은 어댑터를 추가하고 `stream-viewers` 공통 형식 (`platform` 필드)으로 보내 저장 구조를 바꾸지 않음 · HDFS는 `/raw/{source}/dt=` 경로만 추가 |
| 성능 | 게임 검색 API p95 500ms 이하 · 트렌드 API p95 300ms 이하 · 파티 추천 API p95 3초 이하 (LLM 제외, 8명·후보 24,274개 기준) · LLM 선택과 이유는 별도 응답으로 8초 안에, 넘으면 검색 순서와 간단한 이유 🔸 부하 테스트 (Locust, 동시 사용자 50명)로 확인 |
| 개인정보 | 친구 프로필은 파티 개수 제한 (최대 8명, 세션당 하루 50회)으로 대량 조회를 막음 · 보유 게임 수집 데이터는 재배포하지 않음 (6.5) |

### 2.4 사용자 흐름

```mermaid
flowchart LR
  H[홈<br/>지금 뜨는 게임] --> P[파티 추천<br/>멤버 등록]
  P -->|1명| ME[내 추천]
  P -->|2~8명 + 조건| R[추천 결과 10개]
  R -->|카드| D[게임 상세]
  R -->|이 게임으로 할게요| H
  R -->|담기| C[비교]
  H --> T[트렌드<br/>1시간·7일·30일]
  H --> F[게임 찾기<br/>조건·자연어]
  F --> D
  T --> D
  D -->|찜| W[찜·알림]
```

### 2.5 화면 목록

출처 표기: **원본** (외부 API·사용자 입력 그대로) · **추천** (RAG 검색 순위와 LLM 선택) · **검색** (Elastic 색인) · **집계** (Flink·Spark) · **AI** (LLM)

| 화면 | 사용자 동작 | 표시 값 (출처) | 이동 | 로딩 · 결과 없음 · 오류 |
|---|---|---|---|---|
| 홈 | 접속, 카드 클릭 | 지금 뜨는 게임 최대 9개 (한 화면 5개)와 플랫폼별 배율 (집계), 방금 할인 시작 (집계), 파티픽에서 많이 고르는 게임 (집계: user-events), 갱신 시각 (집계) | 트렌드, 게임 상세, 파티 추천 | 스켈레톤 카드 · "지금 눈에 띄게 오르는 게임이 없어요" · 수집 15분 이상 끊기면 "데이터 지연, 마지막 갱신 HH:MM" |
| 파티 추천: 멤버 등록 | 프로필 입력, 직접 입력, 멤버 삭제 | 닉네임·보유 게임 수·많이 한 게임 (원본: Steam), 선호 장르 막대 (원본 가공) | 추천 결과, 내 추천 (1명) | "프로필 불러오는 중" · 비공개 → 공개 방법 + 직접 입력 전환 · Steam 장애 → "잠시 후 다시, 또는 직접 입력" |
| 파티 추천: 결과 | 조건 변경, 정렬 탭, 최종 선택, 담기 | 멤버별 취향 유사도 (추천), 보유 인원·추가 비용 (원본 + 검색: 가격), 추천 이유와 쓴 근거 (AI), 뜨는 게임 배지 (집계) | 게임 상세, 비교 | 카드 먼저 (검색 순서), LLM이 고르면 게임·순서·이유가 한 번 바뀜 · "조건에 맞는 게임이 없어요, 예산·인원을 넓혀 보세요" · 추천 실패 → 503 안내와 다시 시도, LLM 실패 → 검색 순서와 간단한 이유 |
| 내 추천 | 좋아요, 제외 | 취향 유사도 상위 % (추천), 이유 (AI), 덜 해본 보유 게임 (원본) | 게임 상세 | 스켈레톤 · 보유 게임이 너무 적으면 "직접 장르를 골라 주세요" · 오류 안내 |
| 게임 찾기 | 검색어, 필터 칩, 자연어 문장 | 게임 목록·태그·가격·할인·최대 인원 (검색), 자연어 → 필터 칩 (AI) | 게임 상세 | 스켈레톤 · "결과가 없어요" + 비슷한 검색어 · 검색 서버 장애 → 503 안내 · 자연어 해석 실패 → "일반 검색으로 찾았어요" |
| 트렌드 | 기간 (1시간·7일·30일), 플랫폼 | 시청자·동접 추이 (집계: Flink 1분 / Spark 일), 플랫폼별 급상승 (집계), 장르별 비중 (집계: 동접 × 게임 장르), 지금 방송 목록 (검색) | 게임 상세 | 차트 자리 표시 · 7일이 덜 쌓였으면 쌓인 날만 보이고 "12월 17일부터 모았어요", 하루도 없으면 "내일 아침부터 보여요" · 지연 안내 |
| 게임 상세 (대화상자) | 찜, 비교 담기 | 기본 정보 (검색), 24시간 추이 (집계), 최근 평판 (집계), 이 게임의 근거 (검색 + 집계), 이 게임 유저가 유독 많이 한 게임 (집계: "같이 하는 게임") | 비교 | 자리 표시 · 없는 게임 → 404 "게임을 찾을 수 없어요" |
| 비교 | 게임 빼기 | 멤버별 취향 유사도 (추천), 가격·보유 인원 (검색 + 원본), 실시간 값 (집계) | 게임 상세 | · 2개 미만이면 "게임을 2개 이상 담아 주세요" |
| 찜·알림 | 찜 해제 | 찜 목록 (원본: PostgreSQL), 할인 시작·급상승 알림 (집계) | 게임 상세 | · "찜한 게임이 없어요" · 알림 없음 "새 소식이 없어요" |

---

## 3. 데이터 설계 (F1203)

### 3.1 데이터 소스 목록

| 소스 | 수집 방법 | 이용 조건 | 갱신 주기 (우리 수집) | 양 | 용도 |
|---|---|---|---|---|---|
| Game Recommendations on Steam (Kozyriev) | Kaggle 파일 | CC0 ✅ | 1회 (갱신 없음) | 리뷰 41,154,794건 ✅ | "같이 하는 게임" 통계 보조, 실험 학습 |
| UCSD Steam (McAuley) | 공개 파일 | 명시 없음, 논문 2편 인용 요청 → 실험·평가만, 재배포 안 함 ✅ | 1회 | 유저 88,310명, 보유 5,153,209행, 리뷰 59,305건 ✅ | 서비스 입력 형식 검증 |
| Steam Games (hubertsidorowicz) | Kaggle 파일 | MIT ✅ | 1회 + 필요 시 재다운로드 (원본 매일 갱신) | 게임 153,460개 (2023년 이후 90,563개, 최근 출시 2026-12-09) ✅ | 게임 메타데이터·태그·플레이 시간 중앙값 |
| Steam Games (FronkonGames) | Kaggle 파일 | MIT ✅ | 1회 (원본 매주 갱신) | 게임 154,221개 (2023년 이후 91,271개) ✅ | 메타데이터 보조 |
| Mendeley 동접·가격 이력 | 공개 파일 | CC BY 4.0 ✅ | 1회 | 게임 2,000개 동접 (2017.12~2020.8), 1,512개 가격 (2019.4~2020.8) ✅ | 트렌드 규칙 사전 시험 |
| Steam 보유 게임 (`GetOwnedGames`) | Web API 배치 (리뷰 작성자 대상) | Steam Web API 약관, 하루 100,000회 ✅ · 해시 저장·수만 명 이하·재배포 금지 (6.5) | 1회 (12/11~15 완료) | 조회 46,804명 · 공개 20,140명 · 보유 5,001,361행 ✅ | "같이 하는 게임" 통계, 추천 평가, 실험 학습 |
| Steam 리뷰 (`IUserReviewsService/GetAppReviews`) | Web API (키 불필요) | Steam Web API 약관 | 10분 (인기 게임 우선) | 초기: 멀티 게임 466개, 242,694건 (2024-01~2026-10) ✅ · 하루 건수는 측정 예정 | 최근 평판 |
| Steam 동접 (`GetNumberOfCurrentPlayers`) | Web API | 동일 | 5분 (인기 50) · 20분 (51~550위) · 1시간 (551~1000위) · 하루 (나머지) | 하루 약 8.4만 건 🔸 (12/21 바꿈) | 트렌드 |
| Steam 상점 게임 정보 (`IStoreBrowseService/GetItems`) | Web API (키 불필요, 한 번에 100개) | Steam Web API 약관 | 초기 1회 (12/13~15 완료) · 이후 가격 1시간, 정보 하루 | 앱 217,096개, 추천 후보 24,274개 ✅ | 게임 문서 (태그·설명·리뷰·한국어·가격), 예산 필터, 할인 |
| Steam 앱 목록 (`IStoreService/GetAppList`) | Web API | 동일 | 하루 | 205,901개 ✅ | 매핑 후보, 신작 감지 |
| Twitch (Helix `streams`, `games/top`, 채팅 IRC) | 공식 API | Twitch 개발자 약관, 분당 800포인트 ✅ | 5분 · 채팅 상시 | 인기 게임 2,000개 ✅ | 시청자·채팅 수 |
| SOOP Open API (`broad/list`, `broad/category/list`) | 공식 API | 개발자 등록 (client_id) ✅ | 5분 · 카테고리 하루 | 방송 1,470개, 카테고리 555개 ✅ | 한국 방송 시청자 |
| 치지직 Open API (`/open/v1/lives`, `/open/v1/categories/search`) | 공식 API | 치지직 개발자 약관 ✅ | 5분 | 시청자 순 20개씩, 다음 페이지 있음 ✅ | 한국 방송 시청자, 카테고리 매핑 |
| IGDB (`external_games`, `multiplayer_modes`, `games`) | 공식 API (Twitch 키) | Twitch 개발자 약관, 초당 4회 | 하루 | 외부 ID 495,255행 (Steam 183,281 · Twitch 311,974), 인원 정보 28,214행, 게임 이름 393,517행 ✅ | 최대 인원, Steam·Twitch ID 연결 |
| 사용자 이벤트 | Django → Kafka | 서비스 내부 | 즉시 | ❓ | 인기, 평가 |

### 3.2 데이터 소스 샘플 확인 결과

8개 항목을 직접 받아 확인했고, 각 결과가 영향을 주는 기획을 함께 적는다. (확인일 2026-12-11)

**Kaggle 리뷰: Kozyriev `recommendations.csv` 외 3개 파일** ✅ ("같이 하는 게임" 통계 보조, 실험 학습)

| 항목 | 결과 | 영향 |
|---|---|---|
| 접근·제한 | Kaggle 로그인 후 다운로드, 압축 692MB / 해제 2.2GB | 실험 학습에 쓸 때는 리뷰 5개 이상 유저만 써서 줄임 (2,244만 행) |
| 갱신 주기 | 갱신 없음 (2022-12-31까지) | 2023년 이후 게임은 보유 게임 수집과 게임 문서(설명·태그)로 보완 |
| 데이터 양 | 리뷰 41,154,794 · 유저 13,781,059 · 게임 37,610 · 리뷰 5개 이상 유저 1,910,831 | 실험 학습에 충분 |
| 항목·결측 | `app_id, helpful, funny, date, is_recommended, hours, user_id, review_id`, 결측 없음, 0시간 176,329건, 태그 있는 게임 98.5% | 실험 라벨 = 추천 + 기준 시간 이상 |
| 식별자 | `user_id` (익명 정수), `app_id` (Steam 앱 ID), user-app 중복 21쌍 | 중복 제거 기준 (user_id, app_id) |
| 시각·시간대 | `date`는 날짜만 (시간대 ❓) · `hours`는 1000에서 잘림, **수집 시점 누적 시간으로 추정** (2015년 위쳐 3 리뷰어 중앙값 174시간) | 시간 기준 분할은 `date`로, "기간 안 플레이" 조건은 이 데이터로 검증 불가 |
| 이용 조건 | CC0 | 제한 없음 |
| 지난 데이터 | 2010~2022 전체, 2022-07-01 기준 분할 시 학습·평가 공통 유저 1,880,060명 | 누출 없는 시간 분할 평가 가능 |

**서비스 입력 검증: UCSD** ✅
- 항목: `user_id(steamid), items[item_id, playtime_forever(분), playtime_2weeks]`, 리뷰 `item_id, recommend, posted("Posted November 5, 2011.")` · 빈 보유 목록 16,806명
- 리뷰 59,305건 중 44,890건이 보유 기록과 연결 → "추천한 게임의 플레이 시간"으로 서비스용 좋아함 기준을 정함
- 단위가 분이라 `/clean`에서 시간으로 통일

**게임 메타데이터: hubertsidorowicz** ✅
- `app_id, name, release_date, price, genres, categories, tags, positive, negative, recommendations, peak_ccu, median_playtime_forever …` · 153,460개 (app_id 중복 없음), 태그 있는 게임 83,494개 (54%) → 태그 없는 게임은 장르·카테고리로 대체
- FronkonGames는 이전 판에 헤더 오류 (`DiscountDLC count`)가 있었고 최신판은 고쳐짐 ✅

**보유 게임 시험 수집: `GetOwnedGames` 1,000명** ✅
| 항목 | 결과 |
|---|---|
| 접근·제한 | 키 필요, 하루 100,000회. 리뷰 API는 연속 호출 시 429 발생 → 2.5초 간격 |
| 공개 비율 | 공개 39.3% · 플레이 시간 숨김 3.6% · 비공개 56.8% (빈 응답 `{}`) · 리뷰 10개 이상 작성자는 63% 공개 |
| 양 | 공개 393명 → 보유 73,101행, 플레이 49,420행, 1인당 보유 중앙값 85개 |
| 항목 | `appid, playtime_forever(분), playtime_2weeks(분, 있을 때만)` · **마지막 플레이 날짜 없음** |
| 신작 보완 | 플레이 기록의 25.8%가 메인 데이터에 없는 게임. R.E.P.O. 130명, PEAK 113명, Lethal Company 93명, Palworld 63명 (시드 게임 제외) |
| 식별자 | steamid → salt+SHA-256 앞 16자 해시만 저장 |

**보유 게임 본 수집: 46,804명** ✅ (2026-12-11~15, 시험 수집에만 있던 481명 포함)
| 항목 | 결과 |
|---|---|
| 공개 비율 | 공개 20,140명 (43%) · 플레이 시간 숨김 2,361명 (5%) · 비공개 24,298명 (52%). 리뷰를 많이 쓴 사람부터 조회해 스팀 전체 비율로 말할 수 없음 |
| 양 | 보유 5,001,361행 (시간 숨김 사용자 포함), 플레이한 기록 3,012,094행 |
| 신작 | 1시간 이상 한 사람이 20명 이상인 2023년 이후 추천 후보 1,124개 (학습용 사용자만 세면 993개, 4.8). 그보다 적은 게임은 통계를 쓰지 않고 게임 문서로만 찾음 |

**스팀 상점 게임 정보: `IStoreBrowseService/GetItems`** ✅ (2026-12-13~15)
- 앱 217,096개의 태그 (상위 20개)·짧은 설명·출시일·멀티 형태·리뷰 수와 긍정 비율·한국어 지원·가격
- 추천 후보 = 상점에 있고 출시된 멀티 게임 중 리뷰가 1개 이상인 24,274개
- 최대 인원은 상점에 없어 IGDB로 채움: 후보의 18%, 리뷰 많은 상위 300개는 66%

**실시간 소스** (2026-12-11 호출)
| 소스 | 접근·제한 | 항목 | 식별자 | 시각·시간대 | 결과 |
|---|---|---|---|---|---|
| Twitch `helix/streams` | 앱 토큰, 분당 800 ✅ | `game_id, game_name, viewer_count, started_at, language` | 방송 `id`, 게임 `game_id` (+ `igdb_id`) | UTC (`2026-12-10T14:56:59Z`) | ✅ 비게임 카테고리 (Just Chatting, Movie Night) 다수 → 매핑에서 제외 |
| SOOP `broad/list` | client_id, 페이지당 60 ✅ | `broad_no, broad_cate_no, total_view_cnt(문자열), broad_start, user_id` | `broad_no`, 카테고리 `broad_cate_no` | **시간대 없는 KST** (`2026-12-11 09:00:25`) | ✅ 전체 1,470개 방송 → 25회 호출로 전수. 숫자 변환·KST 부여 필요 |
| SOOP `broad/category/list` | 동일 | `cate_no, cate_name, child[]` | `cate_no` | - | ✅ 555개 (게임 외 카테고리 포함) |
| 치지직 `/open/v1/lives` · `/categories/search` | Client-Id·Secret 헤더, 20개씩 페이지 | `liveId, liveCategory, liveCategoryValue, categoryType (GAME·ETC), concurrentUserCount, openDate, channelId` / `categoryId, categoryValue` | `liveCategory` = 치지직 카테고리 ID (예: `Lethal_Company`) | `openDate`가 시간대 없는 KST → 수집 때 +09:00 붙여 UTC로 저장 | ✅ 200, 한글 이름은 `liveCategoryValue` (리썰 컴퍼니), `categoryType=ETC`(talk 등)는 게임이 아니라 제외 |
| Steam 앱 목록 | 키 ✅ | `appid, name, last_modified` | `appid` | Unix 시각 | ✅ 205,901개 |
| Steam 동접 `GetNumberOfCurrentPlayers` (12/16 호출) | 키 불필요 ✅ | `player_count, result` | 요청한 `appid` | 응답에 시각이 없음 → 수집기가 `polled_at`을 붙임 | ✅ R.E.P.O. 8,759명 (12/16 18:14 KST). 없는 게임은 `result=42`이고 `player_count`가 없음 → null로 저장 |
| Steam 리뷰 `GetAppReviews` | 키 불필요 ✅, 연속 호출하면 429 → 2.5초 간격 | `recommendation_id, voted_up, playtime_at_review(분), timestamp_created, language` | `recommendation_id` | Unix 시각 (UTC) | ✅ 멀티 게임 466개, 242,694건 |
| Mendeley 동접 이력 | 파일 | `Time, Playercount` (5분·1시간) | 파일명 = app_id | **UTC로 추정** (PUBG 최고 13시 = KST 22시) | ✅ 1,636개가 메인 데이터와 연결 |
| IGDB `external_games`·`multiplayer_modes` | Twitch 앱 토큰, 초당 4회, 500행씩 | `game, uid, external_game_source` / `onlinemax, onlinecoopmax, offlinemax, offlinecoopmax …` | IGDB `game` ↔ Steam `uid` (= app_id) | - | ✅ 멀티 게임 상위 300개 중 289개 연결, **최대 인원은 209개 (70%)만 있음**, 상위 1,000개는 58%, 5,000개는 35% |

**지난 데이터 처리**: 방송 시청자의 무료 과거 데이터는 없어 실시간 수집을 시작한 날부터 쌓는다. 12/16 현재 수집기는 시작 전이며, 12/17에 시작하면 12/24에 7일이 찬다. 그 전에는 최근 1시간 평균과 비교하고, 30일 추이는 쌓인 만큼만 보여 준다. 스팀 동접은 Mendeley 이력으로 판정 규칙을 미리 맞춘다.

### 3.3 원본 데이터

| 원본 | 저장 항목 | 식별자 · 중복 판단 | 시각 |
|---|---|---|---|
| `stream-viewers` (방송 3곳 공통) | `platform, stream_id, category_id, category_name, title, viewer_count, language, started_at, polled_at` + 12/20 더함 `channel_id, channel_name, thumbnail_url, adult` (방송 주소를 만드는 채널 값: Twitch 로그인 이름·치지직 채널 ID·SOOP 방송인 ID, 방송인 이름, 썸네일, 성인 방송 여부. 모르면 null) | (`platform`, `stream_id`, `polled_at`) | `polled_at` UTC, `started_at` 원본을 UTC로 변환 |
| `chat-counts` | `channel, game_id, minute, message_count` | (`channel`, `minute`) | 분 단위 UTC |
| `player-counts` | `app_id, player_count, polled_at` | (`app_id`, `polled_at`) | UTC |
| `reviews` | `app_id, recommendation_id, voted_up, playtime_at_review, timestamp_created, language` (본문·작성자 미저장) | `recommendation_id` | Unix → UTC |
| `prices` | `app_id, currency(KRW), initial, final, discount_pct, polled_at` | (`app_id`, `polled_at`) | UTC |
| `new-apps` | `app_id, name, last_modified` | `app_id` | UTC |
| `user-events` | `event_id, session_id, type, run_id, app_id, created_at` | `event_id` (UUID) | UTC |
| 보유 게임 배치 | `user_hash, app_id, playtime_forever, playtime_2weeks` + 유저 상태 | (`user_hash`, `app_id`) | 수집 시각 UTC |
| 매핑 표 `category_map` | `platform, category_id, category_name, is_game, app_id, igdb_id, method(auto/manual), confidence, updated_at` | (`platform`, `category_id`) | `updated_at` |
| 수집 기록 `collection_log` | `source, polled_at, status(ok/partial/fail), row_count` | (`source`, `polled_at`) | UTC |

**시간대 계약**: 저장은 모두 UTC, 날짜 파티션과 "오늘·어제·최근 7일"은 **KST 날짜** 기준, API 응답은 ISO 8601 `+09:00`.

**Kafka 메시지 (계약 ①)**: 토픽은 13개다 (12/20 `game-reviews`, `game-picks`, `game-chat` 더함). 위 표의 수집 원본 6개 (`stream-viewers`, `chat-counts`, `player-counts`, `reviews`, `prices`, `new-apps`), `user-events`, 그리고 Flink가 계산한 값을 Elastic에 넣기 전에 거치는 `game-stats`, `game-prices`, `live-streams` (12/19 더함. `live-streams`는 스팀 게임에 이어진 방송의 `stream-viewers` 줄 + `app_id`, key `platform:stream_id`. `game-prices`는 Flink가 가격을 지난 시간과 비교한 결과 `app_id, price_krw, initial_krw, discount_pct, discount_end_at, price_updated_at, sale_started, prev_discount_pct`, key `app_id`). `prices` 메시지에는 12/19에 `discount_end_at` (할인이 끝나는 시각, UTC)을 더함. 비율 `discount_pct`는 0~1. `reviews` 메시지 (12/20 수집 시작)의 `timestamp_created`는 UTC 문자열 (`2026-12-20T09:00:00Z`), `playtime_at_review`는 분, 받은 시각 `polled_at`을 더함, key는 `app_id`. `game-reviews`는 Flink가 낸 최근 평판 `app_id, recent_positive_ratio, recent_reviews_30d, reviews_updated_at`, key `app_id`. `game-picks`는 Flink가 `user-events`로 센 최근 7일 최종 선택 수 `app_id, final_picks_7d, picks_updated_at`, key `app_id` (12/20 더함). `game-chat`은 Flink가 `chat-counts`로 낸 게임마다 분당 채팅 수 `app_id, chat_per_min, chat_channels, chat_minute`, key `app_id` (12/20 더함). `chat-counts`의 `game_id`는 Twitch 카테고리 번호 (문자열), `minute`은 그 1분의 시작 (UTC). `new-apps`에는 12/20에 `polled_at`, `in_games` (공유 게임 데이터에 있으면 true)를 더함.

| 정한 것 | 내용 |
|---|---|
| 형식 | UTF-8 JSON, 메시지 하나에 한 건. 모르는 값도 필드를 빼지 않고 `null` |
| key | `stream-viewers` = `platform:category_id` · `user-events` = `session_id` · `chat-counts` = `game_id` · 나머지 = `app_id` |
| `category_id` | **문자열**. SOOP는 `00040297`처럼 0으로 시작해 숫자로 바꾸면 깨짐 ✅ |
| `polled_at` | 방송 목록을 한 바퀴 도는 동안은 모두 **시작한 시각 하나**를 씀. 시청자 합계는 같은 `polled_at`끼리만 더함 |
| `user-events` | Django가 PostgreSQL에 먼저 저장하고 발행. 발행에 실패해도 화면은 정상이고, `event_id`로 중복을 거름 |
| `user-events`의 `type` | `click`, `final_pick`, `final_pick_cancel`, `like`, `like_cancel`, `exclude`, `exclude_cancel`, `wish_add`, `wish_remove` |
| 취소 | 이벤트를 지우지 않고 취소 이벤트를 새로 보냄. 다른 게임으로 바꾸면 취소와 선택을 차례로 보냄 |
| 파티션 · 보관 | 토픽마다 3개 · 7일 🔸 |

```json
{ "platform": "soop", "stream_id": "283746512", "category_id": "00040297", "category_name": "R.E.P.O.",
  "title": "오늘도 레포", "viewer_count": 1240, "language": "ko",
  "started_at": "2026-12-17T02:10:25Z", "polled_at": "2026-12-17T03:05:00Z" }
```
```json
{ "event_id": "0f7c1f0e-6b1d-4c55-9a53-3f1f6f0e2a11", "session_id": "5a2e9d34-7c41-4e0b-8f7d-2b9c61d0e877",
  "type": "final_pick", "run_id": "b7e0d4c2-1f3a-4b5c-8d6e-7f8091a2b3c4", "app_id": 3241660,
  "created_at": "2026-12-20T12:08:00Z" }
```
(방송 번호, 제목, 시청자 수와 UUID는 예시)

### 3.4 가공 데이터

| 가공 데이터 | 항목 | 생성 시점 | 만드는 곳 |
|---|---|---|---|
| `game-stats` (1분) | `app_id, viewers{twitch, chzzk, soop}, viewer_ratio, players_now, player_ratio, chat_per_min, status(hot/stream/calm), recent_positive_ratio(최근 평판), final_picks_7d(최종 선택 − 취소), updated_at` | 1분마다 | Flink |
| 알림 | `app_id, type(sale_start/surge), value, detected_at` | 감지 즉시 | Flink |
| 일 집계 `game_daily` | `dt, app_id`, 플랫폼별 시청자 평균·최고, 동접 평균·최고, 새 리뷰, 긍정 비율, 최저가, 최대 할인 (열 이름은 3.7) | 매일 06:00 KST (전날) | Spark |
| 게임 문서 `game_docs` | `app_id, doc_text(이름·설명·태그·멀티 형태·최대 인원·한국어), doc_hash, updated_at` | 매일 (내용이 바뀐 게임만) | Spark · Python (A) |
| 게임 문서 벡터 | `app_id, doc_vector(1536), embedding_model` → Elastic `games` | 매일 (`doc_hash`가 바뀐 게임과 신작만) | GMS 임베딩 (A) |
| 같이 하는 게임 `coplay` | `app_id, other_app_id, pct(이 게임을 한 사람 중 다른 게임도 한 비율), base_pct(전체 비율), lift, n_both(둘 다 한 사람), sample(이 게임을 한 사람)` | 1회 (보유 게임 갱신 시) | Spark (B) |
| 취향 요약 | 좋아한 게임 10개와 시간, 자주 나온 태그, 취향 벡터 (좋아한 게임 문서 벡터의 평균) | 플레이어 등록 시 | Django |
| (실험) 상호작용 `interactions` | `user_key, app_id, source(owned/kozyriev), liked, playtime_h, split(train/valid/test)` | 실험할 때 1회 | Python (A, 공유 데이터로) |
| (실험) 학습 피처 | `user_key, app_id, svd_sim, tag_sim, review_count, positive_ratio, label` (+ 비선호 예시) | 실험할 때 1회 | Python |
| 추천 결과 | 3.5 ERD `rec_run`, `rec_item` | 추천할 때 | Django |

**기준값**
- 좋아한 게임 = 1시간 이상 했고, 플레이 시간이 그 게임의 중앙값 이상 🔸. 중앙값은 학습용 사용자 (4.8)가 1시간 이상 한 기록으로 구하고, 그런 사람이 20명보다 적은 게임은 2시간 이상이면 좋아한 것으로 봄 🔸. 평가와 취향 요약에 같은 기준을 씀
- "뜨는 게임" (`status`): 시청자 배율 1.5 이상이고 동접 배율 1.2 이상이면 `hot`, 시청자만 1.5 이상이면 `stream`, 나머지는 `calm` 🔸. 배율은 평소 (**최근 3일** 평균. 3일이 쌓이기 전에는 최근 1시간 평균) 대비. 12/19에 7일에서 3일로 바꿈 (6.5)
- "같이 하는 게임"은 1시간 이상 플레이한 사람으로 계산하고, 비율만 보지 않고 전체 사용자와 비교한 배율(lift)을 함께 씀. 표본의 49%가 한 Left 4 Dead 2처럼 원래 유명한 게임이 어디에나 나오는 것을 막음
- "같이 하는 게임"은 학습용 사용자 16,166명으로 만들고, 한 사람이 20명 이상인 게임 9,301개마다 추천 후보를 최대 100개 남김 (둘 다 한 사람 10명 이상, lift 1 초과 🔸, 약 82만 행 ✅). 남기는 순서는 `pct × log2(lift)`. lift만으로 줄을 세우면 R.E.P.O.에서 PEAK가 233등으로 밀리고, 이 순서로는 1등 ✅
- 최신 수치 (동접·시청자·가격)는 임베딩하지 않고 검색할 때 근거로 붙임
- (실험) 리뷰한 게임의 73~83%가 "좋아함"이므로, 유저마다 기록이 없는 게임 4~10개를 비선호 예시로 뽑음 🔸

### 3.5 ERD (PostgreSQL · 서비스 원본)

```mermaid
erDiagram
  app_session ||--o{ player : "등록"
  app_session ||--o{ party : "만듦"
  app_session ||--o{ user_event : "남김"
  app_session ||--o{ wishlist : "찜"
  party ||--|{ party_member : "포함"
  player ||--o{ party_member : "참여"
  player ||--o{ player_game : "보유"
  player ||--o{ manual_pref : "직접 입력"
  party ||--o{ rec_run : "파티 추천"
  player ||--o{ rec_run : "개인 추천"
  rec_run ||--|{ rec_item : "결과"
  rec_run ||--o{ user_event : "대상"
  game ||--o{ player_game : ""
  game ||--o{ rec_item : ""
  game ||--o{ wishlist : ""
  game ||--o{ category_map : "매핑"
  rec_config ||--o{ rec_run : "사용"

  app_session {
    uuid session_id PK
    varchar steam_id64 UK "null 가능, 같은 계정은 기존 세션을 이어 씀"
    timestamptz created_at
    timestamptz last_seen_at
  }
  player {
    uuid player_id PK
    uuid session_id FK
    varchar source "steam | manual"
    varchar steam_id64 "null 가능"
    varchar display_name
    boolean is_private
    timestamptz fetched_at
  }
  player_game {
    uuid player_id PK,FK
    int app_id PK,FK
    int playtime_min
    int playtime_2weeks_min
  }
  manual_pref {
    uuid player_id PK,FK
    varchar kind PK "genre | platform"
    varchar value PK
  }
  party {
    uuid party_id PK
    uuid session_id FK
    smallint size "2~8"
    jsonb filters
    timestamptz created_at
  }
  party_member {
    uuid party_id PK,FK
    uuid player_id PK,FK
    smallint seat UK "party_id와 묶어 UK"
  }
  rec_run {
    uuid run_id PK
    uuid party_id FK "개인이면 null"
    uuid player_id FK "파티면 null"
    jsonb filters "이번에 쓴 조건"
    varchar config_version FK
    varchar llm_status "pending | done | fallback"
    timestamptz created_at
  }
  rec_item {
    uuid run_id PK,FK
    int app_id PK,FK
    smallint search_rank "후보 1~50"
    smallint final_rank "1~10, 고르지 않은 후보는 null"
    jsonb member_fit "멤버별 상위 %"
    int extra_cost_krw
    jsonb facts "건넨 근거 f1~f6"
    text reason
    jsonb reason_facts "이유에 쓴 근거 번호"
    varchar reason_source "llm | simple"
  }
  user_event {
    uuid event_id PK
    uuid session_id FK
    uuid run_id FK "null 가능"
    int app_id FK "null 가능"
    varchar type "값은 3.3의 type"
    timestamptz created_at
    int user_id FK "null 가능. 로그인한 채로 고르면 계정 (12/22 더함, Kafka 메시지에는 없음)"
  }
  wishlist {
    uuid session_id PK,FK
    int app_id PK,FK
    timestamptz created_at
  }
  game {
    int app_id PK
    varchar name
    date release_date
    int igdb_id "null 가능, 여러 게임이 같은 값일 수 있음"
    smallint max_players "IGDB, null 가능"
    boolean is_multiplayer
    timestamptz updated_at
  }
  category_map {
    varchar platform PK "twitch | chzzk | soop"
    varchar category_id PK
    varchar category_name
    boolean is_game "null = 확인 전"
    int app_id FK "null = 스팀에 없음"
    int igdb_id "null 가능"
    varchar method "auto | manual"
    numeric confidence "0~1"
    timestamptz updated_at
  }
  collection_log {
    varchar source PK
    timestamptz polled_at PK
    varchar status "ok | partial | fail"
    int row_count
  }
  rec_config {
    varchar version PK
    varchar rank_method "rag | svd_hgb"
    varchar embedding_model
    varchar llm_model "null이면 검색만"
    varchar prompt_version
    numeric lambda
    numeric tau
    numeric recall50
    numeric ndcg10
    boolean is_default
    timestamptz created_at
  }
```

- 원본: `app_session, player, player_game, manual_pref, party, party_member, user_event, wishlist` (사용자 입력·외부 API 그대로)
- 가공: `rec_run, rec_item` (추천 결과), `game, category_map` (배치가 만든 기준 데이터), `collection_log` (수집기가 한 바퀴 돌 때마다 남기는 기록), `rec_config` (추천 설정과 평가 결과. 기본과 실험을 같은 표에 남기고, 서비스는 `is_default`인 것만 씀)

**매핑 표 규칙 (계약 ⑥)**: 방송 카테고리를 스팀 게임에 잇는 `category_map`은 B가 만들고 A는 읽기만 한다.

| 상태 | `is_game` | `app_id` | 처리 |
|---|---|---|---|
| 스팀 게임 | true | 있음 | 트렌드 집계, 추천 근거에 씀 |
| 스팀에 없는 게임 (LoL, 발로란트) | true | null | 원본만 남기고 트렌드와 추천에서 뺌 |
| 게임이 아님 (Just Chatting) | false | null | 원본만 남김 |
| 확인 전 | null | null | 원본만 남기고 확인 목록에 올림 |

| platform | category_id | category_name | app_id | igdb_id | method |
|---|---|---|---|---|---|
| twitch | `1294658629` | R.E.P.O. | 3241660 | 332780 | auto |
| soop | `00040297` | R.E.P.O. | 3241660 | 332780 | auto |
| soop | `00040162` | 리썰 컴퍼니 | 1966720 | 212089 | manual |
| chzzk | `Lethal_Company` | 리썰 컴퍼니 | 1966720 | 212089 | auto |

- 자동: Twitch는 `igdb_id`로 잇고, SOOP·치지직은 공백과 기호를 뺀 이름으로 잇는다 (치지직은 영어 ID도 씀). 한 `igdb_id`에 스팀 게임이 여럿이면 리뷰가 가장 많은 추천 후보를 고른다
- 자동으로 되는 범위 ✅: Twitch 인기 200개 중 135개가 스팀 게임에 이어짐 (추천 후보 96개). SOOP는 카테고리 555개 중 104개뿐이라 시청자 상위부터 손으로 채운다
- 손으로 고친 값은 `mapping/category_map_manual.csv` (Git)에 두고, 자동 결과보다 항상 먼저 쓴다. A도 이 파일에 줄을 더할 수 있다
- 별칭: 이어진 카테고리 이름을 `games.aliases`에 넣어 "리썰 컴퍼니"로도 Lethal Company를 찾게 한다
- Flink는 이 표를 10분마다 다시 읽는다
- 만드는 코드: `python -X utf8 -m batch.category_map` (PostgreSQL `category_map`과 `data/clean/category_map/`에 씀, `games.aliases`도 고침). 12/19 ✅ 카테고리 3,236개. 시청자 기준으로 스팀 게임에 이어진 비율은 Twitch 54%, 치지직 64%, SOOP 12% (SOOP는 LoL·스타크래프트·서든어택처럼 스팀에 없는 게임이 많음). 확인 전은 각 1~5%
- 사람이 볼 목록: `data/clean/category_map/review_top.csv` (시청자 많은 순 200개. 확인 전, 스팀에 없다고 나온 게임, 이름이 같은 게임 여럿 중 고른 것)
- **12/20 손 확인 ✅** (박상범): 12/19~20 시청자 상위 200개 카테고리 (플랫폼 시청자의 87~96%)를 봄. 손 매핑 32줄을 더함 (모두 47줄): 잘못 이어진 것 2개 (치지직 `드라마`·`배구`는 같이보기 방송이라 게임 아님), 빠진 스팀 게임 17개 (치지직 PUBG·오버워치·더 쿼리, Twitch Warzone·AoE II 등, 🔸 3개는 note에 적음), 게임 아님 11개, 스팀에 없음 2개. SOOP 시청자가 스팀 게임에 적게 이어지는 것은 대부분 롤·스타·FC 온라인 (스팀에 없음)과 토크·버추얼 (게임 아님)이라 맞는 결과다
- Twitch는 IGDB에 없는 카테고리를 이름으로 잇지 않는다 (Poker, Art 같은 방송이 같은 이름 게임에 붙어서). 한국 상점에 없는 게임 (로스트아크, 메이플스토리, 패스 오브 엑자일 2)도 스팀 `app_id`로 잇는다

### 3.6 검색 색인 (Elasticsearch)

| 색인 | 문서 ID | text (검색) | keyword (필터) | date (기간) | 숫자 | 동기화 기준 | 삭제 처리 |
|---|---|---|---|---|---|---|---|
| `games` | `app_id` | `name`, `aliases`, `description`, `doc_text` | `tags, genres, platforms, languages, name.raw` | `release_date, info_updated_at, price_updated_at, doc_updated_at` | `max_players, price_krw, discount_pct, review_count, positive_ratio` + 벡터 `doc_vector` (1536차원, 코사인) | 하루 1회 바뀐 게임만 부분 갱신, 가격은 1시간마다 (맡은 필드는 아래 표) | 상점에서 사라진 게임은 일 배치에서 삭제 |
| `coplay` | `app_id` | - | `app_id` | `updated_at` | `others[] {app_id, pct, base_pct, lift, n_both}`, `sample` | 보유 게임 통계를 다시 만들 때 전체 교체 (별칭) | 교체 때 빠짐 |
| `game-stats` | `app_id` | - | `status` | `updated_at` | `viewers.*, viewer_ratio, players_now, player_ratio, chat_per_min, recent_positive_ratio, final_picks_7d` | Flink 1분 upsert | 24시간 갱신 없는 문서는 `status=stale`. 최종 선택만 있는 게임은 `status`, `updated_at` 없이 문서가 생김 (12/20) |
| `game-stats-ts-YYYY.MM.DD` | `app_id`+분 | - | `app_id` | `ts` | 위와 같음 | Flink 1분 | 30일 지나면 색인 삭제 |
| `game-daily` | `app_id`+`dt` | - | `app_id` | `dt` | `game_daily` 항목 | Airflow 매일 (Spark 결과 적재, 같은 날짜 덮어씀) | 90일 보관 |
| `live-streams` | `platform`+`stream_id` | `title` | `platform, app_id, language, channel_id, channel_name, adult` (12/20 뒤 셋 더함, `thumbnail_url`은 저장만) | `started_at, polled_at` | `viewer_count` | 5분 폴링마다 upsert | `polled_at`이 10분 넘은 문서 삭제 (방송 종료) |
| `alerts` | `app_id`+`type`+`dt` | - | `type, app_id` | `detected_at` | `value` | 감지 즉시 | 7일 지나면 삭제 |

**`games` 색인 필드 나누기 (계약 ②)**: 한 문서를 두 사람이 나눠 쓴다. 자기 필드만 고쳐 서로 덮어쓰지 않는다.

| 쓰는 사람 | 필드 | 주기 |
|---|---|---|
| B (Spark) | `name, aliases, description, tags, genres, platforms, languages, release_date, is_free, online_coop, online_pvp, local_multi, max_players, review_count, positive_ratio, info_updated_at` + 12/19에 더함: `name_en`, `header_image`, `korean` (한국어 지원, A의 필터가 씀), `is_candidate` (추천 후보 24,274개. 색인에는 공유 데이터의 게임 256,632개가 모두 있으니 후보만 볼 때 `term is_candidate: true`) | 하루 |
| B (Flink) | `price_krw, discount_pct, price_updated_at` + 12/22 더함 `initial_krw` (할인 전 가격), `discount_end_at` (할인이 끝나는 시각 UTC, 할인 중이 아니면 null) | 1시간 |
| A (임베딩) | `doc_text, doc_hash, doc_vector, embedding_model, doc_updated_at` | 하루, `doc_hash`가 바뀐 게임만 |

- 색인은 B가 만들고 둘 다 별칭 `games`로만 접근한다 (실제 색인은 `games-v1`). 삭제도 B가 한다
- 쓸 때는 `_update` + `doc_as_upsert`만 쓴다. 문서를 통째로 바꾸는 `index` 요청은 상대 필드를 지우므로 쓰지 않는다
- 벡터는 `dense_vector`, 1536차원, 코사인. 임베딩 모델을 바꾸면 `games-v2`를 새로 만들고 별칭만 옮긴다
- 게임 문서 `doc_text`는 이름 · 짧은 설명 · 태그 · 함께하기 (온라인 협동, 최대 인원) · 한국어 지원 순서로 적는다. 가격·리뷰 수·동접처럼 바뀌는 값은 넣지 않는다
- 한국어 검색은 nori 형태소 분석기를 쓴다 🔸
- 매핑 파일: `infra/elasticsearch/games-v1.json`, `coplay.json`. 넣는 코드: `python -X utf8 -m batch.games_index`, `python -X utf8 -m batch.coplay` (Spark 정제 전까지 공유 데이터로 넣음, 12/19 ✅ games 256,632건 · coplay 9,301건). 12/20부터 `coplay`는 Spark `/clean/coplay`에서 넣는다 (3.7, 색인 `coplay-20261220`, 결과는 같음)
- `tags`는 한국어 태그 (공유 데이터 `tags_ko`), 비율 (`positive_ratio`, `discount_pct`)은 0~1. `aliases`에는 영어 이름과 매핑 표에 이어진 방송 카테고리 이름 (예: 리썰 컴퍼니)이 들어간다 (12/19 ✅ 1,568개 게임). "레포" 같은 줄임말은 아직 없다

**`game-stats` 색인 (12/19 B가 만듦 ✅)**: Flink 작업 `streaming/game_stats.py`가 Kafka `game-stats`에 내고, `streaming/game_stats_loader.py`가 색인에 넣는다 (Docker `flink-submit`, `game-stats-loader`가 알아서 올림). 별칭 `game-stats` (실제 색인 `game-stats-v1`), 매핑 `infra/elasticsearch/game-stats.json`, `game-stats-ts.json`
- 12/19에 더한 항목: `viewers_now` (세 플랫폼 합), `viewer_ratios{twitch, chzzk, soop}` (플랫폼별 배율, 5.3 API 예시의 플랫폼별 값), `players_at` (동접을 잰 시각. 동접은 게임에 따라 5분·1시간·하루마다 잼), `baseline` (`3d`/`1h`)
- `viewers.{플랫폼}`이 null이면 수집을 시작한 뒤 그 플랫폼에서 이 게임 방송을 본 적이 없다는 뜻. 본 적이 있는데 지금 방송이 없으면 0. Twitch는 시청자 상위 1,000개 방송만 모은다
- `viewer_ratio`는 플랫폼별 배율의 평균인데, 평소 시청자가 20명보다 적은 플랫폼은 뺀다 🔸 (2명 → 20명이 10배로 튀어서). 뺄 것밖에 없으면 null
- 배율의 평소 값에서 지금 값은 뺀다. 평소가 없거나 0이면 배율은 null이고 `status`는 `calm`
- `updated_at`은 문서에 쓰인 가장 늦은 수집 시각 (`polled_at`). 수집 후 약 40초 안에 들어온다 ✅
- `recent_positive_ratio`는 12/20부터 채운다 (아래 리뷰). `chat_per_min`은 12/20부터 채운다 (아래 채팅 수). `game-stats` 메시지에는 늘 null로 들어가고 (다른 흐름이 채움), 색인 문서에 없으면 null로 읽으면 된다. `final_picks_7d`는 12/20부터 `user-events`로 채운다 (아래 많이 고르는 게임)

**가격과 할인 시작 (12/19 B가 만듦)**: 수집기 `collectors/prices.py`가 매시 10분에 추천 후보 24,274개의 한국 상점 가격을 받는다 (`IStoreBrowseService/GetItems`, 100개씩). Flink 흐름 `streaming/prices_job.py`가 지난 시간과 비교해 `game-prices`로 내고, `game_stats_loader.py`가 `games`의 `price_krw, discount_pct, price_updated_at` (12/22부터 `initial_krw, discount_end_at`도)을 고친다. 가격을 모르면 (출시 전 등 null) 이전 가격을 둔다
- `alerts` 색인 (별칭, 실제 `alerts-v1`, 매핑 `infra/elasticsearch/alerts.json`): 지난 시간 할인 0 → 이번 할인 > 0이면 `type = sale_start`, `value` = 할인율. 문서 ID `app_id-sale_start-한국날짜`라 하루에 한 번. 더한 항목 `price_krw, initial_krw, discount_end_at`. 처음 본 게임은 알리지 않는다
- 급상승 `surge` 🔸: `game-stats` 상태가 `hot`이 아니었다가 `hot`이 되면 (Flink가 `game-stats` 메시지에 더한 항목 `surge_started: true`). `value` = `viewer_ratio`, 더한 항목 `viewers_now, players_now, player_ratio`. 하루에 한 게임 한 번 (문서 ID `app_id-surge-한국날짜`)

**`live-streams` 색인 (12/19 B가 만듦 ✅)**: Flink 흐름 `streaming/live_streams_job.py`가 방송마다 매핑 표로 `app_id`를 붙여 Kafka `live-streams`로 내고, 적재기가 색인 (별칭, 실제 `live-streams-v1`, 매핑 `infra/elasticsearch/live-streams.json`, 제목은 nori)에 넣는다

**Flink 작업은 2개 (12/20)**: `game-stats` (`game_stats.py`)와 `side` (`side_jobs.py`, 가격 비교와 방송 목록을 한 작업으로). 작업마다 파이썬 프로세스가 따로 떠서 메모리 때문에 합쳤다. `flink-submit`이 둘 다 지켜본다

**리뷰와 최근 평판 (12/20 B가 만듦)**: 수집기 `collectors/reviews.py` (10분마다, `IUserReviewsService/GetAppReviews`, 2.5초 간격, 한 바퀴 요청 200번).
- 동접 1~50위는 매 바퀴, 51~550위는 1시간에 한 번씩 새 리뷰를 받는다. 남은 요청으로 처음 보는 게임의 지난 30일 리뷰를 채운다 (550개를 다 채우는 데 몇 시간 🔸)
- Flink 흐름 `reviews` (`streaming/reviews_job.py`, side 작업 안): 게임마다 최근 30일 긍정 비율. 리뷰가 10개보다 적으면 null 🔸. 같은 리뷰는 한 번만 센다. 하루마다 다시 낸다
- 적재기가 `game-stats`의 `recent_positive_ratio, recent_reviews_30d` (더함), `reviews_updated_at` (더함)만 고친다. 리뷰만으로 `game-stats` 문서를 만들지 않는다
- 일 집계 `game_daily.new_reviews, positive_ratio` = 그날 (한국 날짜) 쓴 리뷰 수와 추천 비율. 받지 않는 게임 (동접 550위 밖)과 그날 리뷰가 없는 게임은 null. `/clean/reviews`는 리뷰를 쓴 날짜로 나눈다
- 30일치 상태는 Flink 체크포인트에 있다. Kafka는 7일만 보관해서, 체크포인트 없이 처음부터 다시 올리면 7일치로 다시 시작한다 🔸

**많이 고르는 게임 (12/20 B가 만듦)**: Flink 흐름 `picks` (`streaming/picks_job.py`, 셈은 `pick_logic.py`, side 작업 안)가 `user-events`의 `final_pick`, `final_pick_cancel`만 읽어 게임마다 최근 7일 최종 선택 수를 `game-picks`로 내고, 적재기가 `game-stats`의 `final_picks_7d, picks_updated_at` (더함), `name`을 고친다.
- 선택 하나 = 같은 `session_id`, `run_id`에서 그 게임을 고른 것. 같은 선택에 이벤트가 또 오면 `created_at`이 더 늦은 것이 이긴다 (선택 → 취소 → 다시 선택 = 1). 같은 이벤트가 다시 와도 두 번 세지 않는다
- 최근 7일 = 한국 날짜로 오늘 포함 7일. 한국 자정에 하루씩 밀어 수가 바뀐 게임만 다시 낸다. 다 취소되면 0 (null 아님)
- 이벤트가 오고 약 10초 안에 `game-stats`에 들어간다 ✅ (시험 토픽으로 잼, 12/20). 홈은 1분 안에 바뀌면 된다
- 방송·동접이 없는 게임도 홈에 나와야 해서 문서를 만든다 (upsert). 그런 문서에는 `status`, `updated_at`이 없고, 방송이 끊겨 `stale`이 된 문서에도 `final_picks_7d`는 맞다. 홈 쿼리는 `final_picks_7d > 0`으로만 거른다
- 시험할 때는 `picks_job.py --test`로 따로 올려 `user-events-test` → `game-picks-test`만 쓴다. 실제 `user-events`에 가짜 선택을 넣지 않는다 (실제 선택이 추천 평가의 정답이 됨)

**새 앱 (12/20 B가 만듦)**: 수집기 `collectors/new_apps.py`가 매일 05:30 KST에 `IStoreService/GetAppList` (키, 공식)로 지난번 뒤에 바뀌거나 새로 생긴 스팀 게임 (DLC·소프트웨어 빼고)을 받아 `new-apps`로 보낸다 → HDFS `/raw/new_apps`.
- 줄: `app_id, name, last_modified` (스팀이 그 앱 정보를 마지막으로 고친 시각, UTC) + `polled_at`, `in_games`. `in_games = false`면 공유 게임 데이터 (25.6만 개)에 없는 게임이다. 출시 전 게임 (상점 페이지만 있음)도 들어 있다
- 다 받았을 때만 기준 시각을 옮긴다 (`data/live/new_apps_state.json`). 실패하면 다음 날 같은 기준으로 다시 받는다
- 첫 실행 (12/20, 지난 7일) ✅: 16,775개를 2초에 받음, 그중 `in_games = false` 3,453개. Kafka 16,775건 ✅. 수집기 메모리 45MB
- 신작을 게임 문서로 만들려면 설명·태그가 더 필요하다 (상점 정보). 이 목록으로 무엇을 다시 임베딩할지는 A가 정한다

**채팅 수 (12/20 B가 만듦)**: 수집기 `collectors/twitch_chat.py`가 Twitch 공식 채팅 (IRC, 읽기 전용 익명 접속)에 상시 붙어 채널마다 1분 메시지 수만 센다. 내용과 보낸 사람은 저장하지 않는다. 치지직·SOOP 채팅은 범위 밖이다.
- 채널: 방송 수집기의 최근 Twitch 바퀴에서 스팀 게임 방송을 시청자 많은 순으로 200개, 게임마다 5개까지 🔸. 5분마다 다시 고른다. 들어가기는 Twitch 한도 (10초에 20번) 안에서 0.6초에 하나 (200개에 2분)
- 1분 내내 들어가 있던 채널만 줄을 낸다 (메시지가 없으면 0). 중간에 들어왔거나 연결이 끊긴 1분은 내지 않는다 (모름과 0을 구분)
- Flink 흐름 `chat` (`streaming/chat_job.py`, side 작업 안): 매핑 표로 `app_id`를 붙여 게임마다 1분 합을 `game-chat`으로 내고, 적재기가 `game-stats`의 `chat_per_min, chat_channels` (센 채널 수, 더함), `chat_minute` (그 1분, 더함)만 고친다. 지켜보던 채널이 3분 동안 없으면 `chat_per_min`을 null로 바꾼다
- `chat_per_min`은 그 게임의 모든 채팅이 아니라 **지켜본 채널 (최대 5개)의 합**이다. 게임끼리 크기를 비교하는 데 쓰고, 정확한 총량으로 읽지 않는다 🔸
- 1분이 끝나고 약 25초 안에 `game-stats`에 들어간다 ✅ (12/20 잼). 채널 200개에서 1분 메시지 합 약 3,200~3,600개, 값이 들어간 게임 약 107개 (12/20 저녁)
- 부하 (12/20 잼 ✅): 수집기 메모리 40MB, CPU 코어 하나의 0.4%. 매핑 표는 파일이 바뀔 때만 따로 띄운 파이썬이 읽는다
- 파일 `data/live/chat_counts/dt=/hour=.jsonl` (minute의 한국 시각) → Kafka `chat-counts` → HDFS `/raw/chat_counts`. 건수 대조 (4.6)에도 넣었다

**일 배치 (12/20 B가 만듦 ✅)**: Airflow DAG 2개 (`dags/data/`).
- `raw_to_hdfs` (매시 20분): `batch/raw_to_hdfs.py`가 수집기 파일을 `/raw/{source}/dt=/hour=HH/part-0.jsonl.gz`로 올린다. 같은 시간은 같은 경로에 덮어써서 중복이 없다. `collection_log`도 `/raw/collection_log/`에
- `daily_batch` (매일 06:00 KST, dt = 전날): `upload_raw` → `spark_clean` (`batch/daily_clean.py`, Airflow 안에서 `local[2]`) → `load_game_daily` (`batch/load_game_daily.py`). 실패하면 3번 다시
- `/clean/stream_viewers`, `/clean/player_counts`, `/clean/prices`, `/clean/game_daily` (dt 파티션, 그날만 덮어씀). 단계별 건수는 `/checks/daily_clean/dt=`
- `game_daily` 시청자 = 매핑 표로 스팀 게임에 이어진 방송만, 수집기가 ok로 돈 바퀴 수로 나눈 평균 (방송 없던 바퀴는 0, 하루 내내 안 돈 플랫폼은 null). `new_reviews`, `positive_ratio`는 아래 리뷰 참고 (12/20부터)
- 색인 `game-daily` (실제 `game-daily-v1`, 매핑 `infra/elasticsearch/game-daily.json`, 문서 ID `app_id-YYYY-MM-DD`). 같은 날짜를 다시 넣으면 덮어쓰고 그날 빠진 게임은 지운다. 90일 지나면 지운다
- 12/19 확인 ✅: Spark 26초, `game_daily` 24,566행 = 색인 24,566건, 시청자 상위 300개 게임의 플랫폼별 평균·최고가 수집 파일로 직접 계산한 값과 같음
- 메모리 (12/20 잼 ✅): HDFS 약 1GB, Airflow 스케줄러 0.75GB (Spark가 도는 동안 최고 1.8GB), Airflow 화면 0.85GB. 화면은 볼 때만 켠다: `docker compose --profile batch up -d airflow-webserver` → http://127.0.0.1:8082
- 스팀 게임에 이어진 방송만 넣는다 (매핑 표 계약 ⑥. 12/19 21:05 바퀴 3,407개, 파일과 플랫폼별로 같음 ✅). 필드는 `stream-viewers`와 같고 `app_id`를 더함
- `polled_at`이 10분 넘은 방송은 1분마다 지운다 (끝난 방송). 수집이 멈추면 10분 뒤 목록이 빈다 → 화면은 지연 안내

### 3.7 장기 보관 (HDFS)

| 경로 | 날짜 기준 | 형식 | 같은 날짜를 다시 만들 때 | 읽는 곳 |
|---|---|---|---|---|
| `/raw/{source}/dt=YYYY-MM-DD/hour=HH/` (source: `stream_viewers/{twitch,chzzk,soop}`, `chat_counts`, `player_counts`, `reviews`, `prices`, `new_apps`, `user_events`) | 수집 시각의 KST 날짜 | JSON Lines (gzip) | 원본은 덧붙이기만 함 (재수집해도 중복은 `/clean`에서 제거) | Spark 정제 |
| `/raw/static/{dataset}/v=YYYYMMDD/` (Kaggle, UCSD, Mendeley, IGDB, 앱 목록, 보유 게임 배치) | 받은 날 | 원본 그대로 | 새 버전 경로로 저장 | Spark |
| `/clean/{table}/dt=YYYY-MM-DD/` (`game_daily`, `reviews`, `player_counts`, `stream_viewers`, `user_events`, `games_dim`, `owned_games`, `coplay`, `game_docs`) | KST 날짜 | Parquet | **파티션 덮어쓰기** | 게임 문서 임베딩, `game-daily` 색인 적재 → 트렌드 7일·30일 화면 |
| `/experiments/svd_hgb/v=YYYYMMDD/` (상호작용, 피처, 평가 결과) | 실험한 날 | Parquet | 같은 버전 덮어쓰기 | 실험 학습·평가. 서비스는 읽지 않음 (12/22 실험은 HDFS 없이 `data/`로 돌려 이 폴더는 비어 있음) |

**`/clean` 표의 열 (계약 ③)**: 두 사람이 함께 쓰는 표만 적는다.

| 표 | 열 | 쓰는 사람 → 읽는 사람 |
|---|---|---|
| `games_dim` | `app_id int, name string, description string, tags array<string>, genres array<string>, release_date date, platforms array<string>, languages array<string>, is_free boolean, online_coop boolean, online_pvp boolean, local_multi boolean, max_players int, price_krw int, discount_pct double, review_count int, positive_ratio double, is_candidate boolean` | B → A (게임 문서) |
| `owned_games` | `user_hash string, app_id int, playtime_min int, playtime_2weeks_min int, playtime_known boolean, split string` (`train`/`valid`/`test`, 4.8) | B → A (평가·실험), B (통계) |
| `coplay` | `app_id int, other_app_id int, pct double, base_pct double, lift double, n_both int, sample int` | B → A (후보 검색, 근거 f4) |
| `game_docs` | `app_id int, doc_text string, doc_hash string, updated_at timestamp` | A → A (임베딩) |
| `user_events` | `event_id string, session_id string, type string, run_id string, app_id int, created_at timestamp` (12/20 더함. `dt` = `created_at`의 한국 날짜, `event_id`로 한 번만) | B → A (실제 최종 선택 = 평가 정답) |
| `game_daily` | `dt date, app_id int, viewers_avg_{twitch,chzzk,soop} double, viewers_peak_{twitch,chzzk,soop} int, players_avg double, players_peak int, new_reviews int, positive_ratio double, min_price_krw int, max_discount_pct double` | B → B (트렌드 API) |

- `/raw`의 한 줄은 Kafka 메시지 그대로다
- **`user_events` 쌓기 (12/20 B ✅)**: `user-events`는 수집기 파일 없이 Django가 Kafka로 바로 보내므로, `batch/kafka_to_hdfs.py`가 Airflow `raw_to_hdfs` (매시 20분, 작업 `upload_kafka`)에서 Kafka 메시지 시각의 한국 시간마다 `/raw/user_events/dt=/hour=/part-0.jsonl.gz`로 옮긴다. 그 시간을 다시 읽어 덮어쓰므로 중복이 없고, 최근 3시간은 매번, 그보다 오래된 시간은 없을 때만 (Kafka 보관 6일 반 안) 올린다. 메시지가 없는 시간은 파일이 없다
  - `/clean/user_events`는 `daily_batch`의 Spark가 만든다. 앞뒤 하루의 `/raw`까지 읽어 `created_at`의 한국 날짜가 그날인 것만, `event_id`로 한 번만 남긴다. `created_at`은 `Z`, `+00:00`, 소수점 초를 모두 읽는다 ✅ (시험 토픽으로 확인, 12/20)
  - 건수 대조 (4.6)에 `user_events` (Kafka → HDFS)를 더했다. 지금은 A가 아직 보내지 않아 0 = 0
- 공유 데이터와 스팀 응답의 긍정 비율·할인율은 0~100 정수다. B가 `/clean`과 색인에 넣을 때 100으로 나눠 0~1로 맞춘다
- **`games_dim`, `owned_games`, `coplay` 만든 상태 (12/20 B ✅)**: `batch/static_clean.py` (Spark), Airflow `static_clean` (손으로 켬: 원본 올리기 → Spark → `coplay` 색인). 공유 데이터를 `/raw/static/{games, games_text, owned_games}/v=20261216/`에 그대로 올리고, `/clean/{games_dim, owned_games, coplay}/dt=2026-12-20/`에 쓴다. Spark 36초 (`local[2]`)
  - 건수 ✅: `games_dim` 256,632 (후보 24,274), `owned_games` 5,001,361 (원본과 같음), `coplay` 823,340행·게임 9,301개
  - `owned_games.split`은 user_hash 앞 8자리 규칙 (계약 ⑦). 사용자 22,501명 모두 `reco/make_eval_set.py`의 `split_of`와 같다 ✅ (test 2,201, valid 2,217, train 18,083명. 플레이 시간이 공개된 학습용은 16,166명)
  - `coplay`는 `batch/coplay.py`와 같은 규칙. 사용자마다 게임 짝을 그대로 만들면 18억 쌍이라, 사용자 × 게임 행렬을 한 번 만들어 나눠 주고 A 게임 400개 묶음 (24개)마다 Spark 작업이 곱셈으로 센다. pandas 계산과 823,340행이 모두 같다 ✅. 100등 경계에서 점수가 같을 때 순서를 app_id 순으로 고정했다 (12/19 색인과 8행 다름)
  - `games_dim`에 더한 열: `name_en, korean, header_image, price_updated_at`. 가격 (`price_krw`, `discount_pct`)은 `/clean/prices`에 있으면 가장 최근 수집값 (후보 24,271개), 없으면 공유 데이터 값. 비율은 0~1
  - 보유 게임은 다시 모으지 않으므로 (CLAUDE.md) 매일 돌리지 않는다. 게임 정보가 바뀌는 일 배치는 새 게임 수집기가 생기면 붙인다
- HDFS가 준비되기 전에는 A가 팀 공유 데이터 (`data/`에 푼 것)로 먼저 시작한다: `games_dim`은 `01_games/games` (태그는 `tags_ko`, 설명은 `games_text`), `owned_games`는 `02_owned_internal/owned_games` (플레이 시간은 둘 다 분)

### 3.8 누락·실패 시 처리

| 상황 | 처리 |
|---|---|
| 방송 카테고리가 매핑 표에 없음 | `is_game = null`로 표에 추가하고 원본 저장, 트렌드 집계에서 제외, 하루 1회 미매핑 상위 목록을 사람이 확인 후 매핑 → 다음 일 집계부터 반영 |
| 스팀에 없는 게임 (LoL, 발로란트 등) | `is_game = true`, `app_id = null` → 원본만 남기고 트렌드와 추천에서 뺌 (통계를 모두 `app_id`로 모으므로) |
| 수치가 문자열 (SOOP `total_view_cnt`) | 숫자 변환 실패 시 해당 행만 `viewer_count=null`, 원본 보존 |
| IGDB 최대 인원 없음 (추천 후보의 82%, 리뷰 많은 상위 300개의 34%) | 스팀 카테고리 (Multi-player·Co-op·Online PvP)로 멀티 여부만 판단하고, 인원 필터에서는 "인원 정보 없음"으로 함께 보여 줌 (빼지 않음). |
| 프로필 비공개 / 플레이 시간 숨김 | 직접 입력 전환 / 플레이 시간 숨김은 보유 여부만 사용 (비선호로 쓰지 않음) |
| 리뷰·가격 수집 실패 | Elastic의 마지막 값 유지, `updated_at`으로 오래된 값 표시 |
| 플레이 기록이 없거나 적은 신작 | "같이 하는 게임" 순위 없이 게임 문서와 태그 순위로만 찾음 |
| 임베딩 실패 | 재시도하고 전날 벡터를 그대로 씀. 벡터가 없는 게임은 태그 순위로만 찾음 |

---

## 4. 데이터 처리와 서비스 구성 (F1204)

### 4.1 처리 방식

| 결과 | 방식 | 근거 (2.3 최신성) |
|---|---|---|
| 뜨는 게임·시청자 배율·채팅 수 | 실시간 (Kafka → Flink 1분) | "수집 후 1분 안에 반영" 기준 |
| 할인 시작·급상승 알림 | 실시간 (Flink 감지) | 찜 알림은 몇 분 안이어야 의미 |
| 파티픽에서 많이 고르는 게임 | 실시간 (user-events 1분 집계) | 최종 선택 직후 보여 줌 |
| 지금 방송 목록 | 실시간 (5분 폴링 → Elastic) | 폴링 주기가 최신성 상한 |
| 7일·30일 추이, 이번 주 뜬 게임 | 정기 (Spark 매일) | 일 단위로 충분, 긴 구간 계산은 무거움 |
| 게임 정보·가격 | 정기 (하루·1시간) | 자주 바뀌지 않음 |
| 게임 문서 임베딩 | 정기 (하루, 바뀐 게임만) | 설명과 태그는 자주 바뀌지 않음 |
| "같이 하는 게임" 통계 | 1회 | 보유 게임을 다시 수집하지 않음 |
| 후보 검색·파티 합산 | 요청 시 (Django + Elastic) | 사용자 보유 게임이 요청 때 들어와서 미리 계산 불가. 무거운 부분 (게임 벡터·통계)은 미리 저장하고 요청 때는 검색과 순위 합산만 함 |
| LLM 추천 이유 | 요청 시 (GMS) | 그 파티와 고른 게임에 맞는 답이어야 함 |
| 플레이 기록 SVD | 보유 게임 데이터를 새로 받을 때 1회 (`reco/svd.py`) | 보유 게임을 정기로 받지 않으므로 정기 재학습이 필요 없음 |

### 4.2 저장소 역할

| 저장소 | 담는 데이터 | 기준 키 | 쓰는 시점 | 읽는 기능 | 여기에 둔 이유 |
|---|---|---|---|---|---|
| Kafka | 수집 원본·이벤트 (10개 토픽) | 토픽별 key (`platform:category_id`, `app_id`, `session_id`) | 수집 즉시 | Flink, HDFS 적재 | 수집과 처리를 분리, 재처리 (리플레이) |
| Elasticsearch | 게임 검색, 게임 문서 벡터, 같이 하는 게임, 최신 통계, 시계열, 방송 목록, 알림 | 3.6 문서 ID | 1분·5분·하루 | 홈·트렌드·찾기·추천 후보·카드·알림 | 검색·필터·벡터 검색·집계를 한 곳에서 함 (벡터 DB를 따로 두지 않음), 화면이 1분마다 읽음 |
| PostgreSQL | 세션·플레이어·파티·추천 결과·이벤트·찜·매핑 표·수집 기록 | 3.5 PK | 사용자 동작 시, 매핑 표는 하루 | 추천·비교·찜 | 관계와 트랜잭션 |
| HDFS | 원본·정제, 실험 자료 | 날짜 파티션 | 매시 적재, 매일 정제 | Spark, 실험 학습 | 값싸게 오래 보관, 재처리 |

### 4.3 가공 데이터 계보

| 화면 결과 | 입력 | 처리 | 주기 | 실패했을 때 |
|---|---|---|---|---|
| 추천 10개와 순서 | 보유 게임 (Steam) + 태그 + 문서 벡터 + `coplay` + 인기 + 플레이 기록 SVD | 멤버마다 다섯 재료를 더한 점수 → 후보 중 순위 → 파티 합산 (평균 − λ×부족분) → 상위 10개 | 요청 시 | Steam 실패 → 직접 입력 안내, 벡터·coplay·SVD 파일이 없으면 그 재료만 빼고 계산 |
| 추가 비용·보유 인원 | `player_game` + 가격 (`games.price_krw`) | 미보유 멤버 수 × 할인가 | 요청 시 (가격 1시간) | 가격 없음 → "가격 확인 중" |
| 추천 이유 | 고른 10개의 태그·인원·상점 설명 + 멤버가 오래 한 게임 | claude-haiku-5-5 1회 호출 | 요청 시 | 호출 실패·형식 오류 → 이유 없이 추천만 보여 줌 |
| 뜨는 게임 배지·배율 | `stream-viewers`, `player-counts` | Flink 매핑·1분 집계, 플랫폼별 평소 대비 배율 평균, 동접 동반 상승 | 1분 | 매핑 없음 → 제외, 수집 끊김 → 지연 안내 |
| 홈 많이 고르는 게임 | `user-events` (`final_pick` − `final_pick_cancel`) | Flink 카운트 (한국 날짜 최근 7일) → `game-picks` → `game-stats.final_picks_7d` | 바뀌면 약 10초 안 | 이벤트 없음 → 섹션 숨김 |
| 트렌드 7일·30일 추이 | `/clean/game_daily` | Spark 일 집계 → `game-daily` 색인 | 매일 06:00 | 실패 → 전날 결과 유지, Airflow 재시도 3회 |
| 게임 찾기 결과 | `games` 색인 | Elastic 검색, 자연어는 LLM → 필터 | 요청 시 (색인 하루·1시간) | Elastic 장애 → 503 |
| 지금 방송 목록 | `stream-viewers` | Flink가 매핑 표로 `app_id`를 붙임 → `live-streams` | 5분 | 10분 넘게 안 보인 방송은 지움, 수집 끊김 → 지연 안내 |
| 게임 상세 24시간 추이 | `stream-viewers`, `player-counts` | Flink 1분 집계 → `game-stats-ts-*` | 1분 | 수집이 멈춘 구간은 빈 칸 |
| 최근 평판 | `reviews` | Flink가 최근 30일 🔸 긍정 비율을 계산 → `game-stats.recent_positive_ratio` | 10분 | 새 리뷰가 없으면 전체 긍정 비율을 보여 줌 |
| 장르별 비중 | `game-stats.players_now` × `games.genres` | Django가 장르별로 더함 | 요청 시 (값은 1분) | Elastic 장애 → 503 |
| 이 게임 유저가 유독 많이 한 게임 | `/clean/owned_games` (학습용 사용자) | Spark 집계 → `coplay` 색인 | 1회 | 통계가 없으면 문서가 비슷한 게임 |
| 할인 배지·찜 알림 | `prices` | Flink 할인 시작 감지 → `alerts` | 감지 즉시 (가격 1시간) | 수집 실패 → 이전 가격 유지 |

### 4.4 실패·재처리 기준

| 경우 | 기준 |
|---|---|
| 같은 데이터가 다시 들어옴 | 식별자 (3.3)로 갱신: Elastic은 문서 ID upsert, PostgreSQL은 PK `ON CONFLICT`, `/clean`은 식별자 기준 중복 제거 |
| 가공 실패 | 원본은 `/raw`와 Kafka에 그대로 저장, 실패한 값은 null (기본값) 로 두고 실패 건수를 기록, 다음 일 배치에서 다시 시도 |
| 배치 재실행 | 같은 날짜 파티션을 덮어씀 (Spark 동적 파티션 덮어쓰기), `game-daily` 색인도 같은 문서 ID로 덮어씀 |
| 데이터가 없는 날 | 수집기가 돌았는데 방송이 없으면 0으로 채움, **수집기가 멈춘 시간은 결과를 만들지 않음** (빈 칸으로 표시, 0과 구분) · `collection_log` (3.3)에 수집 구간 기록 |
| 외부 API 한도·장애 | 429 → 물러섰다 재시도, 403 → 수집 중단·알림, Steam 일 호출 90,000회에서 멈춤 |

### 4.5 데이터 양과 하루 AI 비용

**데이터 양 = 초기 적재 + 하루 건수 × 수집 기간 (12/17~12/24, 8일로 계산)** 🔸 수집기를 켠 뒤 실측해 갱신

| 데이터 | 초기 적재 | 하루 건수 (추정) | 8일 합계 |
|---|---|---|---|
| Kaggle·UCSD·메타 원본 | 약 4,600만 행 (약 5GB) | - | - |
| 보유 게임 배치 | 공개 20,140명, 5,001,361행 ✅ | - | - |
| 스팀 상점 게임 정보 | 앱 217,096개, 추천 후보 24,274개 ✅ | 바뀐 게임만 (측정 예정) | - |
| `stream-viewers` | - | Twitch 약 30만 + SOOP 약 42만 (1,470방송 × 288회) + 치지직 (측정 예정) ≈ 75만 이상 | 약 600만 |
| `chat-counts` (분 집계) | - | 채널 200개 × 1,440분 ≈ 29만 (원본 메시지는 수만~수백만, 개수만 셈) | 약 230만 |
| `player-counts` | - | 50×288 + 500×24 + 나머지 1회 ≈ 3만 | 약 24만 |
| `reviews` · `prices` | - | 수천~수만 ❓ | ❓ |
| `user-events` | - | 피드백 기간 (12/20~22) 하루 수백 ❓ | ❓ |

**하루 AI 비용 = 하루 요청 수 × 요청당 호출 수 × 크레딧**

| 호출 | 호출 수 | 모델 · 단가 | 피드백 기간 하루 (추천 300회, 자연어 검색 150회 가정) |
|---|---|---|---|
| LLM 추천 이유 | 추천 1회당 1회 | claude-haiku-5-5 · 1 credit | 300 credit |
| 자연어 검색 해석 | 검색 1회당 1회 | claude-haiku-5-5 · 1 credit | 150 credit |
| 게임 문서 임베딩 (처음 1회, 이후 바뀐 게임만) | 게임 24,274개 | text embedding 3 small · 0.001 credit | 1회 약 25 credit |
| **합계** | | | **하루 약 450 credit** · GMS 크레딧이 넉넉해 막히지 않음 |

SVD는 우리 PC에서 학습해 GMS 크레딧을 쓰지 않는다. 같은 내용으로 다시 물으면 저장한 답을 쓴다.

### 4.6 끊긴 곳이 없는지 확인하는 방법

- **단계별 건수 대조** (Kibana 대시보드 + Airflow 일일 검사): 수집기 전송 건수 → Kafka 토픽 오프셋 증가량 → Flink 출력 건수 → Elastic 문서 갱신 수 → `/raw` 파일 행 수 → `/clean` 행 수. 단계 사이 차이가 1%를 넘으면 실패로 표시
- **최신 수집 시각**: 소스별 마지막 `polled_at`이 15분을 넘으면 화면 "데이터 지연" + Kibana 경고
- **가공이 빈 건수**: 매핑 확인 전 (`is_game=null`) 비율, 숫자 변환 실패 건수를 일별로 기록
- **첫 작업 확인**: 한 건이 같은 `app_id`로 수집부터 화면까지 이어지는지 (6.3)

**만든 상태 (12/20 B ✅)**
- 건수 대조 `batch/pipeline_check.py`: Airflow `raw_to_hdfs` (매시 20분)가 올린 뒤 `check_counts`로 지난 3시간을 센다. 원본 (`stream_viewers`, `player_counts`, `prices`, `reviews`)마다 한국 시간 한 시간씩 수집기 기록 (`collection_log`) → 파일 줄 수 → Kafka 메시지 수 (`polled_at` 시각 기준, 6.5일 넘으면 셀 수 없어 null) → HDFS `/raw` 줄 수. `game_stats`는 Kafka `game-stats`의 (게임, 분) 개수 → `game-stats-ts-*` 문서 수. 첫 단계 기준 1% 넘게 다르면 `ok=false`. 그 시간에 수집기가 돌지 않았으면 `collected=false`, `ok=null` (0건과 구분). 일 배치는 `/raw` → `/clean` 줄 수를 `kind=daily`로 남긴다
- 결과는 색인 `pipeline-checks` (실제 `pipeline-checks-v1`, 매핑 `infra/elasticsearch/pipeline-checks.json`, 문서 ID `hourly-원본-날짜-시`). 손으로: `python -m batch.pipeline_check --hours 30`
- 12/20 결과 ✅: 30시간 150칸 가운데 틀린 칸은 수집을 처음 켠 12/19 17~20시의 5칸뿐. 밀린 데이터를 한꺼번에 보내 Kafka 시각이 다음 시간으로 밀린 것이고, 그 시간들을 합치면 `stream_viewers` 파일 477,427 = Kafka 477,427, `game_stats` Kafka 35,276 = Elastic 35,276로 같다
- Kibana 대시보드 "파티픽 데이터 파이프라인" (`infra/kibana/setup_dashboard.py`로 만듦, 다시 돌리면 덮어씀): 윗줄은 대조 실패 칸 수, 원본별 한 시간 줄 수, 단계별 건수 표. 아랫줄은 플랫폼별 시청자, 시청자 많은 게임 5개, 지금 상태 비중, 급상승 게임, 알림, 지금 방송 수, 일 집계. 1분마다 새로 고침. 주소 `http://127.0.0.1:5601/app/dashboards#/view/partypick-pipeline` (B 컴퓨터에서만)
- Kibana에서 번호 대신 게임 이름을 보려고 `game-stats`, `game-stats-ts-*`, `alerts`, `game-daily`에 `name` (games의 `name`)을 더했다 (계약에 항목 더함). 지난 문서는 `setup_dashboard.py --fill-names`로 채웠다
- Kibana는 프로필 `kibana`라 필요할 때만 켠다 (`docker compose --profile kibana up -d kibana`, 메모리 약 0.6GB). 사용 통계 보내기와 보안 안내는 껐다 (비밀번호 없음은 알고 씀, 127.0.0.1에만 열림)
- **가공이 빈 건수 일별 (12/21 ✅)**: Spark 일 배치 (`batch/daily_clean.py`)가 그날 `/raw`를 세어 `/checks/daily_clean`의 `quality`에 남기고, `load_game_daily`가 `pipeline-checks`에 `kind=quality` 문서로 넣는다 (계산은 `batch/quality.py`). `ok`는 null이라 대조 실패 칸 수에 섞이지 않는다
  - 방송 매핑 상태: 줄마다 `steam` (집계에 들어감), `not_steam`, `not_game`, `unconfirmed` (`is_game=null`), `unknown` (표에 없는 카테고리), `no_category` (방송자가 카테고리를 안 정함). **매핑 확인 전 = unconfirmed + unknown**, 플랫폼별 줄 비율 `unmapped_ratio`와 시청자 비율 `unmapped_viewer_ratio`. 확인 전 카테고리 상위 15개 (시청자 순)는 `/checks`에만 남겨 매핑 표를 고칠 때 쓴다
  - 원본별 **변환 실패** `parse_fail` (깨진 줄·자료형이 틀린 줄 `_corrupt_record`, 시각 형식이 틀림, 줄 번호가 없음. 정상이면 0)과 **값 없음** `empty_rows` (원본이 원래 null로 준 값. 무료 게임 가격, 스팀이 안 준 동접, 카테고리 없는 방송. 모름이라 0으로 바꾸지 않고 세기만 함)
  - 12/19·12/20 결과: 변환 실패 0. 매핑 확인 전 시청자 Twitch 0.4%·1.2%, 치지직 0.1%·0.8%, SOOP 0.3%·0.5%. 카테고리 없는 방송 치지직 12,238·22,635줄, Twitch 328·596줄. 가격 없음 2,094·10,474줄, 동접 없음 0·1줄
  - Kibana 대시보드 맨 아래 표 "가공이 빈 건수 (일별)" (이 표만 지난 14일을 봄)
- 아직: "최신 수집 시각" 15분 경고는 대시보드에 없다

### 4.7 서비스 구성도

```mermaid
flowchart LR
  subgraph SRC[외부 데이터]
    TW[Twitch<br/>streams·채팅]
    CZ[치지직<br/>lives]
    SP[SOOP<br/>broad/list]
    ST[Steam Web API<br/>동접·리뷰·가격·앱]
    IG[IGDB<br/>인원·ID]
    KG[Kaggle·UCSD<br/>공개 파일]
  end
  subgraph RT[실시간]
    COL[수집기<br/>플랫폼 어댑터]
    KF[(대기열<br/>Kafka 10개 토픽)]
    FL[매핑·1분 집계·감지<br/>Flink]
  end
  subgraph ST2[저장]
    ES[(검색·최신 통계·벡터<br/>Elasticsearch)]
    PG[(서비스 원본·매핑 표<br/>PostgreSQL)]
    HD[(원본·정제 보관<br/>HDFS /raw /clean)]
  end
  subgraph BT[정기]
    AF[매일 실행 관리<br/>Airflow]
    SK[정제·일 집계·같이 하는 게임<br/>Spark]
    EM[게임 문서 임베딩<br/>GMS 임베딩]
  end
  subgraph EX[미리 학습]
    ML[플레이 기록 SVD<br/>1회 학습·평가]
  end
  subgraph SV[서비스]
    DJ[추천·검색·트렌드 API<br/>Django]
    LLM[추천 이유·문장 해석<br/>GMS LLM claude-haiku-5-5]
    VU[사용자 화면<br/>Vue]
    KB[운영 대시보드<br/>Kibana]
  end
  TW -->|"시청자·라이브 5분, 채팅 상시"| COL
  CZ & SP -->|"시청자·라이브 5분"| COL
  ST -->|"동접 5분~하루, 리뷰 10분,<br/>가격 1시간, 새 앱 하루"| COL
  COL -->|"수집 원본, 받는 즉시"| KF
  DJ -->|"user-events, 즉시"| KF
  KF -->|"원본·이벤트, 받는 즉시"| FL
  PG -->|"매핑 표, 10분마다"| FL
  FL -->|"통계·알림 1분 (game-stats 토픽 경유),<br/>방송 목록 5분, 가격 1시간"| ES
  KF -->|"원본, 매시"| HD
  IG -->|"인원·ID, 하루"| HD
  KG -->|"공개 파일, 1회"| HD
  AF -.->|"매일 06:00 실행"| SK
  HD -->|"전날 원본, 하루"| SK
  SK -->|"/clean 정제·일 집계, 하루"| HD
  SK -->|"일 통계·게임 정보 하루, coplay 1회"| ES
  SK -->|"게임 기준 정보·매핑 표, 하루"| PG
  AF -.->|"정제 뒤 실행"| EM
  HD -->|"게임 정보, 하루"| EM
  EM -->|"바뀐 게임의 문서·벡터, 하루"| ES
  HD -.->|"보유 게임, 1회"| ML
  ML -->|"게임 벡터 파일, 1회"| DJ
  ES -->|"후보·근거·최신 통계, 요청 시"| DJ
  PG <-->|"세션·파티·추천 결과·찜, 요청 시"| DJ
  ST -->|"보유 게임·가격 확인, 요청 시"| DJ
  DJ <-->|"고른 10개의 근거 → 이유,<br/>문장 → 필터, 요청 시"| LLM
  DJ <-->|"화면 값 JSON, 사용자 동작, 요청 시"| VU
  ES -->|"처리 건수·지연, 열 때"| KB
```

- **AI 호출 흐름**: Django가 조건 필터와 점수로 10개와 순서를 정함 → 게임 정보와 멤버가 오래 한 게임을 묶음 → GMS `claude-haiku-5-5` 1회 호출 (게임마다 이유 한 문장, JSON) → 실패하면 이유 없이 추천만 보여 줌
- 더 자세한 단계별 그림과 RAG 추천 구조는 [`서비스 흐름_RAG.html`](서비스%20흐름_RAG.html)

### 4.8 추천 방식과 평가

게임 10개와 순서는 **점수**로 정하고, LLM은 그 게임들의 정보를 근거로 **이유만** 쓴다 (RAG). 12/22부터 이 방식이다.

| 단계 | 하는 일 |
|---|---|
| ① 플레이어 등록 | 보유 게임·플레이 시간 → 게임마다 그 게임 보유자 중 몇 %만큼 오래 했는지 (0~1) |
| ② 조건 필터 | 인원·언어·예산·태그에 안 맞는 게임을 뺌 |
| ③ 멤버별 점수 | 태그 × 1 + 문서 벡터 × 1 + 같이 하는 게임 × 2 + 인기 × 2 + **플레이 기록 SVD × δ** |
| ④ 파티 합산 | 멤버별 순위의 평균 − λ × 부족분 → 상위 10개 |
| ⑤ LLM 이유 | 고른 10개의 태그·인원·상점 설명과 멤버가 오래 한 게임을 건네고 이유를 받음. 순서는 그대로 |

- **SVD**: 학습용 사용자 × 게임 플레이 기록에서 게임마다 숫자 64개짜리 취향 벡터를 뽑는다. 만드는 코드는 `reco/svd.py`, 결과는 `data/cache/svd/items.npz`. 파일이 없으면 SVD 없이 돈다
- **δ = 해 본 게임 수 ÷ 5, 최대 32**. 게임을 적게 해 본 사람에게 SVD를 세게 쓰면 오히려 나빠져서 게임 수에 맞춘다 (검증용, 1명 추천, 게임 5개만 입력: SVD 없음 0.157, 32로 고정 0.125, 게임 수에 맞춤 0.158)
- 4.9와 5장의 "후보 50개를 보내 LLM이 10개를 고르고 숫자를 대조한다"는 처음 설계이고, 지금 서비스에는 없다

**평가 방법 (계약 ⑦)**

| 정한 것 | 내용 |
|---|---|
| 쓰는 사람 | 플레이 시간이 공개된 20,140명. 시간을 숨긴 사람은 쓰지 않음 |
| 나누기 | `int(user_hash[:8], 16) % 100`이 0~9면 평가용(`test`), 10~19면 검증용(`valid`), 나머지는 학습용(`train`). 명단 파일 없이 누가 계산해도 같음 |
| 인원 ✅ | 학습용 16,166 · 검증용 1,978 · 평가용 1,996 |
| 정답 | 좋아한 추천 후보(3.4 기준)가 5개 이상인 사용자에게서, `int(sha256(f"{user_hash}:{app_id}")[:8], 16) % 5 == 0`인 게임을 숨기고 맞히게 함 |
| 정답 수 ✅ | 평가용 1,687명, 11,927개 (그중 2023년 이후 게임 2,993개) |
| 쓰는 곳 | "같이 하는 게임" 통계와 SVD·HGB 학습은 **학습용만**. λ·τ와 점수 합치는 비율은 **검증용**으로 고름. 비교표는 **평가용**으로 계산 |
| 파티 ✅ | 같은 게임을 숨긴 사용자 2~8명을 묶고, 모두가 숨긴 게임을 정답으로 씀. 게임을 고르게 뽑은 묶음과 인기에 비례해 뽑은 묶음을 따로 만들어 둘 다 봄 (인원마다 약 100개). 평가용에서 4명 이상이 함께 숨긴 게임은 701개, 8명 이상은 345개 |
| 만드는 코드 | `reco/make_eval_set.py` → `data/eval/heldout.parquet`, `groups.parquet`. 검증용 그룹과 평가용 그룹을 나눠 만듦 |
| LLM | 이유만 써서 순서에 영향이 없으므로 비교표에 넣지 않음 |

- 숨긴 게임은 취향 요약에서 빼고, "보유 게임 제외"에도 걸리지 않게 한다. 걸리면 정답이 후보에서 사라진다
- 아무나 묶으면 모두가 좋아한 게임이 거의 없어서 정답 게임을 먼저 정하고 묶는다. 이렇게 하면 정답이 인기 게임 쪽으로 쏠리므로 인기순 기준선과 꼭 함께 본다

**결과 ✅** (12/22, 평가용 파티, `reco/svd_hgb.py`)

| 방식 | Hit@10 (10개 안에 정답이 있던 파티) | Recall@50 | NDCG@10 (순위) | 2023년 이후 게임 NDCG@10 |
|---|---|---|---|---|
| 인기순 (기준선) | 27.2% | 0.496 | 0.162 | 0.106 |
| SVD 넣기 전 | 48.7% | 0.667 | 0.321 | 0.209 |
| **지금 방식 (SVD, 게임 수에 맞춤)** | **72.1%** | **0.866** | **0.589** | **0.476** |
| (비교) SVD × 32로 고정 | 72.5% | 0.863 | 0.596 | 0.485 |
| (비교) SVD만 | 71.9% | 0.866 | 0.597 | 0.486 |
| (비교) SVD + HGB | 72.7% | 0.891 | 0.584 | 0.485 |

- 지금 방식은 SVD를 넣기 전보다 NDCG@10이 0.268 높다 (95% 구간 +0.249 ~ +0.288)
- **HGB를 뺀 이유**: SVD만 쓴 것과 점수가 비슷해서, 모델을 하나 더 관리할 만한 이득이 없다
- **게임 수에 맞춘 이유**: 전체 점수는 32로 고정한 것보다 0.007 낮지만, 게임을 적게 해 본 사람의 추천이 나빠지지 않는다
- **LLM이 순서를 정하지 않는 이유**: 12/16 실험 (예전 평가셋, 파티 599개, `gpt-4.1-mini`)에서 LLM이 다시 골라도 뚜렷이 좋아지지 않았다. 게임을 고르게 뽑은 파티는 NDCG@10 0.029 → 0.023으로 떨어지고, 인기에 비례해 뽑은 파티는 0.118 → 0.124로 조금 올랐다. 평가셋이 달라 위 표와 바로 비교할 수 없다

**한계**
- 학습용 사용자 중 아무도 해 보지 않은 게임이 추천 후보 24,274개 중 11,176개 (46%)다. 이런 게임은 상위 10개에 거의 나오지 않는다. SVD를 넣기 전에도 마찬가지였다. 태그와 문서 벡터 점수는 받지만 순위를 올리기에는 약하다
- 숨긴 게임을 맞히는 평가라 실제 만족도와는 다를 수 있다
- 평가용은 비교한 방식마다 한 번씩 돌렸다. 비율은 검증용으로만 골랐다

### 4.9 LLM에 건네는 근거와 받는 답 (계약 ⑤)

> 처음 설계다. 지금 서비스는 고른 10개의 태그·인원·상점 설명과 멤버가 오래 한 게임만 건네고 이유 한 문장을 받는다 (4.8).

근거 번호는 종류마다 고정이다. 없는 근거는 건너뛰고 번호를 당기지 않는다.

| 번호 | 종류 | 예시 (PEAK) | 확인에 쓰는 값 | 값이 있는 곳 (쓰는 사람) | 없을 때 |
|---|---|---|---|---|---|
| f1 | 함께하기 · 언어 · 가격 | 온라인 협동 · 최대 4명 · 한국어 지원 · 8,400원 | 4, 8400 | `games` (B) | 최대 인원을 모르면 "인원 정보 없음" |
| f2 | 태그 (앞 6개) | 태그: 멀티플레이어, 온라인 협동, 협동, 어드벤처, 물리, 탐험 | - | `games` (B) | 장르로 대신 |
| f3 | 리뷰 | 리뷰 321,032건 중 긍정 94% | 321032, 94 | `games` (B) | 추천 후보는 모두 있음 |
| f4 | 같이 하는 게임 | R.E.P.O.를 한 사람의 58%가 이 게임도 함 · 전체는 28% · 표본 5,435명 | 58, 28, 5435 | `coplay` (B) | 건너뜀 |
| f5 | 실시간 | 동접 52,100명 · 방송 시청자 18,400명, 평소의 1.9배 | 52100, 18400, 1.9 | `game-stats` (B) | 15분 넘게 오래됐으면 건너뜀 |
| f6 | 멤버 취향 | 4명 중 1명 보유 · 멤버 A: R.E.P.O. 120시간 | 4, 1, 120 | `player_game` (A) | 직접 입력한 멤버는 고른 장르 |

f1~f3은 수집한 값 ✅, f5·f6은 예시다. f4는 12/15에 전체 사용자로 센 값이고, 학습용 사용자만 쓰면 59% · 28% · 표본 4,367명 ✅이다. 12/18에 통계를 만들면 서비스에는 이 값이 나온다.

**보내는 것**: 후보 50개의 근거와 멤버 취향 요약. `values`는 Django가 답을 확인할 때만 쓰고 LLM에는 `text`만 보낸다. 멤버는 A, B로만 적는다.
```json
{ "party": { "size": 4, "members": [ { "id": "A", "liked": ["R.E.P.O. 120시간", "Lethal Company 61시간"], "tags": ["공포", "온라인 협동"] } ] },
  "candidates": [ { "app_id": 3527290, "name": "PEAK", "release_date": "2025-06-16",
    "facts": [ { "id": "f1", "text": "온라인 협동 · 최대 4명 · 한국어 지원 · 8,400원", "values": [4, 8400] },
               { "id": "f4", "text": "R.E.P.O.를 한 사람의 58%가 이 게임도 함 · 전체는 28% · 표본 5,435명", "values": [58, 28, 5435] } ] } ] }
```

**받는 것**: 10개. 점수나 확률은 묻지 않는다.
```json
{ "picks": [ { "app_id": 3527290, "rank": 1, "reason": "R.E.P.O.를 한 사람의 58%가 PEAK도 했어요. 최대 4명이라 네 명이 함께할 수 있어요.", "facts": ["f1", "f4"] } ] }
```

**확인**: ① `app_id`가 보낸 50개 안에 있고 겹치지 않는지 ② 이유에 나온 숫자가 모두 `facts`에 적은 근거의 `values`에 있는지. ②만 틀리면 그 카드만 간단한 이유로 바꾸고, JSON이 깨지거나 8초를 넘기면 검색 순서를 쓴다.

---

## 5. API 명세 (F1205)

### 5.1 공통 규칙

- 기본 경로 `/api/v1`, JSON, 이름은 `snake_case`, URL은 명사, 동작은 메서드 (GET 조회, POST 생성, PATCH 수정, DELETE 삭제)
- ID 타입: 게임 `app_id` 정수 (Steam 앱 ID), 그 밖의 ID는 UUID 문자열, `steam_id64`는 문자열
- 시각: ISO 8601, KST `+09:00` (예: `2026-12-11T21:05:00+09:00`)
- 돈: 원 단위 정수 `*_krw`, 비율 (`*_pct`, `positive_ratio`, `share`): 0~1 소수. `viewer_ratio`·`player_ratio`·`lift`는 배율이라 1보다 클 수 있음
- 세션: 쿠키 `pp_session` (첫 요청 때 발급)
- 성공 응답: `{"data": ..., "meta": {"updated_at": "...", "source": "..."}}` · 목록은 `data`가 배열, 결과가 없으면 빈 배열과 200
- 오류 응답: `{"error": {"code": "STRING_CODE", "message": "사용자에게 보여 줄 문장"}}`

| 상태 | 쓰는 경우 |
|---|---|
| 200 | 성공 (결과 없음 = 빈 목록) |
| 201 | 생성 (플레이어·파티·이벤트·찜) |
| 400 | 잘못된 요청 (인원 범위, 프로필 형식, 정렬 값) |
| 404 | 없는 데이터 (게임, 파티, 추천 결과, Steam 프로필) |
| 429 | 프로필 조회 한도 초과 (세션당 하루 50회) |
| 503 | 구성요소 장애 (Elasticsearch, Steam Web API). GMS LLM 장애는 200과 대신할 결과를 보냄 (5.4) |

### 5.2 API 목록

| 메서드 · 경로 | 설명 | 화면 | 조회 데이터 | 최신성 |
|---|---|---|---|---|
| `POST /api/v1/players` | 플레이어 등록 (스팀 또는 직접 입력) | 파티 추천 | Steam Web API → `player`, `player_game` | 요청 시 (10분 캐시) |
| `GET /api/v1/players/{player_id}` | 플레이어 요약 | 파티 추천 | `player`, `player_game` | 저장 시점 |
| `DELETE /api/v1/players/{player_id}` | 멤버 삭제 | 파티 추천 | `player` | - |
| `POST /api/v1/parties` | 파티 만들기 (멤버·조건) | 파티 추천 | `party`, `party_member` | - |
| `POST /api/v1/parties/{party_id}/recommendations` | 파티 추천 실행 | 파티 추천 결과 | `games`·`coplay`·`game-stats` (ES), `player_game` → `rec_run`, `rec_item` | 통계 1분~1시간, 문서·벡터 하루 |
| `GET /api/v1/recommendations/{run_id}` | 추천 결과 다시 보기·정렬 | 결과, 비교 | `rec_run`, `rec_item`, `games` | 저장 시점 + 가격 1시간 |
| `GET /api/v1/recommendations/{run_id}/reasons` | LLM이 고른 10개, 순서, 이유 (늦게 채움) | 결과 | `rec_item`, `rec_run.llm_status` (LLM) | 생성 시점 |
| `GET /api/v1/players/{player_id}/recommendations` | 개인 추천 | 내 추천 | `games`·`coplay`, `player_game` | 위와 같음 |
| `POST /api/v1/events` | 클릭·최종 선택·좋아요·제외 | 결과, 내 추천 | `user_event` + Kafka `user-events` | 즉시 |
| `GET /api/v1/games` | 게임 검색·필터 (`q, players, platform, lang, max_price_krw, on_sale, sort, page`) | 게임 찾기 | ES `games` | 하루 (가격 1시간) |
| `POST /api/v1/searches` | 자연어 검색 (Agent) | 게임 찾기 | LLM → ES `games`, `game-stats` | 요청 시 |
| `GET /api/v1/games/{app_id}` | 게임 상세 + 추이 (`series`의 `1h`·`30d`, 12/22 더함 `1d_fine`·`7d_fine`·`30d_fine` = 5분·20분·1시간 칸) | 상세 | ES `games`, `game-stats`, `game-stats-ts-*` | 1분 |
| `GET /api/v1/recent?limit=15` | 최근 일어난 일 (최대 30개, 12/22 더함): 할인 시작·방송 급상승 (최근 하루 `alerts`, 같은 게임·종류는 최근 것만), 다른 사람이 고른 게임 (최근 7일 `final_pick`, 취소한 것 빼고, 누가 골랐는지는 안 내보냄). `[{kind, app_id, name, value, at}]` | 화면 오른쪽 '최근 소식' | ES `alerts`, PostgreSQL `user_event` | 1분 |
| `GET /api/v1/games/live?ids=1,2,3` | 추천 카드에 붙일 할인율·가격·지금 시청자·동접 (최대 30개, 12/22 더함) | 추천 결과 | ES `games`, `game-stats` | 1분 |
| `GET /api/v1/games/{app_id}/similar` | 이 게임 유저가 유독 많이 한 게임 (통계가 없으면 문서가 비슷한 게임) | 상세 | ES `coplay`, `games` 벡터 | 1회 / 하루 |
| `GET /api/v1/home` | 홈 묶음 (뜨는 게임 최대 9개, 할인 시작, 많이 고르는 게임) | 홈 | ES `game-stats` (`final_picks_7d` 포함), `alerts` | 1분 |
| `GET /api/v1/trends` | 트렌드와 전체 랭킹 (`window`는 1h·1d·7d·30d 중 하나 (1d는 12/22 더함), `platform`, `limit`, `sort` trend·viewers·players, `on_sale`, `multi`, 12/22 더함 `step` day·fine) | 트렌드 | ES `game-stats`, `game-stats-ts-*` (1h, 7d·30d `step=fine`) / `game-daily` (7d·30d) | 1분 / 하루 |
| `GET /api/v1/trends/genres` | 장르별 지금 접속자 비중 | 트렌드 | ES `game-stats` × `games` | 1분 |
| `GET /api/v1/live-streams` | 지금 방송 목록 (`app_id`, `platform`) | 트렌드, 상세 | ES `live-streams` | 5분 |
| `GET /api/v1/comparisons` | 비교 (`app_ids=1,2,3`, `party_id`) | 비교 | `rec_item`, ES `games`·`game-stats` | 1분 |
| `GET /api/v1/wishlist` · `POST` · `DELETE /api/v1/wishlist/{app_id}` | 찜 목록·추가·해제 | 찜 | `wishlist` (+ `user-events`) | 즉시 |
| `GET /api/v1/alerts` | 찜한 게임의 할인 시작·급상승 | 찜·알림 | ES `alerts` ⋈ `wishlist` | 감지 즉시 |
| `GET /api/v1/auth/steam` · `GET /api/v1/auth/steam/callback` | Steam 로그인 (OpenID). 12/21 아이디·비밀번호 계정으로 대신함 (6.5) | 공통 | `app_session.steam_id64` | - |
| `GET /api/v1/account` · `POST /api/v1/account/signup`·`login`·`logout`·`steam` | 아이디·비밀번호 계정과 스팀 프로필 등록 (12/21 더함). 등록한 프로필은 추천 첫 칸에 채움. POST는 `X-CSRFToken` | 공통, 추천 | Django `auth_user`, `accounts_profile` | 즉시 |
| `GET /api/v1/account/picks` | 로그인한 채로 고른 게임 (취소한 것은 뺌, 최근 5개, 12/22 더함) | 계정 메뉴 | `user_event.user_id` + ES `games` | 즉시 |

### 5.3 핵심 API 예시

**플레이어 등록** `POST /api/v1/players`

```json
{ "source": "steam", "profile": "https://steamcommunity.com/id/minjun_plays" }
```

201
```json
{
  "data": {
    "player_id": "6f1c2b1e-8a2d-4f7e-9c35-0f5d8a1b2c3d",
    "source": "steam",
    "display_name": "minjun",
    "is_private": false,
    "owned_count": 142,
    "top_played": [
      { "app_id": 1966720, "name": "Lethal Company", "playtime_hours": 61.5 },
      { "app_id": 553850, "name": "HELLDIVERS 2", "playtime_hours": 48.0 },
      { "app_id": 892970, "name": "Valheim", "playtime_hours": 33.2 }
    ]
  },
  "meta": { "updated_at": "2026-12-11T21:05:00+09:00", "source": "steam_web_api" }
}
```

비공개 프로필 → 200 (등록은 되고 직접 입력 안내)
```json
{ "data": { "player_id": "…", "source": "steam", "is_private": true, "owned_count": 0, "top_played": [], "next": "manual_input" },
  "meta": { "updated_at": "2026-12-11T21:05:02+09:00", "source": "steam_web_api" } }
```

없는 프로필 → 404 `{"error": {"code": "STEAM_PROFILE_NOT_FOUND", "message": "스팀 프로필을 찾을 수 없어요. 주소를 확인해 주세요."}}`
조회 한도 초과 → 429 `{"error": {"code": "PROFILE_LOOKUP_LIMIT", "message": "오늘 조회할 수 있는 프로필 수를 넘었어요."}}`
Steam 장애 → 503 `{"error": {"code": "STEAM_UNAVAILABLE", "message": "스팀 응답이 없어요. 잠시 후 다시 하거나 직접 입력해 주세요."}}`

**파티 추천** `POST /api/v1/parties/{party_id}/recommendations`

```json
{ "filters": { "players": 4, "platforms": ["windows"], "languages": ["korean"], "max_price_krw": 20000 },
  "sort": "recommended", "limit": 10 }
```

200
```json
{
  "data": {
    "run_id": "b7e0d4c2-1f3a-4b5c-8d6e-7f8091a2b3c4",
    "config_version": "rag-20261218",
    "llm_status": "pending",
    "items": [
      {
        "search_rank": 1,
        "app_id": 3241660,
        "name": "R.E.P.O.",
        "member_fit": [
          { "player_id": "6f1c2b1e-…", "display_name": "minjun", "top_pct": 0.03, "owned": true },
          { "player_id": "0a9b8c7d-…", "display_name": "seoyeon", "top_pct": 0.11, "owned": false },
          { "player_id": "1b2c3d4e-…", "display_name": "jiho", "top_pct": 0.08, "owned": false },
          { "player_id": "2c3d4e5f-…", "display_name": "manual-1", "top_pct": 0.21, "owned": false, "manual": true }
        ],
        "owned_count": 1,
        "price_krw": 11000,
        "discount_pct": 0.0,
        "extra_cost_krw": 33000,
        "max_players": 6,
        "trend": { "status": "hot", "viewer_ratio": 2.4, "player_ratio": 1.6 },
        "reason": null,
        "reason_source": null
      }
    ]
  },
  "meta": { "updated_at": "2026-12-11T21:06:10+09:00", "source": "elasticsearch" }
}
```

처음에는 검색 순서 상위 10개를 돌려주고, LLM 답은 `GET /api/v1/recommendations/{run_id}/reasons`로 채운다. LLM은 후보 50개 안에서 고르므로 처음에 없던 게임이 들어올 수 있어, `items`는 위와 같은 카드 항목에 아래 항목을 더해 최종 순서로 온다. 아직 생성 중이면 200 + `"status": "pending"`, 8초를 넘기거나 형식이 깨지면 `"status": "fallback"`과 검색 순서
```json
{ "data": { "status": "done",
            "items": [ { "rank": 1, "search_rank": 1, "app_id": 3241660, "name": "R.E.P.O.",
                         "reason": "Lethal Company를 한 사람의 58%가 R.E.P.O.도 했어요. 최대 6명이라 네 명이 함께할 수 있어요.",
                         "reason_facts": ["f1", "f4"], "reason_source": "llm" } ] },
  "meta": { "updated_at": "2026-12-11T21:06:14+09:00", "source": "gms:gpt-6-luna" } }
```

조건에 맞는 게임 없음 → 200 `{"data": {"run_id": "…", "items": []}, "meta": {...}}`
인원 범위 밖 → 400 `{"error": {"code": "INVALID_PARTY_SIZE", "message": "파티는 2~8명이에요."}}`
없는 파티 → 404 `{"error": {"code": "PARTY_NOT_FOUND", "message": "파티를 찾을 수 없어요."}}`
검색 서버 장애 → 503 `{"error": {"code": "SEARCH_UNAVAILABLE", "message": "게임 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요."}}`
LLM 장애는 오류로 내지 않음 → 검색 순서와 간단한 이유, `reason_source: "simple"`

**트렌드 (계약 ④)** `GET /api/v1/trends?window=7d&platform=all&limit=10` (B가 만들고 A의 화면이 읽음, 값은 예시)

```json
{
  "data": [
    { "rank": 1, "app_id": 3527290, "name": "PEAK", "header_image": "https://.../header.jpg",
      "tags": ["협동", "등반", "멀티플레이어"],
      "price_krw": 8600, "discount_pct": 0.6,
      "trend": { "status": "hot", "viewers_now": 18400, "players_now": 52100, "viewer_ratio": 1.9, "player_ratio": 1.4,
                 "rise_ratio": 1.6, "rise_basis": "baseline", "stream_rise": 1.6, "players_vs_yesterday": 1.1, "channels_now": 42, "top_channel_share": 0.18 },
      "platforms": [
        { "platform": "twitch", "viewers_now": 12100, "viewer_ratio": 1.7 },
        { "platform": "chzzk", "viewers_now": 4200, "viewer_ratio": 2.3 },
        { "platform": "soop", "viewers_now": 2100, "viewer_ratio": 1.8 } ],
      "series": [ { "at": "2026-12-17", "viewers": 15200, "players": 48700 },
                  { "at": "2026-12-18", "viewers": null, "players": 50800 } ] }
  ],
  "meta": { "updated_at": "2026-12-24T06:12:00+09:00", "source": "game-daily", "window": "7d", "sort": "trend",
            "baseline": "3d", "coverage_from": "2026-12-19", "delayed": false }
}
```

| 항목 | 정한 것 |
|---|---|
| 요청 값 | `window` 1h·1d (12/22 더함)·7d·30d, `platform` all·twitch·chzzk·soop, `limit` 기본 10 · 최대 50, `sort` trend (기본)·viewers·players, `on_sale`·`multi` true·false (기본 false), `step` day (기본)·fine (12/22 더함). 다른 값은 400 `INVALID_TREND_QUERY`. `sort=players`는 `platform=all`일 때만 |
| 순서 (`sort`) | `trend` (급상승, 기본): 상승 점수가 있는 게임만 (아래 "급상승 (12/21)"). `hot` 먼저, 그다음 기준 대비 점수 높은 순. `viewers` (전체 랭킹): 지금 시청자 많은 순 (플랫폼을 고르면 그 플랫폼 시청자). `players` (전체 랭킹): 지금 스팀 동접 많은 순, 방송이 없는 게임도 들어감 (12/21 더함) |
| 거르기 | `on_sale=true`: `games.discount_pct` > 0 (지금 할인 중). `multi=true`: 온라인 협동·대전, 같은 화면 멀티 중 하나가 있거나 `max_players` 2 이상. 순위 앞 500개 안에서 거른다 (12/21 더함) |
| `price_krw`, `discount_pct` | `games` 색인의 가장 최근 가격 (원, 0~1). 모르면 `null` (12/21 더함) |
| `tags` (12/21) | `games` 색인의 한국어 태그 앞 3개. 없으면 빈 배열. `trend.players_vs_yesterday`는 `platform=all`이면 모든 `sort`에서 채움 (어제 같은 시각 동접이 300명 이상일 때) |
| 급상승 (12/21) | 두 신호 중 큰 것으로 줄 세움. **방송 신호** `stream_rise` = (지금 시청자 − 1위 채널 시청자) ÷ 평소 시청자. 지금 방송 (`live-streams`)이 3개 이상일 때만. **동접 신호** = `player_ratio` (평소 대비)와 어제 같은 시각 (±10분) 대비 중 큰 것. 동접 300명 이상 (어제 값도)이고 2시간 안에 잰 값만. 평소가 아직 1시간 평균일 때 하루 종일 꾸준히 오른 게임도 잡으려고 어제와 비교한다 (12/21). 둘 중 하나가 1.1배를 넘어야 목록에 들어감 🔸. 스트리머 한 명 때문에 오른 게임은 1위 채널을 빼면 평소 수준이라 빠진다 |
| `trend.status` (12/21 바뀜) | API가 상승 점수로 다시 매김: `hot` (방송 신호 1.5배 이상 + 동접 신호 1.2배 이상), `stream` (방송 신호가 더 큼, "방송 급상승"), `players` (동접 신호가 더 큼, "동접 급상승", 새로), `calm` (둘 다 1.1배 이하). 플랫폼을 고르면 동접 신호는 쓰지 않음. `game-stats.status` (Flink)는 그대로 |
| `trend`에 더한 값 (12/21) | `rise_ratio` (상태를 정한 신호의 배율. calm이면 null), `rise_basis` (`baseline` = 평소 대비 → "평소의 N배", `yesterday` = 어제 같은 시각 대비 → "어제 이 시간의 N배". calm이면 null), `players_vs_yesterday`, `stream_rise`, `channels_now` (지금 방송 수), `top_channel_share` (1위 채널 비중 0~1). 방송 목록을 못 읽으면 뒤 둘은 null |
| `trend` | 홈, 추천 카드, 게임 상세, 비교도 같은 이름을 씀. 화면에 안 쓰는 항목은 빼도 됨 |
| `series` | 빈 칸 없이 채워서 줌: 1h = 1분 간격 60칸 (`at`은 시각), 7d = 7칸, 30d = 30칸 (`at`은 KST 날짜, 평균값). 위 예시는 두 칸만 적음. `step=fine`이면 7d = 20분, 30d = 1시간 칸 (`at`은 칸 시작 시각 `+09:00`), 모으기 전 앞쪽 빈 칸은 자르고 중간 빈 칸은 null |
| `null`과 0 | 수집기가 멈췄거나 수집 전이면 `null`, 수집했는데 방송이 없으면 0 |
| `baseline` | 배율의 기준. 3일이 쌓이기 전에는 `1h` (최근 1시간 평균), 그 뒤 `3d` (12/19에 `7d`에서 바꿈, 6.5). `window`의 `7d`·`30d` (추이 보기 기간)는 그대로 |
| `delayed` | 마지막 수집이 15분을 넘으면 `true` → 화면에 "데이터 지연" |
| 결과 없음 | 쌓인 날이 하루도 없으면 200과 빈 배열 |

장르 비중은 `GET /api/v1/trends/genres` → `{"data": [{"genre": "공포", "players_now": 312000, "share": 0.18}], "meta": {...}}`

**트렌드 API 만든 상태 (12/19 B ✅)**: `backend/trends/` (`views.py`, 규칙은 `service.py`, 시험 `python -X utf8 manage.py test trends` 12개). 실제 Elasticsearch로 불러 응답 16~270ms ✅
- 붙이는 법 (A의 파일이라 B가 고치지 않음): `config/settings.py`의 `INSTALLED_APPS`에 `'trends'`, `config/urls.py`에 `path('', include('trends.urls'))`. 주소는 위 계약대로 `/api/v1/trends`, `/api/v1/trends/genres`. Elasticsearch 주소는 환경 변수 `ES_URL` (없으면 `http://127.0.0.1:9200`)
- 7d·30d `series`는 끝난 날은 Spark `game-daily`, 아직 배치가 돌지 않은 날 (오늘)은 `game-stats-ts-*`를 한국 날짜로 평균 낸 값이다. `game-daily`를 하루라도 쓰면 `meta.source`가 `game-daily` (12/20 ✅)
- `window=1d` (12/22 더함): 최근 하루를 `game-stats-ts-*` 5분 칸으로 준다 (`step`과 상관없이 fine과 같은 모양, `meta.source`는 `game-stats-ts`). 화면의 추이 버튼은 1시간·1일·7일 (30일은 뺌)
- `step=fine` (12/22 더함): 7d·30d `series`를 `game-stats-ts-*` (5분마다)의 20분·1시간 평균으로 준다. 동접 수집 간격 (51~550위 20분, 551~1000위 1시간)에 맞춘 값이고, 30일이어도 칸이 720개라 그래프 폭보다 많아지지 않는다. `meta.source`는 `game-stats-ts`. 급상승 화면은 이것을 쓰고 기본 기간은 7일 ✅
- 게임마다 `chat_per_min`, `chat_channels`를 더했다 (12/21, `game-stats` 값 그대로, 없으면 null). 화면은 등급 (조용 10 미만 · 보통 10~49 · 활발 50~199 · 폭주 200 이상)으로 보여 준다
- 장르 비중 `meta.viewers_total` (12/22 더함): 지금 방송 시청자 합 (스팀 게임에 이어진 방송, stale 뺌). 홈 첫 화면 문장에 씀
- `platform`을 고르면 `trend`의 `viewers_now`, `viewer_ratio`, `status`가 그 플랫폼 값이다. 평소 시청자가 20명보다 적으면 그 배율은 `trend`에서 null (원래 값은 `platforms`에 있음)
- 장르 비중: `genre`는 한국어, 더한 항목 `genre_en` (스팀 장르), `meta.players_total`. 한 게임이 장르 여럿이라 `share` 합은 1을 넘는다. 앞서 해보기·무료는 장르가 아니라서 뺌 🔸
- 응답은 30초 동안 같은 값을 다시 준다 (값이 1분마다 바뀜)

**방송 목록 (12/20 B ✅)** `GET /api/v1/live-streams?app_id=3241660&platform=all&limit=20` (같은 `backend/trends/`, 붙이는 법도 위와 같음)

```json
{ "data": [ { "platform": "chzzk", "stream_id": "22857945", "app_id": 1599340, "name": "로스트아크", "category_name": "로스트아크",
              "title": "…", "channel_id": "c395…", "channel_name": "방송인", "viewer_count": 8062, "language": null,
              "started_at": "2026-12-20T12:44:16+09:00", "thumbnail_url": "https://…/image_480.jpg",
              "url": "https://chzzk.naver.com/live/c395…" } ],
  "meta": { "updated_at": "2026-12-20T18:30:00+09:00", "source": "live-streams", "total": 25,
            "by_platform": { "twitch": 25, "chzzk": 0, "soop": 0 }, "delayed": false } }
```

| 항목 | 정한 것 |
|---|---|
| 요청 값 | `app_id` (없으면 모든 게임), `platform` all·twitch·chzzk·soop, `limit` 기본 20 · 최대 50. 다른 값은 400 `INVALID_LIVE_QUERY`, 검색 서버 장애는 503 `SEARCH_UNAVAILABLE` |
| 순서 | 시청자 많은 순 |
| 들어가는 방송 | 스팀 게임에 이어진 방송 (매핑 표)만. 5분마다 바뀌고 10분 넘게 안 보이면 빠짐. 성인 방송 (`adult = true`)은 뺀다. Twitch는 응답의 성인 표시가 늘 false라 걸러지지 않을 수 있다 🔸 |
| `url` | Twitch `twitch.tv/{channel_id}`, 치지직 `chzzk.naver.com/live/{channel_id}`, SOOP `play.sooplive.co.kr/{channel_id}/{stream_id}`. 세 곳 모두 열리는 것 확인 ✅. 채널 값이 없으면 null |
| `meta` | `updated_at`은 마지막 수집 바퀴, `total`은 조건에 맞는 방송 수, `by_platform`은 그 게임 (또는 전체)의 플랫폼별 방송 수. 15분 넘게 수집이 없으면 `delayed: true` |
| `name` | `games`의 게임 이름. `category_name`은 방송 플랫폼의 카테고리 이름 |

실제 Elasticsearch로 불러 첫 호출 309ms, 그 뒤 3~9ms ✅. 시험 17개 ✅

**이벤트** `POST /api/v1/events`
```json
{ "type": "final_pick", "run_id": "b7e0d4c2-1f3a-4b5c-8d6e-7f8091a2b3c4", "app_id": 3241660 }
```
201 `{"data": {"event_id": "…", "created_at": "2026-12-11T21:08:00+09:00"}, "meta": {...}}` · `type`은 3.3에 적은 값만 받고, 알 수 없는 값은 400 `INVALID_EVENT_TYPE`

### 5.4 결과 없음·오류일 때 동작 요약

| 구성요소 장애 | API 응답 | 화면 |
|---|---|---|
| Elasticsearch | 추천·검색·트렌드·홈 503 | 오류 안내 + 다시 시도 |
| Steam Web API | 플레이어 등록 503 | 직접 입력 안내 |
| GMS LLM | 200, 검색 순서·간단한 이유 | 정상 표시 (이유 문구만 단순) |
| GMS 임베딩 (문장 검색) | 200, 이름·태그 검색으로 대신함 | "일반 검색으로 찾았어요" |
| 실시간 수집 중단 | 200 + `meta.updated_at`이 오래됨 | "데이터 지연" 안내 |

---

## 6. 구현 계획과 결정 기록 (F1206)

### 6.1 일정 파악

| 항목 | 내용 |
|---|---|
| 기간 | 데이터 수집 및 계획 12/10~14 · 구현 **12/16~12/23 (8일)** · 발표 12/24 |
| 발표 전 전체 확인 | 12/22 (시연 순서 1.7 전체 리허설) |
| 데이터가 쌓이는 시간 | 실시간 수집은 12/16 현재 시작 전. 방송 시청자 7일 기준선 = 수집 시작 + 7일 (12/17에 시작하면 **12/24**). 하루만 늦어도 발표 전에 7일이 차지 않으므로 **12/17 오전 가동이 마감**. 그 전에는 최근 1시간 평균과 비교 |
| 초기 적재 | 완료 ✅ (12/15): Kaggle·UCSD·Mendeley, Steam 앱 목록·상점 정보·보유 게임·최근 리뷰, SOOP·Twitch 카테고리, IGDB. 팀 공유본으로 정리 (12/16, 받은 컴퓨터에서는 `data/`에 품) |
| 인증키 | Steam ✅ · Twitch (IGDB 포함) ✅ · SOOP ✅ · 치지직 ✅ (12/11 재발급 후 확인) · GMS 키 ✅ (지난 프로젝트와 다른 키라 호출은 아직 안 해 봄), 이번에 쓸 주소와 모델 이름은 확인 전 ❓ |
| 실행 환경 | A와 B 컴퓨터를 따로 쓰고 발표까지 끄지 않음 (12/16 박상범 결정). 수집기와 공용 서비스 (PostgreSQL·Elasticsearch·Kafka)는 B 컴퓨터에 둠. 서로 다른 네트워크라 Tailscale로 이음 (12/20 연결 ✅. B가 5432·9200·9094를 `tailscale serve`로 Tailscale 안에서만 열고, 두 컴퓨터는 직접 연결, 응답 약 11ms). 서비스 공개는 A 컴퓨터의 Django·Vue만 터널로 (12/20 결정). 이을 때까지 A는 자기 컴퓨터의 PostgreSQL·Elasticsearch로 개발. Docker Compose는 "항상 켬" (Kafka·Flink·Elasticsearch·PostgreSQL, 메모리 상한 합계 약 8GB)과 "배치" (HDFS·Spark·Airflow, 약 9GB)로 나눔. B 컴퓨터가 16GB면 배치는 돌릴 때만 켬. Kafka가 원본을 7일 보관하므로 HDFS를 꺼 둔 동안의 원본은 나중에 옮길 수 있음 |
| 제출 저장소 | 팀 저장소 [final_sangbeompark_siwonkim_2](https://lab.ssafy.com/s16/b05/pjt/999_final/final_sangbeompark_siwonkim_2)의 최상위에 `README.md`. A가 12/16에 초기 설정과 평가셋 코드를 올렸고, 기획서와 실행 환경 파일은 아직 안 올림. 과제 명세 PDF는 올리지 않음 |
| 기본 추천을 만들면서 확인할 것 | ① 근거 50개를 보냈을 때 응답 시간과 JSON이 깨지는 비율 (사례 20개) ② 게임 100개 문서 샘플에서 한국어 질문으로 원하는 게임이 검색되는지. 결과를 기다리지 않고 개발을 먼저 시작하고, 나쁘면 후보를 30개로 줄임 |

### 6.2 작업 순서와 일정

순서: 수집·저장 → 검색·추천 → 가공·배치 → 화면 → 평가·실험 → 부하 테스트·피드백

12/10~14는 데이터 수집과 계획 기간이고, 구현은 12/16에 시작한다. 담당과 계약 (6.6)은 12/16에 박상범이 정리했다. 바꿀 것이 있으면 이 표와 6.6부터 고친다.

| 날짜 | A · 김시원 | B · 박상범 |
|---|---|---|
| 12/10~14 | **데이터 수집 및 계획**: 기획 검토 | **데이터 수집 및 계획**: 데이터 확보·샘플 확인 ✅, 보유 게임·상점 정보·IGDB 수집 ✅, 기획서 ✅ |
| 12/15 | - | 남은 수집 마무리 ✅ (보유 게임 46,804명, 상점 정보 217,096개) |
| **12/16 구현 시작** | 인수인계 받기: 계약 확인 (6.6), 공유 데이터와 `.env` 받기, GMS 첫 호출 | 데이터 정리와 공유 ✅, 추천 방식 변경과 계약 정리 ✅, 인수인계 문서와 실행 환경 파일 ✅, 팀 저장소에 첫 푸시, 방송 수집기 만들기 시작 (지난 프로젝트의 Twitch 수집기를 고쳐 쓰는 것을 추천 🔸) |
| 12/17 | 게임 문서 만들기 (공유 데이터로), Django·Vue 뼈대 ✅ (12/16), 응답 시간과 검색 품질 재기 (6.1) | **오전: 방송 수집기 가동** (Twitch·치지직·SOOP), **첫 작업 (6.3)**, 스팀 수집기, Kafka, HDFS 적재, 두 컴퓨터 잇기 시험 |
| 12/18 | 게임 문서 임베딩, 후보 검색 (③) | `games` 색인, "같이 하는 게임" 통계 (학습용 사용자만), 매핑 표 자동 연결, Flink 매핑·1분 집계 → Elastic |
| 12/19 | **A·B 회의: README와 코드 맞추기** (API 주소, DB, 후보 검색), LLM 선택·이유·확인 (④⑤), 추천 API | Spark 정제·일 집계, Airflow DAG, 매핑 표 손으로 확인 (시청자 상위 200개) |
| 12/20 | 화면 연결, 자연어 검색, 공통 평가 코드 | 트렌드 API, Kibana 대시보드 |
| 12/21 | 실사용 피드백 반영, 평가 (인기순 · 검색만 · 검색 + LLM), **실험: SVD + HGB 학습·평가** (기본 추천이 돌아간 뒤에만, 늦어지면 가장 먼저 뺌) | 부하 테스트 (Locust, 리뷰 리플레이), 장애 시나리오 확인, 실사용 피드백 |
| 12/22 | **전체 리허설** | **전체 리허설** |
| 12/23 | 발표 자료, 기획서 수치 갱신 | 발표 자료, 기획서 수치 갱신 |
| 12/24 | 발표 | 발표 |

### 6.3 첫 작업: 한 건이 같은 ID로 화면까지

SOOP에서 "R.E.P.O." 방송 한 건을 받아 → `stream-viewers` (`platform=soop`, `category_id=00040297`) → 매핑 표로 `app_id=3241660` → Flink 1분 집계 → Elastic `game-stats/_doc/3241660` → `GET /api/v1/games/3241660` → 상세 화면 시청자 수. 각 단계에서 같은 `app_id`와 `polled_at`이 보이면 완료.

### 6.4 기능별 담당과 완료 기준

완료 기준은 2.2 수용 조건을 그대로 쓴다.

| 기능 | 담당 | 완료 기준 |
|---|---|---|
| M1 플레이어 등록 | A | 2.2 M1 체크 항목 전부 |
| M2 파티 추천 | A (데이터 B) | 2.2 M2 + 추천 점수의 NDCG@10이 인기순 기준선보다 높음 ✅ (4.8) |
| M3 개인 추천 | A | 2.2 M3 |
| M4 추천 이유 | A | 2.2 M4 + 숫자 확인 통과율 측정 |
| M5 실시간 트렌드 | B | 2.2 M5 + 4.6 단계별 건수 차이 1% 이하 |
| M6 게임 찾기 | A (색인 B) | 2.2 M6 + 검색 p95 500ms |
| M7 사용자 이벤트 | A·B | 2.2 M7 |
| M8 정기 배치·기간 분석 | B (임베딩 A) | 2.2 M8 + 재실행해도 결과 동일 |
| S1~S6 | 2.1 표 | 각 기능 화면에서 시연 가능 |
| C1 SVD + HGB 실험 ✅ | A | 4.8 비교표를 같은 파티로 채움 |

### 6.5 결정 기록

| 결정일 | 내용 | 근거 | 영향 |
|---|---|---|---|
| 기획 단계 (~12/09) | YouTube 라이브 수집 제외 | 게임 카테고리가 없어 새 게임 발견 불가, 호출 한도 작음 | 데이터: 방송 3곳 (Twitch·치지직·SOOP) |
| 기획 단계 | 최신 값 저장소를 Redis 대신 Elasticsearch로 통일 | 검색·필터·시계열을 한 곳에서, 기술 수 유지 | 데이터: ES 색인 6개 / 화면: 1분 재조회 |
| 기획 단계 | 파티 합산을 학습 모델 대신 공식 (평균 − λ×부족분) + LLM 최종 선택 실험으로 | 실제 그룹 정답 데이터가 없음, LLM이 사실 목록으로 고르는 방식이 설명 가능 | 합산 공식은 그대로 씀. LLM 최종 선택은 12/16에 실험에서 기본으로 바뀜 |
| 기획 단계 | 멤버 투표 → "이 게임으로 할게요" 최종 선택 버튼 | 실제 선택 기록이 λ·τ 조정과 평가의 정답이 됨 | 데이터: `user_event.final_pick` |
| 기획 단계 | LLM 리뷰 요약 제외 | 추천 이유와 겹치고 비용만 늘어남 | 화면·API에서 제거 |
| 기획 단계 | 찜·알림·비교 추가 (Should) | 데모에서 유용성 확인 | API: wishlist·alerts·comparisons |
| 12/11 | 학습 데이터: Kozyriev 메인, UCSD 검증, hubertsidorowicz·FronkonGames 메타, Mendeley 이력 / SteamCharts·상위 100 시간별 데이터 제외 | 샘플 확인 결과 (3.2). 제외한 둘은 이름만 있고 다른 데이터와 겹침 | 데이터 소스 확정. 12/16부터 학습은 실험에만 씀 |
| 12/11 | 비선호 예시를 안 해 본 게임에서 뽑아 추가 | 리뷰한 게임의 73~83%가 좋아함이라 그대로면 서비스 과제를 배우지 못함 | 실험 (4.8)의 학습 피처 |
| 12/11 | 2023년 이후 게임 보완: 리뷰 작성자 보유 게임 배치 수집 | 메인 데이터가 2022년까지라 인기 멀티 게임 다수 누락, 시험 수집에서 신작 행동 데이터 확인 | 데이터: `/raw/static/steam_owned` |
| 12/11 | 보유 게임 수집 조건: steamid 원본 미저장 (salt 해시), 수만 명 이하, 재배포 금지, 재수집 안 함 | Steam 약관 문구 ("본인 요청 시에만")상 회색지대 → 규모와 저장 최소화로 위험을 낮춤 | 보안 항목 |
| 12/11 | 친구 프로필 직접 입력은 개수 제한만 (파티 8명, 세션당 하루 50회) | 같은 방식의 공개 프로필 조회 서비스가 널리 쓰임, 초대 링크는 허들이 높음 | API: 429 `PROFILE_LOOKUP_LIMIT` |
| 12/11 | 트렌드 기준 기간 2주 → 7일 | 구현 기간이 2주 | 화면: 수집 시작 7일 뒤부터 평소 대비 배율 표시 |
| 12/11 | LLM은 GMS GPT 계열 (gpt 6 luna, 비교 gpt 6.1 sol), 임베딩 text embedding 3 small | 호출이 많아 1 credit 모델 우선, JSON 안정성은 사례 20개로 확인 | 비용표 4.5 |
| 12/11 | 인원 필터를 IGDB 최대 인원 기준으로 | Kaggle 데이터에는 멀티 여부만 있음 | 데이터: `game.max_players`, 화면: "인원 정보 없음" |
| 12/16 | **추천 기본 방식을 모델 학습(HGB·SVD)에서 GMS + RAG로 변경** | 추천하려는 최근 멀티 게임은 플레이 기록이 적음 (1시간 이상 한 사람이 20명 이상인 2023년 이후 추천 후보 1,124개). 문서 검색은 신작도 찾고, 추천 이유까지 같은 근거로 씀 | 2주 재학습·모델 파일 없음, 게임 문서 임베딩과 `coplay` 색인 추가 (ES 색인 7개), `rec_config`, 4.8 |
| 12/16 | **SVD + HGB는 실험으로 유지** | 플레이 기록이 많은 게임에서는 학습한 순위가 나을 수 있음. 같은 사용자와 정답으로 비교해 기본 방식을 고른 근거로 씀 | 서비스 밖에서 1회 학습·평가. 더 좋으면 ③에 순위 하나로 추가. 학습과 평가 모두 A가 맡음 (박상범 결정). 학습 데이터는 팀 공유 데이터에 이미 있어 B를 기다리지 않음 |
| 12/16 | 매치 점수와 기여 요인을 없애고 멤버별 상위 %와 근거를 보여 줌 | LLM은 점수를 정확히 낼 수 없고, 학습 모델이 없어 좋아할 확률도 없음 | API: `match_score`·`factors` 제거, `reason_facts` 추가 / 화면: 카드에 근거 표시 |
| 12/16 | **둘이 맞춘 계약 7가지** (6.6, 박상범 정리) | 따로 만들어도 이어지게 하려고. 문서마다 다르게 적혀 있던 근거 번호·매핑 표 항목·토픽 수를 하나로 맞춤 | 3.3~3.8, 4.8, 4.9, 5.3 |
| 12/16 | 스팀에 없는 게임 (LoL, 발로란트)은 트렌드에서도 뺌 | 통계를 모두 `app_id`로 모으고, 추천할 수 없는 게임임 | 화면: 트렌드에 안 보임 / 데이터: 원본은 남김 |
| 12/16 | 7일·30일 추이는 쌓인 날만큼 보여 줌 | 7일이 차는 날이 발표일 (12/24)이라 그 전에는 화면이 비게 됨 | 화면: "12월 17일부터 모았어요" / API: 빈 칸은 `null` |
| 12/16 | "같이 하는 게임"을 lift가 아니라 `pct × log2(lift)` 순으로 남김 | lift만 쓰면 R.E.P.O.에서 PEAK가 233등. 이 순서로는 1등 | 데이터: `coplay` |
| 12/16 | 공용 서비스는 B 컴퓨터에 두고 A는 Tailscale로 접속 🔸 (제안, 12/17 시험 뒤 확정) | 두 컴퓨터가 서로 다른 네트워크에 있음. 공유기 포트를 열면 비밀번호 없는 Elasticsearch·Kafka가 밖에 드러남 | 실행 환경: 포트는 `127.0.0.1`에만 열고 Kafka에 A용 주소 (9094)를 따로 둠 |
| 12/16 | 코드 폴더를 담당별로 나눔 (부록) | 한 저장소에 둘이 올리므로 같은 파일을 고치는 일을 줄임 | 트렌드 API는 `backend/trends/`에 B가 만듦 |
| 12/20 | **방송 목록 API와 방송 채널 항목** (박상범) | 화면의 "지금 방송"에서 바로 방송으로 가려면 채널 주소와 방송인 이름이 필요 | `stream-viewers` 메시지와 `live-streams` 색인에 `channel_id, channel_name, thumbnail_url, adult` 더함 (계약 더하기만). `GET /api/v1/live-streams` (5.3) |
| 12/20 | **`/clean`의 `games_dim`, `owned_games`, `coplay`를 Spark로 만듦** (박상범) | 계약 ③의 B → A 표. `coplay`는 Spark에서 행렬을 나눠 곱함 (짝을 그대로 만들면 18억 쌍) | `games_dim`에 열 4개 더함. `coplay` 색인을 `coplay-20261220`으로 바꿈 (내용 같음). A는 `/clean`이나 지금처럼 `data/`를 읽으면 된다 |
| 12/20 | **단계별 건수 대조와 Kibana 대시보드** (박상범) | 4.6의 대조를 한 시간마다 자동으로 하고 발표 때 한 화면으로 보이려고 | 색인 `pipeline-checks` 더함, `game-stats`·`game-stats-ts-*`·`alerts`·`game-daily`에 항목 `name` 더함 (계약 더하기만). A가 할 일은 `docs/인수인계_A_김시원.md` 12/20 절에 모음 |
| 12/20 | **메모리 아끼기** (박상범 결정): Spark 클러스터 (master·worker)를 기본 배치에서 빼고 Airflow 안에서 `local[2]`로 돌림, Flink 가격·방송 목록 작업을 하나 (`side`)로 합침, Docker(WSL) 파일 캐시를 30분마다 비움 | 16GB 노트북에서 항상 켜는 것만으로 남은 메모리가 1GB 안팎. 원래 배치 구성 (약 9GB)은 들어가지 않음 | 계약 변화 없음. 클러스터가 필요하면 `--profile spark-cluster` (Spark 화면 8083도 이때만). 결과 표와 색인은 그대로 |
| 12/19 | **트렌드 배율의 기준선 (평소) 7일 → 3일** (박상범 결정, 12/11의 "7일"을 대신함) | 방송 수집기를 12/19 17:37 KST에야 켜서 발표일 (12/24)까지 7일이 차지 않음. 3일은 12/22 저녁에 참 ✅ | 계약 ④: 트렌드 API `meta.baseline` 값이 `7d` 대신 `3d` (3일 전에는 `1h`). 방송 시청자와 스팀 동접 배율 모두 같은 기준. `window`의 `7d`·`30d` 추이 보기는 그대로 (쌓인 날만큼). 실제 수집 시작일이 12/19라 `coverage_from`과 화면 "○월 ○일부터 모았어요"는 12/19 기준. **A: 화면에 "7일 평균 대비"처럼 적힌 문구가 있으면 "3일 평균 대비"로 맞춘다** |
| 12/20 | **'많이 고르는 게임' 집계를 만듦** (박상범) | 홈 시나리오 5 (선택 → 홈에 바로 반영). 서비스에서 파이프라인으로 돌아오는 유일한 흐름 | 토픽 `game-picks`, `game-stats.picks_updated_at` 더함 (더하기만). 선택만 있는 게임도 `game-stats` 문서가 생김. A는 `user-events` 발행과 홈 쿼리 (`final_picks_7d > 0`)만 하면 된다 |
| 12/20 | **Twitch 채팅 수 수집기와 분당 채팅 집계를 만듦** (박상범) | 계약에 있던 `chat_per_min`을 채우려고. 부하가 작음 (메모리 40MB, CPU 1% 아래) | 토픽 `game-chat`, `game-stats.chat_channels`·`chat_minute` 더함 (더하기만). `chat_per_min`은 지켜본 채널 (게임마다 최대 5개)의 합 🔸 |
| 12/20 | **`user-events`를 HDFS에 쌓음** (박상범) | Kafka는 7일만 보관해서, 추천 평가의 정답인 최종 선택 기록이 사라지지 않게 | `/raw/user_events`, `/clean/user_events` (계약 ③ 표 더함). A가 바꿀 것 없음 |
| 12/20 | **메모리 더 아끼기** (박상범 결정): HDFS 힙 512m → 256m (둘 다), Flink 관리자 1024m → 768m, Kafka 힙 512m → 384m. 적재기는 15분 동안 메시지가 없으면 끝내고 docker가 다시 켬 | 윈도우 남은 메모리가 0.5GB. 세 곳에서 약 0.6GB 줄임 (WSL 안 남은 메모리 3.9 → 5.0GB). Kafka를 다시 켠 뒤 적재기가 붙지 못하고 멈춘 일이 있었음 | 계약 변화 없음 |
| 12/20 | **스팀 새 앱 수집기를 만듦** (박상범) | 확인 목록의 "신작만 다시 임베딩"에 쓸 목록 (3.2 앱 목록 하루) | `new-apps`에 `polled_at`, `in_games` 더함 (더하기만). `/raw/new_apps` |
| 12/20 | **Tailscale 연결 확정** (12/16 제안을 대신함): B가 PostgreSQL 5432, Elasticsearch 9200, Kafka 9094를 `tailscale serve` (tailnet only)로 열고 A 컴퓨터가 이음 | 12/20 시험에서 세 개 모두 통과, 두 컴퓨터가 직접 연결 (응답 약 11ms) ✅. 인터넷과 공유기에는 열지 않음, Funnel 안 씀 | 실행 환경: A는 `.env` 주소 네 개를 B 컴퓨터 이름으로 바꿈 (A 인수인계 12/20 절) |
| 12/20 | **배포: A 컴퓨터의 Django·Vue를 터널로 공개** (B-1, 김시원·박상범 결정). 데이터 (수집·Kafka·Flink·ES·PostgreSQL·HDFS)는 B 컴퓨터 그대로 | SSAFY가 서버를 주지 않음. 화면·백엔드를 맡은 A가 고치면 바로 반영되고, B 컴퓨터 메모리를 더 쓰지 않음. 오라클 등 클라우드로 전부 옮기는 것은 발표 (12/24) 전 1~2일과 수집 공백이 들어 하지 않음 | 두 컴퓨터를 발표까지 켜 둠 (전원 연결, 절전·화면 끄기로 대기 모드에 들지 않게). 공개는 웹과 API만, ES·Kafka·DB 포트는 열지 않음. 공개 주소는 누구나 GMS 크레딧을 쓸 수 있어 발표 기간에만 켜 둠 🔸 |
| 12/21 | **가공이 빈 건수 일별 기록** (박상범): 원본별 '변환 실패'와 '값 없음'을 나누어 센다. 카테고리 없는 방송은 '매핑 확인 전'에 넣지 않는다 | 처음엔 빈 값을 모두 실패로 셌더니 12/20에 3만 줄이 나왔는데, 실제로는 무료 게임 가격·카테고리 없는 방송처럼 원래 null인 값이었음. 형식 오류는 0 | `pipeline-checks`에 `kind=quality` 문서 (항목 더함). Kibana 표 하나 더함 |
| 12/21 | **전체 랭킹** (박상범): 트렌드 API에 `sort` (trend·viewers·players)와 `on_sale`·`multi` 거르기를 더함 | 급상승 순서만으로는 작은 게임이 위로 올라오고, "지금 제일 많이 보는·하는 게임"을 볼 수 없음 | 계약 ④에 항목만 더함. 기본값은 예전과 같아 지금 화면은 그대로 |
| 12/21 | **급상승을 상승 점수로** (박상범): 1위 채널을 뺀 시청자 배율 (방송 3개 이상)과 스팀 동접 배율 (300명 이상, 2시간 안) 중 큰 것으로 줄 세움. `trend.status`에 `players` (동접 급상승)를 더함 | 12/21 급상승 상위 15개 중 12개가 방송 1~3개에 1위 채널이 시청자의 87~100%였음 (스트리머 한 명이 켠 것). 조건으로 거르면 목록이 거의 빔 | 계약 ④의 순서와 `status` 뜻이 바뀜 (A에게 알림). 홈의 "지금 뜨는 게임"도 같은 함수라 같이 바뀜 |
| 12/21 | **급상승 동접 신호에 '어제 같은 시각 대비' 더함** (박상범) | 기준선이 아직 1시간 평균이라 하루 종일 오른 게임이 1배로 보임 (Crab Game: 어제 이 시각의 2.9배인데 배율 0.996) | `trend.rise_basis`, `players_vs_yesterday` 더함. 화면은 basis에 따라 "평소의"/"어제 이 시간의" |
| 12/21 | **동접 수집 주기 줄임** (박상범) | 급상승 후보 (동접 300명 이상, 약 1,000개)가 51~1000위에 있어 동접이 1시간~하루에 한 번만 바뀜. 51~550위 1시간 → 20분, 551~1000위는 하루 → 1시간. 하루 호출 약 5만 → 8.4만 (스팀 한도 10만 안) |
| 12/21 | **LLM을 `claude-haiku-5-5`로** (김시원) | `gpt-4.1-mini`는 1회 약 18 credit, Haiku는 1 credit | `LLM_MODEL`로 바꿀 수 있음. 비용표 4.5 |
| 12/21 | **아이디·비밀번호 로그인** (박상범, 김시원 확인 전 🔸): 계정에 스팀 프로필을 등록하면 추천 첫 칸에 채움 | Steam OpenID는 스팀 사이트를 거쳐야 해서 시연이 번거로움. 비밀번호는 Django 기본 해시로만 저장 | 2.1 S4 (Steam 로그인)를 대신함. `backend/accounts`, API `/api/v1/account*` 더함. 김시원 서버에서 `python manage.py migrate` 필요 |
| 12/22 | **추천 점수에 플레이 기록 SVD를 더하고 HGB는 뺌** (김시원, 박상범 동의). 12/16의 "모델 학습 없음"을 대신함 | 평가용 NDCG@10 0.321 → 0.589, Hit@10 48.7% → 72.1%. HGB는 SVD만 쓴 것과 비슷함 | 4.8. API와 화면은 그대로. 추천 서버를 돌리는 컴퓨터에서 `python -X utf8 -m reco.svd`를 한 번 실행 (`reco/requirements.txt`의 scikit-learn 필요) |
| 12/22 | **트렌드 7일·30일 추이를 모은 기록에 가깝게** (박상범): `step=fine`이면 20분 (7d)·1시간 (30d) 평균, 모으기 전 앞쪽은 자름. 급상승 그래프 기본은 7일 | 하루 한 칸이면 모은 지 4일째라 점이 3~4개뿐이고 하루 안의 변화가 안 보임 | 계약 ④에 `step`만 더함 (기본 `day`는 그대로). 게임 상세 `series`에 `7d_fine`·`30d_fine` 더함 |
| 12/22 | **추이 기간을 1시간·1일·7일로** (박상범): 화면에서 30일을 빼고 1일 (5분 칸)을 더함. 그래프는 짧게 빈 곳 (4칸 이하, 5분 칸 이상이면 1시간 이하)은 잇고 길게 빈 곳은 끊음 | 수집을 12/19 저녁에 시작해 발표일까지 5일 남짓이라 30일은 7일과 같은 그래프였음. 하루 안의 흐름 (저녁에 몰림)은 1일이 잘 보여 줌 | 계약 ④에 `window=1d`만 더함 (30d는 API에 그대로). 게임 상세 `series.1d_fine` 더함 |
| 12/22 | **분당 채팅을 등급으로 보여 줌** (박상범): 조용 10 미만 · 보통 10~49 · 활발 50~199 · 폭주 200 이상, 기준을 화면에 적음 | 숫자만으로는 와닿지 않음. 12/22 값이 있는 101개 게임의 중앙값 15, 상위 10% 105, 상위 5% 187 | 화면만 바뀜. 계약 변화 없음 |
| 12/22 | **고른 기록에 계정을 남김** (박상범): `user_event.user_id` (null 가능) | 계정 메뉴의 "최근 고른 게임" | Kafka `user-events` 메시지는 그대로 (계약 ① 변화 없음). DB 칸만 더함, `migrate` 필요 |
| 12/22 | **화면 정리 (김시원 확인 전 🔸)** (박상범): 본문 폭 1680 → 1360px. 1760px 이상 화면에서는 본문 폭을 그대로 두고 오른쪽에 '지금 뜨는 게임 5'·'최근 소식' 칸을 붙임. 홈 '지금 뜨는 게임'은 최대 9개 (한 화면 5개, 아래 '방금 할인 시작' 5칸과 끝 맞춤). 추천 탭 아래 '추천 받는 순서' 3단계. 화면을 옮기면 맨 위부터 | 넓은 모니터에서 줄이 너무 길고 오른쪽이 비어 보임. 처음 온 사람이 추천 순서를 모름 | API `/api/v1/recent` 더함. 홈 `trending` 최대 8 → 9개 |
| 12/22 | **화면 확인용 임시 공개** (박상범): B 컴퓨터의 웹 (127.0.0.1:8080)만 Funnel로 잠깐 열어 다른 컴퓨터에서 프런트 브랜치를 확인 | 김시원이 다른 컴퓨터에서 브랜치 화면을 보려고. ES·Kafka·DB는 계속 tailnet only | "Funnel 안 씀" 규칙의 예외. 12/22 11시쯤 `tailscale funnel --https=443 off`로 닫음 ✅ |

### 6.6 둘이 맞춘 계약 (2026-12-16)

A (김시원)와 B (박상범) 사이에 오가는 데이터 7가지다. 항목과 예시는 "자세한 곳"에 한 번만 적고, 여기에는 정한 것만 모은다.

| # | 계약 | 정한 것 | 쓰는 사람 | 읽는 사람 | 자세한 곳 |
|---|---|---|---|---|---|
| ① | Kafka 메시지 | 방송 3곳은 `stream-viewers` 한 형식. `category_id`는 문자열, 한 바퀴는 같은 `polled_at`. 취소도 이벤트로 보냄 | 수집 원본 B · `user-events` A | B | 3.3 |
| ② | ES `games` 색인 | 벡터 1536차원·코사인. 정보·가격은 B, 문서·벡터는 A 필드. 둘 다 부분 갱신만 씀 | A · B | A | 3.6 |
| ③ | HDFS와 `/clean` | `/raw` 한 줄 = Kafka 메시지. 함께 쓰는 표 5개의 열. 비율은 0~1 | B (`game_docs`만 A) | A · B | 3.7 |
| ④ | 트렌드 API | `trend` 항목 이름을 모든 화면에서 같게. 빈 칸은 `null`, 쌓인 날만큼 보여 줌 | B | A | 5.3 |
| ⑤ | LLM 근거 | f1~f6은 종류마다 고정. 없으면 건너뜀. 이유의 숫자는 근거의 `values`와 대조 | A (값은 B의 색인에서) | A | 4.9 |
| ⑥ | 매핑 표 | `is_game`과 `app_id`로 네 상태를 나눔. 손으로 고친 값이 먼저. 별칭은 `games.aliases` | B (수동 파일은 A도) | A · B | 3.5 |
| ⑦ | 평가용 사용자 | `user_hash` 앞 8자리로 나눔 (학습 80 · 검증 10 · 평가 10). 통계와 학습은 학습용만 | 규칙이라 파일 없음 | A · B | 4.8 |

**함께 지킬 것**
- 저장은 UTC, 날짜 구분은 KST, API는 `+09:00`. 모르는 값은 `null`이고 0과 구분한다
- 항목을 더하는 것은 바로 하고 알린다. 이름·자료형·뜻을 바꾸거나 지울 때는 먼저 말하고, README를 고친 뒤 코드를 고친다
- 상대를 기다리지 않는다. A는 공유 데이터로, B는 이 문서의 JSON 예시로 먼저 만들고 12/18에 이어 붙인다

---

## 7. 화면 와이어프레임 (F1207, 선택)

[`데모_RAG.html`](데모_RAG.html)을 와이어프레임 겸 프로토타입으로 쓴다 (단일 파일. 프로필·실시간 수치·LLM 답·SVD + HGB 순위는 가짜, 리뷰·태그·가격·같이 하는 게임은 수집한 값). 화면 영역별 출처는 2.5 화면 목록과 같고, 핵심 화면은 아래와 같다.

| 화면 | 영역 | 표시 항목 | 출처 |
|---|---|---|---|
| 홈 | 상단 | 지금 뜨는 게임 카드 (배율, 스파크라인) | 집계 (`game-stats`) |
| 홈 | 가운데 | 방금 할인 시작 | 집계 (`alerts`) |
| 홈 | 하단 | 파티픽에서 많이 고르는 게임, 처리 흐름 표시 | 집계 (user-events) |
| 파티 추천 | 왼쪽 | 멤버 카드 (보유 수, 많이 한 게임, 직접 입력 표시) | 원본 (Steam / 사용자 입력) |
| 파티 추천 | 오른쪽 | 추천 카드 (멤버별 취향 유사도, 추가 비용, 이유와 근거, 배지, 최종 선택 버튼) | 추천 + 검색 + AI + 집계 |
| 게임 찾기 | 상단 | 검색창, 자연어 해석 칩 | AI |
| 게임 찾기 | 본문 | 게임 타일 | 검색 (`games`) |
| 트렌드 | 본문 | 플랫폼별 추이, 급상승, 장르 비중 | 집계 |
| 비교 | 본문 | 게임 2~3개 나란히 | 추천 + 검색 + 집계 |

**로딩·결과 없음·오류 화면**: 데모 왼쪽 아래 "화면 상태" 버튼 (정상 / 로딩 / 결과 없음 / 오류)으로 화면마다 2.5 표의 안내를 확인할 수 있다. "LLM 응답" 버튼 (정상 / 8초 초과 / 숫자 틀림)은 실패했을 때의 화면을, "순위 방식" 버튼 (검색 / SVD + HGB)은 기본과 실험 순위의 차이를 보여 준다. 하단에는 저장 항목과 "Valve·Steam과 관련 없음" 안내가 있다 (Steam 약관).

---

### 부록: 저장소 구조와 실행

```
final_sangbeompark_siwonkim_2/
├─ README.md               이 기획서
├─ CLAUDE.md               두 컴퓨터의 Claude가 함께 읽는 공통 규칙
├─ docs/                   인수인계 문서 (A 김시원, B 박상범)
├─ docker-compose.yml      실행 환경 (항상 켬 · batch · kibana)
├─ .env.example            .env에 넣을 항목 이름
├─ backend/                Django (A, 12/16 첫 버전). backend/trends/는 B
├─ frontend/               Vue (A, 12/16 첫 버전)
├─ reco/                   게임 문서, 추천 점수, SVD, 평가, LLM 이유 (A)
├─ dags/rag/               게임 문서·임베딩 작업 (A)
├─ dags/data/              수집·정제·집계 작업 (B)
├─ collectors/             방송·스팀·채팅 수집기 (B)
├─ streaming/              Flink 작업 (B)
├─ batch/                  Spark 작업 (B)
├─ infra/                  이미지 파일과 준비 상태 확인 스크립트 (B)
├─ mapping/                손으로 고친 매핑 표 (A·B)
├─ collect/                초기 데이터 수집 스크립트 (B, 끝남)
│  ├─ steam_owned_test.py  보유 게임 시험 수집 (1,000명)
│  ├─ steam_owned_full.py  보유 게임 본 수집
│  ├─ steam_store_items.py 스팀 상점 게임 정보 수집
│  ├─ batch_static.py      IGDB·Steam 앱 목록·SOOP·Twitch 기준 데이터
│  └─ build_share_data.py  팀 공유용 데이터 정리
├─ 서비스 흐름_RAG.html     단계별 흐름·RAG 추천 구조·실험
├─ 데모_RAG.html           화면 프로토타입
├─ 서비스 흐름.html, 데모.html   이전 학습 버전 (참고용)
├─ data/                   (git 제외) 팀 공유 데이터 압축을 여기에 품
└─ .env                    (git 제외) API 키, 비밀번호, 주소
```

**실행**: `.env`와 공유 데이터를 구글 드라이브에서 받아 위 위치에 두고, 저장소 최상위에서 실행한다. 자세한 순서는 [A 문서](docs/인수인계_A_김시원.md)와 [B 문서](docs/인수인계_B_박상범.md)에 있다.

| 하려는 일 | 명령 |
|---|---|
| 준비 상태 확인 | `python infra/check_setup.py --role B` (A는 `--role A`) |
| 항상 켜는 것 | `docker compose up -d --build` |
| 배치 | `docker compose --profile batch up -d --build` |
| 대시보드 | `docker compose --profile kibana up -d` |

`.gitignore`에 `data/`, `.env`, `**/.salt`를 넣는다. 수집 데이터와 salt는 재배포하지 않는다.

**참고 자료**: [Steam Web API 약관](https://steamcommunity.com/dev/apiterms) · [Kozyriev 데이터셋](https://www.kaggle.com/datasets/antonkozyriev/game-recommendations-on-steam) · [UCSD Steam](https://cseweb.ucsd.edu/~jmcauley/datasets.html#steam_data) · [hubertsidorowicz](https://www.kaggle.com/datasets/hubertsidorowicz/steam-games-dataset-daily-updates) · [FronkonGames](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset) · [Mendeley 동접·가격 이력](https://data.mendeley.com/datasets/ycy3sy3vj2/1) · [CHZZK Developers](https://chzzk.gitbook.io/chzzk) · [SOOP Open API](https://openapi.sooplive.com)
