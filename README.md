<div align="center">

<a href="https://desktop-vgbkitc.tailf18467.ts.net"><img src="docs/images/title.svg" width="420" alt="파티픽 PartyPick"></a>

**오늘 같이 할 게임을 한 번에.**

스팀 프로필을 넣으면 혼자 또는 친구 2~8명이 함께 할 게임을 AI가 고르고,<br>
이유와 지금 뜨는 분위기까지 보여 주는 웹 서비스

**추천 후보 게임 24,274개 · 혼자부터 최대 8명 · 방송 플랫폼 3곳과 스팀**

**[서비스 바로가기](https://desktop-vgbkitc.tailf18467.ts.net)** · [실행 방법](#실행-방법) · [기획서](docs/기획서.md) · [배포](docs/배포.md)

<img src="docs/images/demo.svg" width="800" alt="말로 조건을 쓰고 스팀 프로필 두 개로 추천을 받는 장면">

<sub>말로 조건을 쓰고 두 명의 스팀 프로필로 추천을 받는 실제 화면 (기다리는 시간은 줄임)</sub>

</div>

## 왜 만들었나

친구들과 모이면 "뭐 하지?"로 시간이 간다. 취향도 가진 게임도 다르고, 요즘 뜨는 게임은 방송 플랫폼마다 흩어져 있다. 파티픽은 **스팀 플레이 기록**으로 모두에게 맞는 게임을 고르고, **방송과 스팀의 실시간 데이터**로 지금 뜨는 정도를 함께 보여 준다.

## 주요 기능

### 🎮 혼자 또는 파티 추천

- 스팀 프로필 1~8개를 넣으면 모두에게 맞는 게임 10개와 추천 이유가 나온다
- "둘이서 할 만원 이하 협동 오픈월드 게임, 공포는 빼고"처럼 말로 쓰면 AI가 조건을 채운다
- 친구는 스팀 친구 목록에서 바로 고를 수 있고, 로그인해서 스팀 프로필을 등록하면 내 칸이 자동으로 채워진다
- 로그인하면 결과를 저장해 다시 볼 수 있고, 투표 주소를 보내면 친구는 로그인 없이도 같이 고른다
- "이 게임으로 할게요"를 누르면 홈의 "이번 주 파티픽에서 가장 많이 고른 게임"에 반영된다

<img src="docs/images/vote.svg" width="800" alt="결과를 저장하고 친구와 투표하는 장면">

### 📈 실시간 트렌드

- Twitch · 치지직 · SOOP 시청자를 5분마다, 스팀 동접을 게임 인기에 따라 5분~하루마다 모으고 1분마다 집계한다
- 평소보다 크게 오른 게임, 지금 많이 보는 방송, 방금 시작한 할인을 보여 준다

<img src="docs/images/home.svg" width="800" alt="파티픽 홈 화면">

### 🔍 화면별로 보기

| 급상승: 평소보다 시청자가 크게 오른 게임과 추이 | 방송: 플랫폼별 시청자 순위와 지금 하는 방송 |
|---|---|
| <img src="docs/images/trends.svg" alt="급상승 화면"> | <img src="docs/images/live.svg" alt="방송 화면"> |

| 동접: 스팀에서 지금 많이 하는 게임 | 게임 상세: 가격과 할인, 시청자와 동접 추이, 진행 중인 방송 |
|---|---|
| <img src="docs/images/players.svg" alt="동접 화면"> | <img src="docs/images/game.svg" alt="게임 상세 화면"> |

<sub>그림을 누르면 크게 볼 수 있다. 추이 그래프는 수집이 비었던 구간을 앞뒤 값으로 이어 그렸고, 실제 서비스에서는 길게 빈 구간을 끊어서 보여 준다.</sub>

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
4. **이유 쓰기**: 뽑힌 게임의 정보를 근거로 LLM이 추천 이유를 쓴다 (RAG). 순서는 바꾸지 않는다

일부러 숨긴 게임을 맞히게 한 평가 결과다 (평가용 파티, 2026-12-22).

| 방식 | 10개 안에 정답이 있던 파티 | 순위 점수 (NDCG@10) |
|---|---|---|
| 인기순 | 27.2% | 0.162 |
| SVD 넣기 전 | 48.7% | 0.321 |
| **파티픽** | **72.1%** | **0.589** |

평가 방법과 한계는 [기획서 4.8](docs/기획서.md#48-추천-방식과-평가)에 있다.

## 실행 방법

명령은 모두 **Windows PowerShell**로 저장소 최상위에서 차례로 실행한다. 수집부터 화면까지 한 컴퓨터에서 모두 띄우는 순서다. 추천 화면만 띄우기, 시험 돌리기, 문제 해결은 [자세한 실행 방법](docs/실행방법.md)에 있다.

### 준비물

| 이름 | 버전 · 내용 | 쓰는 곳 |
|---|---|---|
| Python | 3.12 | 백엔드, 추천, 수집기 |
| Node.js | 24 | 화면 |
| Docker Desktop | 메모리 약 10GB (배치까지 켜면 약 5GB 더) | Kafka, Flink, Elasticsearch, PostgreSQL, HDFS, Airflow |
| PowerShell | 7 (`pwsh`) | 수집기 등록 |
| `.env` | API 키와 비밀번호. Git에 없음 | 수집, 프로필 조회, LLM |
| `data/` | 게임 정보와 보유 게임 기록. Git에 없음 | 추천, 처음 데이터 넣기 |

`.env`와 `data/`는 팀 드라이브에서 받는다. 둘이 없어도 설치와 화면은 되지만 게임과 추천은 나오지 않는다.

### 1. 받기와 설치

```powershell
git clone https://lab.ssafy.com/s16/b05/pjt/999_final/final_sangbeompark_siwonkim_2.git
```
```powershell
cd final_sangbeompark_siwonkim_2
```
```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r backend\requirements.txt -r reco\requirements.txt -r collectors\requirements.txt
```
```powershell
npm ci --prefix frontend
```

### 2. `.env`와 데이터 넣기

`.env`를 저장소 최상위에 두고, 데이터 압축을 `data/`에 푼 뒤 준비 상태를 확인한다. 키 값은 화면에 나오지 않는다.

```powershell
Expand-Archive "$HOME\Downloads\partypick_data_20261216.zip" data
```
```powershell
.venv\Scripts\python infra\check_setup.py --role B --skip-services
```

`.env`를 새로 만들 때는 `.env.example`을 복사하고 [키 받는 곳](docs/실행방법.md#2-env와-데이터-넣기-a-b-공통)을 보고 채운다.

### 3. 추천 파일 만들기 (처음 한 번)

차례로 같이 하는 게임 통계, 플레이 기록 SVD, 게임 문서 임베딩이다.

```powershell
.venv\Scripts\python -X utf8 -m batch.coplay --no-index
```
```powershell
.venv\Scripts\python -X utf8 -m reco.svd
```
```powershell
.venv\Scripts\python -X utf8 -m reco.embed
```

### 4. 데이터 서비스 켜기

Kafka, Flink, Elasticsearch, PostgreSQL이 켜진다. 처음에는 이미지를 받느라 오래 걸린다. 확인 명령에서 `준비 끝`이 나오면 다음으로 간다.

```powershell
docker compose up -d --build
```
```powershell
.venv\Scripts\python infra\check_setup.py --role B
```

### 5. 처음 데이터 넣기 (한 번, 순서대로)

차례로 게임 색인, 같이 하는 게임, 방송 카테고리와 스팀 게임을 잇는 표다.

```powershell
.venv\Scripts\python -X utf8 -m batch.games_index
```
```powershell
.venv\Scripts\python -X utf8 -m batch.coplay
```
```powershell
.venv\Scripts\python -X utf8 -m batch.category_map
```

### 6. 수집기 켜기

방송, 동접, 가격, 리뷰, 채팅 수집기 등 7개를 작업 스케줄러에 등록하고 바로 켠다.

```powershell
pwsh -ExecutionPolicy Bypass -File collectors\register_task.ps1
```

방송이 10분쯤 쌓이면 5번의 `batch.category_map`을 한 번 더 실행한다. 치지직 카테고리는 수집한 방송에서 알아내기 때문이다.

### 7. 백엔드와 화면 켜기

`runserver`와 `npm run dev`는 창을 따로 연다.

```powershell
.venv\Scripts\python backend\manage.py migrate
```
```powershell
.venv\Scripts\python backend\manage.py runserver
```
```powershell
npm run dev --prefix frontend
```

<http://localhost:5173>을 연다. 서버를 켠 뒤 첫 추천은 데이터를 읽느라 20초쯤 걸린다.

### 8. 배치 켜기 (선택)

HDFS와 Airflow를 켜고, 원본 옮기기(매시)와 하루 집계(매일 06:00)를 시작한다.

```powershell
docker compose --profile batch up -d --build
```
```powershell
docker compose --profile batch exec airflow-scheduler airflow dags unpause raw_to_hdfs
```
```powershell
docker compose --profile batch exec airflow-scheduler airflow dags unpause daily_batch
```

### 잘 떴는지 확인하기

| 주소 | 무엇 | 정상이면 |
|---|---|---|
| <http://localhost:5173> | 화면 | 홈에 게임과 갱신 시각이 보임 |
| <http://127.0.0.1:8000/api/v1/trends> | 백엔드 | `data` 목록이 옴 |
| <http://127.0.0.1:8081> | Flink | `game-stats`, `side` 작업이 RUNNING |
| <http://127.0.0.1:8082> | Airflow (8번을 했을 때) | DAG 3개 |

### 끄기

백엔드와 화면은 켠 창에서 `Ctrl+C`를 누른다. 서비스와 수집기는 아래 명령으로 끈다.

```powershell
docker compose --profile batch stop
```
```powershell
Get-ScheduledTask -TaskName "PartyPick *" | Disable-ScheduledTask | Stop-ScheduledTask
```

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
