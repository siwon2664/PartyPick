<div align="center">

<img src="frontend/public/icon.svg" width="110" alt="파티픽 로고">

# 파티픽 PartyPick

**오늘 같이 할 게임을 한 번에.**

스팀 프로필을 넣으면 혼자 또는 친구 2~8명이 함께 할 게임을 AI가 고르고,<br>
이유와 지금 뜨는 분위기까지 보여 주는 웹 서비스

[실행 방법](docs/실행방법.md) · [기획서](docs/기획서.md) · [배포](docs/배포.md)

<img src="docs/images/demo.svg" width="800" alt="스팀 프로필 두 개와 조건을 넣고 추천을 받는 장면">

<sub>두 명의 스팀 프로필로 추천을 받는 실제 화면 (기다리는 시간은 줄임)</sub>

</div>

## 왜 만들었나

친구들과 모이면 "뭐 하지?"로 시간이 간다. 취향도 가진 게임도 다르고, 요즘 뜨는 게임은 방송 플랫폼마다 흩어져 있다. 파티픽은 **스팀 플레이 기록**으로 모두에게 맞는 게임을 고르고, **방송과 스팀의 실시간 데이터**로 지금 뜨는 정도를 함께 보여 준다.

## 주요 기능

### 🎮 혼자 또는 파티 추천

- 스팀 프로필 1~8개를 넣으면 모두에게 맞는 게임 10개와 추천 이유가 나온다
- "넷이서 할 만원 이하 협동 게임, 공포는 빼고"처럼 말로 쓰면 AI가 조건을 채운다
- "이 게임으로 할게요"를 누르면 홈의 "파티픽에서 많이 고르는 게임"에 반영된다

### 📈 실시간 트렌드

- Twitch · 치지직 · SOOP 시청자와 스팀 동접을 모아 1분마다 집계한다
- 평소보다 크게 오른 게임, 지금 많이 보는 방송, 방금 시작한 할인을 보여 준다

<img src="docs/images/home.svg" width="600" alt="파티픽 홈 화면">

| 급상승 | 방송 |
|---|---|
| <img src="docs/images/trends.svg" alt="급상승 화면"> | <img src="docs/images/live.svg" alt="방송 화면"> |

### 🔍 게임 상세

가격과 할인 남은 기간, 지금 시청자와 동접, 추이, 진행 중인 방송을 한 화면에서 본다.

<img src="docs/images/game.svg" width="600" alt="게임 상세 화면">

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

1. **조건 필터**: 인원, 가격, 태그, 한국어 지원에 맞지 않는 게임을 뺀다
2. **멤버별 점수**: 태그, 게임 설명, 같이 하는 게임, 인기, 플레이 기록 (SVD)을 더한다
3. **파티 합산**: 누군가에게 많이 안 맞는 게임은 순위를 내리고 상위 10개를 뽑는다
4. **이유 쓰기**: LLM이 고른 게임의 정보를 근거로 이유를 쓴다 (RAG). 순서는 바꾸지 않는다

일부러 숨긴 게임을 맞히게 한 평가 결과다 (평가용 파티, 2026-12-22).

| 방식 | 10개 안에 정답이 있던 파티 | 순위 점수 (NDCG@10) |
|---|---|---|
| 인기순 | 27.2% | 0.162 |
| SVD 넣기 전 | 48.7% | 0.321 |
| **파티픽** | **72.1%** | **0.589** |

평가 방법과 한계는 [기획서 4.8](docs/기획서.md#48-추천-방식과-평가)에 있다.

## 실행 방법

Python 3.12, Node.js 24, Docker Desktop이 필요하다. `.env`(API 키)와 `data/`(팀 데이터)는 Git에 없고 팀 드라이브에서 받는다.

**1. 설치** (Windows PowerShell, 저장소 최상위)

```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r backend\requirements.txt -r reco\requirements.txt -r collectors\requirements.txt
```
```powershell
npm ci --prefix frontend
```

**2. 데이터 서비스 켜기** (Kafka, Flink, Elasticsearch, PostgreSQL)

```powershell
docker compose up -d --build
```

**3. 백엔드와 화면 켜기** (`runserver`와 `npm run dev`는 창을 따로 연다)

```powershell
.venv\Scripts\python backend\manage.py migrate
```
```powershell
.venv\Scripts\python backend\manage.py runserver
```
```powershell
npm run dev --prefix frontend
```

<http://localhost:5173>을 연다. 처음에는 **데이터 넣기, 추천 파일 만들기, 수집기 켜기**를 한 번 해야 게임이 보인다. 순서와 문제 해결은 [실행 방법](docs/실행방법.md)에 있다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `frontend/` · `backend/` | Vue 화면 · Django API |
| `reco/` | 추천 점수, SVD, 평가, LLM 이유 |
| `collectors/` | 방송, 스팀, 채팅 수집기 |
| `streaming/` · `batch/` · `dags/` | Flink · Spark · Airflow 작업 |
| `infra/` · `docker-compose.yml` | 실행 환경 |
| `docs/` | 기획서, 실행 방법, 배포, 인수인계 |

코드에 "README 4.8"처럼 적힌 번호는 [기획서](docs/기획서.md)의 장 번호다.

## 팀

| 이름 | 맡은 일 |
|---|---|
| 박상범 (팀장) | 데이터: 수집, 실시간 처리, 배치, 실행 환경 |
| 김시원 | 추천 서비스: AI, 백엔드, 화면, 평가 |

SSAFY 16기 관통 프로젝트 · 2026-12-10 ~ 2026-12-24<br>
데이터 출처: Steam, Twitch, 치지직, SOOP, IGDB, Kaggle ([목록과 이용 조건](docs/기획서.md#3-데이터-설계-f1203))
