<div align="center">

<img src="docs/images/title.svg" width="420" alt="파티픽 PartyPick">

**오늘 같이 할 게임을 한 번에.**

스팀 프로필을 넣으면 24,274개 게임 중에서 혼자 또는 최대 8명이 함께 할 게임을 골라 주는 웹 서비스

[발표 자료](docs/발표자료.pdf) · [기획서](docs/기획서.md) · [실행 방법](docs/실행방법.md)

<img src="docs/images/demo.svg" width="800" alt="말로 조건을 쓰고 스팀 프로필 두 개로 추천을 받는 장면">

</div>

<table>
<tr><td><b>기간</b></td><td>2026-12-10 ~ 2026-12-24 (SSAFY 16기 관통 프로젝트)</td></tr>
<tr><td><b>팀</b></td><td>2명 (김시원, 박상범)</td></tr>
<tr><td><b>김시원</b></td><td>추천 점수와 평가, 추천 · 투표 API, 추천 · 투표 화면, 배포</td></tr>
<tr><td><b>박상범</b> (팀장)</td><td>데이터 수집, 실시간 처리, 배치, 트렌드 · 로그인 API, 화면 디자인</td></tr>
<tr><td><b>결과</b></td><td>숨긴 게임 맞히기에서 인기순 27.2% → <b>72.1%</b></td></tr>
</table>

## 왜 만들었나

친구들과 모이면 "뭐 하지?"로 시간이 간다. 취향도 가진 게임도 다른데, 보통의 추천은 한 사람만 본다. 파티픽은 **모두의 스팀 플레이 기록**을 함께 보고, 한 명이라도 크게 안 맞는 게임은 뒤로 보낸다.

## 주요 기능

| 🎮 혼자 또는 파티 추천 | 📈 실시간 트렌드 |
|---|---|
| <img src="docs/images/vote.svg" alt="결과를 저장하고 친구와 투표하는 장면"><br>• 스팀 프로필 1~8개로 모두에게 맞는 게임 10개와 추천 이유<br>• "둘이서 할 만원 이하 협동 게임"처럼 말로 쓰면 AI가 조건을 채움<br>• 스팀 친구 목록에서 바로 골라 파티에 넣기<br>• 결과 저장 (로그인), 친구는 로그인 없이 투표 | <img src="docs/images/home.svg" alt="파티픽 홈 화면"><br>• 방송 시청자는 5분마다, 스팀 동접은 인기에 따라 5분~하루마다 수집<br>• 1분마다 집계해 평소보다 크게 오른 게임 찾기<br>• 채팅이 뜨거운 게임과 방금 시작한 할인<br>• 이번 주 파티픽에서 가장 많이 고른 게임 |

| 급상승: 평소보다 시청자가 크게 오른 게임과 추이 | 방송: 플랫폼별 시청자 순위와 지금 하는 방송 |
|---|---|
| <img src="docs/images/trends.svg" alt="급상승 화면"> | <img src="docs/images/live.svg" alt="방송 화면"> |

| 동접: 스팀에서 지금 많이 하는 게임 | 게임 상세: 가격과 할인, 시청자와 동접 추이, 진행 중인 방송 |
|---|---|
| <img src="docs/images/players.svg" alt="동접 화면"> | <img src="docs/images/game.svg" alt="게임 상세 화면"> |

<sub>그림을 누르면 크게 볼 수 있다. 추이 그래프는 수집이 비었던 구간을 앞뒤 값으로 이어 그렸고, 실제 서비스에서는 길게 빈 구간을 끊어서 보여 준다.</sub>

## 팀원별 한 일

### 김시원: 추천 · 백엔드 · 배포

| 분야 | 한 일 | 코드 |
|---|---|---|
| 추천 | 태그, 문서 벡터, 같이 하는 게임, SVD, 인기를 합친 점수와 파티 합산 | [`reco/methods.py`](reco/methods.py), [`reco/svd.py`](reco/svd.py) |
| 평가 | 게임을 숨기고 맞히게 하는 평가셋, 방식별 비교 | [`reco/make_eval_set.py`](reco/make_eval_set.py), [`reco/evaluate.py`](reco/evaluate.py) |
| AI | 고른 게임의 추천 이유 쓰기 (RAG), 문장을 검색 조건으로 바꾸기 | [`reco/llm.py`](reco/llm.py) |
| 백엔드 | 추천, 파티 저장, 투표, 게임 상세 API, 호출 한도와 보안 설정 | [`backend/recommend/`](backend/recommend), [`backend/config/`](backend/config) |
| 배포 | 화면과 API를 한 서버로 묶어 공개 | [`backend/serve.py`](backend/serve.py) |
| 화면 | 추천 조건 입력과 투표 화면. 추천 결과 화면은 함께 만들었다 | [`FilterForm.vue`](frontend/src/components/FilterForm.vue), [`VoteView.vue`](frontend/src/views/VoteView.vue), [`PartyView.vue`](frontend/src/views/PartyView.vue) |

### 박상범 (팀장): 데이터 · 실시간 처리 · 화면

| 분야 | 한 일 | 코드 |
|---|---|---|
| 수집 | 방송 시청자, 스팀 동접, 가격, 리뷰, 채팅을 모아 Kafka로 보내기 | [`collectors/`](collectors) |
| 실시간 처리 | 1분 집계, 급상승과 할인 감지, 채팅과 최종 선택 집계 (Flink) | [`streaming/`](streaming) |
| 배치 | HDFS에 원본 쌓기, 매일 정제와 집계 (Spark, Airflow) | [`batch/`](batch), [`dags/data/`](dags/data) |
| 백엔드 | 트렌드 API, 로그인과 스팀 친구 API, 게임 선택 기록 API | [`backend/trends/`](backend/trends), [`backend/accounts/`](backend/accounts), [`backend/events/`](backend/events) |
| 실행 환경 | Docker Compose로 전체 구성, 설정 확인 스크립트 | [`docker-compose.yml`](docker-compose.yml), [`infra/`](infra) |
| 화면 | 전체 디자인 다듬기, 방송 · 동접 · 게임 상세 화면. 홈과 추천 결과 화면은 함께 만들었다 | [`LiveView.vue`](frontend/src/views/LiveView.vue), [`PlayersView.vue`](frontend/src/views/PlayersView.vue), [`GameView.vue`](frontend/src/views/GameView.vue) |

## 시스템 구성

```mermaid
flowchart LR
  A[Twitch · 치지직 · SOOP · Steam] --> B[수집기<br/>Python]
  B --> K[(Kafka)]
  K --> F[1분 집계 · 급상승 · 할인 감지<br/>Flink]
  F --> E[(Elasticsearch)]
  B -->|매시| H[(HDFS)]
  H --> S[매일 정제 · 집계<br/>Airflow + Spark]
  S --> E
  E --> D[API<br/>Django]
  P[미리 만든 추천 파일<br/>문서 벡터 · 같이 하는 게임 · SVD] --> D
  D <-->|추천 이유 · 문장 해석| L[LLM<br/>GMS]
  D <--> V[화면<br/>Vue]
  D -->|고른 게임| K
```

| 분야 | 기술 |
|---|---|
| 실시간 처리 | Kafka, Flink |
| 배치 | HDFS, Spark, Airflow |
| 저장과 조회 | Elasticsearch, PostgreSQL, Kibana |
| 백엔드 · 화면 | Django, Vue 3 |
| AI | 플레이 기록 SVD, 문서 임베딩 (`text-embedding-3-small`), LLM (`claude-haiku-5-5`) |

## 추천은 이렇게 고른다

1. **조건 거르기**: 인원, 가격, 태그, 한국어 지원에 맞지 않는 게임을 뺀다
2. **사람마다 점수**: 다섯 가지 점수를 더한다. 해 본 게임이 많을수록 SVD를 더 크게 본다
3. **파티로 합치기**: `평균 순위 − max(0, 0.5 − 가장 안 맞는 사람의 순위)`. 한 명만 좋아하는 게임보다 모두가 괜찮아할 게임이 앞에 온다
4. **이유 쓰기**: 뽑힌 게임의 정보를 근거로 LLM이 이유를 쓴다. 순서는 바꾸지 않는다

## 평가

스팀에는 "좋아요" 데이터가 없어서 플레이 시간으로 정답을 만들었다. 2시간 이상, 그 게임의 중앙값 이상 했으면 좋아한 게임으로 본다. 사용자를 학습 80 · 검증 10 · 평가 10으로 나누고, 좋아한 게임의 약 20%를 숨긴 뒤 추천 10개 안에 나오는지 셌다. (평가용 파티, 2026-12-22)

| 방식 | 10개 안에 정답이 있던 파티 | 순위 점수 (NDCG@10) |
|---|---|---|
| 인기순 | 27.2% | 0.162 |
| SVD 넣기 전 | 48.7% | 0.321 |
| **파티픽 (서비스)** | **72.1%** | **0.589** |
| SVD + HGB (비교 실험) | 72.7% | 0.584 |

## 고민과 결정

- **SVD를 넣었다.** 태그와 설명만으로는 사람들이 실제로 함께 즐기는 게임을 알기 어려웠다. 플레이 기록을 게임마다 숫자 64개로 압축해 더하니 48.7%에서 72.1%로 올랐다.
- **HGB는 뺐다.** 정답을 주고 학습하는 모델도 비교했지만 결과가 비슷해서, 관리할 모델을 늘리지 않았다.
- **LLM에게 순서를 맡기지 않았다.** 이전 평가셋에서 LLM이 다시 골라도 뚜렷이 좋아지지 않아, 이유를 쓰는 일만 맡겼다.
- **기록이 적은 사람은 SVD를 작게 본다.** 전체 점수는 조금 낮아지지만(0.596 → 0.589), 게임을 적게 해 본 사람의 추천이 나빠지지 않는다.

**한계**: 추천 후보의 46%는 학습용 사용자 중 해 본 사람이 없는 게임이라 상위에 거의 나오지 않는다. 오래 했다고 꼭 좋아한 것도 아니다. 자세한 내용은 [기획서 4.8](docs/기획서.md#48-추천-방식과-평가)에 있다.

## 실행과 데이터

실행 순서는 [실행 방법](docs/실행방법.md)에 있다. 플레이 기록 등 수집한 데이터와 API 키는 **공개하지 않아서**, 이 저장소만으로는 게임과 추천이 나오지 않는다.

이 저장소는 팀 저장소를 포트폴리오용으로 옮긴 것이다. 커밋 기록은 그대로 두고 팀 내부 문서와 이메일만 뺐다.

데이터 출처: Steam, Twitch, 치지직, SOOP, IGDB, Kaggle ([목록과 이용 조건](docs/기획서.md#3-데이터-설계-f1203)). 화면 속 게임 이미지의 권리는 각 게임사에 있다.
