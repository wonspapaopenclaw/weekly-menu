# 주간 식단표 OCR 웹 (Weekly Menu)

**웹 페이지는 식단 "표시 전용"**입니다. 주간 식단표 **이미지**를 Hermes가 OCR해서
SQLite에 기록하면, 서버 현재(Asia/Seoul) 날짜 기준 **오늘 아침/점심/저녁**이
자동으로 보이는 페이지를 제공합니다.

## 두 가지 방식

| 방식 | 용도 |
|------|------|
| **Hermes CLI (`ingest.py`)** | ✅ **주력**. Hermes가 이미지 받아서 OCR → DB 기록. 웹 앱에 의존 안 함 |
| 웹 업로드 (`/upload`) | 선택. 웹에서 직접 이미지 업로드 → OCR → 확인 후 저장 (LM Studio 연결 필요) |

두 방식은 같은 `data/menu.db`를 공유하므로, 어느 쪽으로 입력해도 `GET /`에서 보입니다.

## Hermes CLI (주력)

이미지가 준비되면 Hermes가 아래처럼 실행합니다. LM Studio(`localhost:1234`)가 켜져 있어야 합니다.

```bash
cd weekly-menu
.venv/Scripts/python.exe ingest.py <이미지경로> --monday YYYY-MM-DD [--layout transposed|rows] [--model ID]
```

- `--monday`: 해당 주차의 월요일(YYYY-MM-DD). **주차의 실제 시작 월요일**을 넣어야 날짜 매핑이 맞습니다.
  (12/28~1/3 주차라면 `--monday 2026-12-28`. 12/31→1/1 연도 넘김도 자동 처리)
- `--print-only`: OCR 결과는 보여주되 DB에는 저장 안 함
- stdout = 읽은 메뉴 요약, stderr = `[db] placed=.. unplaced=..` 기록 확인

> OCR은 카테고리 라벨(국/찌개·찬·후식 등)을 제외하고 **메뉴 이름만** 추출합니다.
> 날짜가 안 읽힌 행은 `unplaced`로 나와 `--monday`를 다시 지정해 재실행하면 됩니다.

## 웹 동작 순서 (선택적)

1. `GET /upload` — 식단표 이미지(사진/스크린샷) + (선택) 이 주 월요일 날짜 입력
2. `POST /upload` — 이미지를 LM Studio `localhost:1234` 로 전송
   - 각 행(요일)의 아침/점심/저녁을 strict JSON으로 추출
   - **표에 날짜가 있으면 그 날짜** 사용, 없으면 **입력한 이 주 월요일**을 기준으로
     요일(월~일) → 실제 `YYYY-MM-DD` 로 계산
3. **`GET /upload/confirm/<token>` — 저장 전 확인 화면**: 원본 이미지와 함께 읽은
   날짜·요일·각 식사 칸이 보이므로, **잘못 들어간 메뉴는 칸에서 바로 수정·이동**하고
   날짜가 빠진 행은 날짜를 지정하면 됩니다. (수정 내용이 저장에 우선 적용)
4. `POST /upload/save/<token>` — SQLite `menu_item` 에 저장 (날짜별 upsert, 원본 JSON·원본 이미지 함께 보존)
   또는 `POST /upload/discard/<token>` — 버리기
5. `GET /` — 서버의 **현재 (Asia/Seoul) 날짜**를 조회해 오늘 아침/점심/저녁을 표시
   - 오늘이 DB에 없으면 빈 상태 + 업로드 안내를 표시

## 페이지 / API

| 경로 | 설명 |
|------|------|
| `GET /` | 오늘의 식단 (아침/점심/저녁) + 이번 주 미리보기 |
| `GET /upload` · `POST /upload` | 이미지 업로드 → OCR → **확인 화면**으로 이동 (모델 선택 가능) |
| `GET /upload/confirm/<token>` | OCR 결과 미리보기 · **칸 수정** · 원본 JSON |
| `POST /upload/save/<token>` · `POST /upload/discard/<token>` | (수정된 내용으로) 저장 / 버리기 |
| `GET /admin` | 날짜 관리 + 각 날짜의 **원본 OCR JSON·원본 이미지** 열람, 개별/기간/전체 삭제 |
| `GET /api/menu/<YYYY-MM-DD>` | 그 날짜 메뉴 JSON |
| `GET /api/menu/<YYYY-MM-DD>/raw` | 그 날짜에 저장된 **원본 OCR JSON** (감사) |
| `GET /api/health` | DB 상태 (총 몇일, 범위) |
| `GET /uploads/<이름>` | 업로드된 원본 이미지 |

> **OCR 품질 팁**: 표 경계 착오가 있으면 `--print-only`로 먼저 확인하고,
> 날짜가 안 읽히면 `--monday`를 다시 지정해 재실행합니다.

## 테스트

```bash
.venv\Scripts\python.exe tests\test_dates.py   # 날짜/요일 해석 회귀 테스트
.venv\Scripts\python.exe scripts\make_sample_menu.py  # 샘플 식단표 이미지 생성
```

## 로컬 실행

```bash
cd weekly-menu
python -m venv .venv
# Windows:  .venv\Scripts\activate        Linux/macOS:  source .venv/bin/activate
pip install -r requirements.txt
python app.py          # http://localhost:5000
```

> **LM Studio가 켜져 있어야** OCR이 됩니다 (기본 `http://localhost:1234/v1`, 모델 `allenai/olmocr-2-7b`).
> 다른 모델/포트/머신을 쓰려면 아래 env로 교체.

### 테스트 이미지 만들기 (선택)

```bash
python scripts/make_sample_menu.py   # scripts/sample_menu.png 생성
```

## 환경 변수

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `LMSTUDIO_URL` | `http://localhost:1234/v1` | LM Studio OpenAI 호환 엔드포인트 |
| `LMSTUDIO_MODEL` | `allenai/olmocr-2-7b` | 사용할 비전 모델 |
| `LMSTUDIO_API_KEY` | `lm-studio` | 로컬엔 어떤 값이나 동작 |
| `LMSTUDIO_TIMEOUT` | `240` (초) | OCR 요청 타임아웃 |
| `MENU_DB_PATH` | `data/menu.db` | SQLite 경로 |
| `PORT` | `5000` | 로컬 실행 포트 |
| `FLASK_SECRET_KEY` | (dev) | 배포 시 반드시 지정 |

## Docker

```bash
# 이미지 빌드
docker build -t weekly-menu .

# 실행 — LM Studio가 같은 호스트(Windows)에 있는 경우
docker run -d -p 5000:5000 \
  -v /volume1/docker/weekly-menu/data:/app/data \
  -e LMSTUDIO_URL=http://host.docker.internal:1234/v1 \
  weekly-menu
```

- **Synology(NAS)에 배포**할 때는 컨테이너가 호스트의 LM Studio에 닿게 해야 합니다.
  - Linux(Synology): `--add-host=host.docker.internal:host-gateway` 를 추가하거나
    `-e LMSTUDIO_URL=http://<호스트LAN-IP>:1234/v1` 로 지정.
  - LM Studio가 NAS Docker 네트워크에 열려 있는지 확인.
- `data` 볼륨이 SQLite DB를 보존합니다.

## GitHub

프로젝트가 GitHub 레포 구조로 되어 있습니다. `git init` 후 원격 연결/푸시를 하면 됩니다.
예:

```bash
cd weekly-menu
git init
git add .
git commit -m "weekly menu ocr: flask + sqlite + lm studio"
git remote add origin https://github.com/<username>/weekly-menu.git
git push -u origin main
```

> `.gitignore`가 `data/`(SQLite), `.venv/`, 테스트 이미지를 제외하므로
> DB·비밀정보는 절대 커밋되지 않습니다.

## 구조

```
weekly-menu/
├── app.py            # Flask 표시 페이지 (오늘/주간/admin/api) — 표시 전용
├── ingest.py         # Hermes CLI: 이미지 → OCR → DB 기록
├── db.py             # SQLite layer
├── ocr.py            # LM Studio OCR + 날짜 해석 + 카테고리 라벨 제거
├── requirements.txt
├── Dockerfile
├── data/
│   ├── menu.db     # (실행 시 생성, git 무시)
│   ├── tmp/        # 저장 전 확인 대기 JSON (git 무시)
│   └── uploads/    # 원본 이미지 보존 (git 무시)
├── static/style.css
├── templates/
│   ├── index.html    # 오늘의 식단 (표시 전용)
│   ├── upload.html   # (선택) 웹 업로드 경로
│   ├── confirm.html  # 저장 전 OCR 결과 확인·수정
│   └── admin.html
├── scripts/
└── tests/test_dates.py
```
