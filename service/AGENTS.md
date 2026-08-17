# AGENTS.md — 멀티모달 딥페이크 탐지 대시보드

이 문서는 코딩 에이전트를 위한 작업 지시서입니다.
**작업 전에 3장(불변 규칙)을 반드시 읽고, 위반하는 변경은 하지 마십시오.**

---

## 0. 환경 설정

서버 설정은 이전 프로젝트(p3_dacon)와 **동일한 규약**을 씁니다. 바꾸지 마십시오.

```
SERVER_HOST      = 0.0.0.0
SERVER_PORT      = 8000
PYTHON           = 3.12
PROJECT_ROOT     = /home/scuty/project/bitamin/multimodal
DATA_ROOT        = /data/scuty/bitamin
```

아래는 아직 미정입니다. **추측해서 채우지 말고 사람에게 물어보십시오.**

```
LAVDF_RAW        = ⟨LAV-DF 원본 경로⟩
LAVDF_SUBSET     = ⟨재인코딩 subset 경로⟩
GEND_CKPT        = ⟨GenD LinearProbe 가중치 · 없으면 비움⟩
AASIST_CKPT      = ⟨AASIST-Robust 가중치 · 없으면 비움⟩
GMU_CKPT         = ⟨GMU 4-class 가중치 · 없으면 비움⟩
```

경로·가중치는 `.env`로 주입합니다 (`.env.example` 복사). 코드에 하드코딩하지 마십시오.

---

## 1. 목표

영상을 업로드하면 **어느 쪽(영상/음성)이 조작됐는지** 판정하고,
**어느 시간 구간이 의심스러운지** 보여주고, **보고서로 출력**하는 웹 서비스.

- 마감: **2026-08-28 발표** (기능 동결 8/26)
- 팀 4인 프로젝트. 이 저장소는 전처리 + 서비스 레이어 담당.
- 4-class: `real` / `audio_fake` / `video_fake` / `both_fake`

### 현재 전략

대시보드를 **먼저 완성**하고, 팀원 모델이 나오면 **어댑터 3개만 교체**합니다.
따라서 지금 우선순위는 "모델 성능"이 아니라 "교체 가능한 구조"입니다.

---

## 2. 현재 상태 — 무엇이 진짜이고 무엇이 임시인가

| 구성 | 상태 | 비고 |
|---|---|---|
| 프론트 (`static/index.html`) | **완성** | 단일 HTML. 수정 최소화 |
| FastAPI 서버 | **완성** | 엔드포인트 5개 |
| 전처리 | 골격 완성 | **ffmpeg 파라미터가 임시값** |
| 영상 브랜치 | `reference` | CLIP ViT-L 실추론. 판정은 zero-shot 프롬프트 = **미검증** |
| 음성 브랜치 | `reference` | 실제 파형 읽음. 스펙트럼 평탄도 = **탐지 아님** |
| 융합 | `reference` | 규칙 결합. **평가 규칙의 baseline** |
| 임계값 | **임시값** | 측정 후 교체 필요 |

브랜치 상태는 `validated` / `reference` / `stub` 세 단계이며,
하나라도 `validated`가 아니면 결과 전체가 `operational_test`로 표시됩니다.

---

## 3. 불변 규칙 — 위반 금지

### 3-1. 계약을 임의로 바꾸지 말 것

`result.json` 스키마(5장)는 팀 4인의 공유 계약입니다.
필드 추가·삭제·이름 변경은 **사람의 승인 없이 하지 마십시오.**
바꿔야 한다면 `contracts.py` · 프론트 `CONFIG` · 본 문서를 **동시에** 고치고 사람에게 알리십시오.

### 3-2. 프론트는 판정하지 않는다

score 계산, 의심 구간 추출, 임계값 적용은 **전부 서버(`pipeline.py`)에서** 합니다.
프론트에 판정 로직을 추가하지 마십시오. 프론트는 받은 값을 그리기만 합니다.

### 3-3. 없는 것을 있는 척하지 않는다

- 스텁/미검증 상태는 화면·보고서에 **반드시** 표시됩니다. 이 표시를 제거하지 마십시오.
- 검증 배너, `validity` 필드, 보고서 도장, "참고 예시" 라벨은 안전장치입니다.
- 서버가 없을 때 가짜 분석 결과를 만들지 마십시오. 업로드는 잠기는 것이 정상입니다.

### 3-4. 설명 레이어는 근거를 만들지 않는다

설명 문단은 `verdict` / `suspicious_segments` / `reliability` **세 필드만** 입력으로 씁니다.
다음을 출력하면 안 됩니다:
- 픽셀·시각 아티팩트 언급 ("블렌딩 흔적", "경계 부자연스러움")
- 생성 도구명 추정 ("wav2lip으로 보임")
- 법적 판단 ("위조죄에 해당")
- 신원 추정

### 3-5. 전처리를 건너뛰는 경로를 만들지 말 것

업로드 영상은 반드시 `preprocess.reencode()`를 통과해야 합니다.
학습 데이터와 코덱 분포가 다르면 점수가 무의미해집니다.
(과거 FakeAVCeleb에서 metadata 단독 AUC 0.974가 나온 shortcut 사례가 있습니다.)

### 3-6. 임계값은 두 곳에 있다

`pipeline.CUTS` 와 프론트 `CONFIG.cuts` 는 **항상 같은 값**이어야 합니다.
하나만 고치면 화면 등급과 보고서 등급이 갈립니다. 반드시 함께 수정하십시오.

### 3-7. GPU worker는 1개

`ThreadPoolExecutor(max_workers=1)`. 늘리면 VRAM에서 충돌합니다.

---

## 4. 디렉터리 구조

```
service/
├── app.py                  FastAPI 라우터 · 모델 lifespan 로딩 · uvicorn.run
├── pyproject.toml          Python 3.12 · 의존성
├── .env.example            → .env 로 복사해 사용
├── pipeline.py             ★ 판정·등급·구간·신뢰도를 결정하는 유일한 곳
├── contracts.py            pydantic 스키마 = 계약 검증
├── preprocess.py           재인코딩 · 얼굴 crop 준비 · SHA-256
├── jobs.py                 job 상태 (메모리 dict)
├── selftest.py             서버 없이 파이프라인만 실행
├── branches/
│   ├── video_gend.py       ← 교체 지점 1
│   ├── audio_aasist.py     ← 교체 지점 2
│   └── fusion_gmu.py       ← 교체 지점 3
├── dashboard.html          프론트 (단일 파일) — /dashboard 가 서빙
├── static/                 정적 자산 (선택)
├── media/                  정규화된 영상 (job_id별)
└── requirements.txt
```

**교체 지점 3개 외의 파일은 모델 변경 시 수정 대상이 아닙니다.**

---

## 5. 데이터 계약

### 5-1. 브랜치가 내야 하는 것 — 3개

```python
{
  "score":     float,   # 0~1, 영상 전체
  "timeline":  [{"start_sec": float, "end_sec": float, "fake_score": float}, ...],
  "embedding": [float, ...],   # GMU 입력
}
```

- `timeline`은 **겹쳐도 되고, 프레임 단위여도 되고, 개수 제한 없습니다.**
  프론트가 각 시점의 최대값으로 그립니다.
- 영상 embedding = 1024-D (CLIP 분류 직전)
- 음성 embedding = 160-D (AASIST segment 평균)

### 5-2. 두 트랙 — 헷갈리면 타임라인이 빕니다

```
                    ┌─ [판정 트랙] embedding → GMU → 4-class → level
브랜치 원시 출력 ───┤
                    └─ [설명 트랙] timeline → 구간 추출 → 화면 타임라인
```

- GMU는 브랜치를 **대체하지 않습니다.** 위에 올라가는 층입니다.
- **GMU embedding에는 시간 정보가 없습니다.** 프레임/구간을 평균낸 값입니다.
- 따라서 **의심 구간은 브랜치 timeline에서만** 나옵니다.
- 브랜치가 `embedding`만 주고 `timeline`을 안 주면 판정은 뜨지만 타임라인이 빕니다.

### 5-3. 전체 결과

```json
{
  "job_id": "J-A3F9C2",
  "display_name": "sample.mp4",
  "source": "upload",
  "video_url": "/media/J-A3F9C2/normalized.mp4",
  "duration_sec": 8.90,
  "analyzed_window": { "start_sec": 0.0, "end_sec": 8.90 },
  "verdict": { "class": "video_fake", "level": "high", "fusion": "..." },
  "branches": [
    { "id": "video", "label": "영상", "model": "...", "agg": "...",
      "available": true, "score": 0.8412, "level": "high", "timeline": [...] },
    { "id": "audio", "label": "음성", "model": "...", "agg": "...",
      "available": true, "score": 0.0312, "level": "low", "timeline": [...] }
  ],
  "suspicious_segments": [
    { "start_sec": 5.11, "end_sec": 5.79, "branches": ["video"], "peak": 0.962 }
  ],
  "reliability": { "dataset": "...", "note": "..." },
  "validity": { "level": "operational_test", "branches": {...},
                "unvalidated": [...], "note": "..." },
  "meta": { "preprocessed": true, "ood_warning": false, "sha256": "..." },
  "versions": { "pipeline": "v0.4", "video": "...", "audio": "...", "fusion": "..." },
  "analyzed_at": "2026-08-13T05:22:10Z"
}
```

`contracts.py`가 런타임에 검증합니다. 위반 시 job이 `failed`로 떨어집니다.

### 5-4. 싱크 브랜치

현재 **제외**되어 있습니다 (결과물 없음).
연동되면 `pipeline.py`의 `branches` 배열에 항목 하나만 추가하면 화면이 자동 반영됩니다.

---

## 6. 서버 실행 규약

이전 프로젝트(p3_dacon)의 `api/main.py` 규약을 그대로 따릅니다.

```bash
cd $PROJECT_ROOT/service
cp .env.example .env          # 최초 1회
python app.py                 # 규약 방식 (uvicorn.run 내장, reload=True)

# 동등한 명령
uvicorn app:app --host 0.0.0.0 --port 8000
```

접속: `http://<서버IP>:8000/dashboard`

**host/port를 임의로 바꾸지 마십시오.** 이전 프로젝트와 동일해야 팀이 헷갈리지 않습니다.

### 엔드포인트

| 메서드 | 경로 | 용도 |
|---|---|---|
| GET | `/` | JSON 안내 (이전 규약) |
| GET | `/health` | 서버 상태 (이전 규약) |
| GET | `/dashboard` | 대시보드 HTML (이전 규약) |
| GET | `/api/health` | `/health`와 동일 응답. 프론트가 쓰는 경로 |
| POST | `/api/analyze` | multipart 업로드 → `{job_id}` |
| GET | `/api/jobs/{id}` | 폴링 (`queued`/`running`/`done`/`failed`) |
| GET | `/api/jobs` | 분석 기록 |
| GET | `/media/{job_id}/{name}` | 정규화된 영상 |
| — | `/static/*` | 정적 자산 |

**`/health`와 `/dashboard`는 이전 프로젝트 규약이므로 제거하지 마십시오.**
대시보드 HTML은 `service/dashboard.html` 또는 `service/static/index.html` 둘 다 인식합니다.

**CORS는 이미 열려 있습니다.** 제거하지 마십시오 — 대시보드를 다른 출처에서 열 수 있어야 합니다.

### 외부 시연

```bash
cloudflared tunnel --url http://localhost:$SERVER_PORT
```
계정·포트 개방 불필요. 프론트는 `index.html?api=https://xxxx.trycloudflare.com` 로도 붙습니다.

### sudo 없는 환경

`preprocess.py`가 ffmpeg를 자동 탐색합니다: `FFMPEG_BIN` → PATH → imageio-ffmpeg → static-ffmpeg.
없으면 `pip install static-ffmpeg`. **ffprobe는 쓰지 않습니다** (cv2로 길이를 읽습니다).

---

## 7. 데이터 위치

| 항목 | 경로 |
|---|---|
| 프로젝트 루트 | `/home/scuty/project/bitamin/multimodal` |
| 서버 코드 | `$PROJECT_ROOT/service` |
| 데이터 루트 | `/data/scuty/bitamin` |
| 기존 재인코딩본 (FakeAVCeleb, `src/reencode.py` 출력) | `/data/scuty/bitamin/reencoded_av` |
| ~~`/data/scuty/bitamin/reencoded`~~ | 구버전. 일부 파일에 오디오 트랙 없음(`-an` 버그). 참조하지 말 것 |
| DVC 캐시 | `/data/scuty/bitamin/dvc-cache` |
| LAV-DF 원본 | ⟨0장 참조⟩ |
| LAV-DF subset (재인코딩) | ⟨0장 참조⟩ |

- Git: `scuty31/BITAmin_Multimodal`, 브랜치 `jihoon-eda-preprocessing`
- DVC 원격: Google Drive. **압축 아카이브 단위로 추적**하십시오.
  개별 파일 수천 개를 추적하면 원격 백엔드 성능이 크게 저하됩니다.
- `DVC_SITE_CACHE_DIR` 우회가 필요할 수 있습니다 (site cache 권한 문제).

### 데이터셋 특성 — 코드 판단에 영향

**LAV-DF** (융합 학습용, 외부 데이터셋)
- 영상 조작 = **Wav2Lip** (입 주변만), 음성 조작 = SV2TTS
- 영상 평균 8.58초, **조작 구간 평균 0.65초 (전체의 7.6%)**
- → 전체 평균 집계는 신호를 희석시킵니다. **상위 k 평균 또는 max를 쓰십시오.**

**FakeAVCeleb** (기존 실험용)
- 구버전 재인코딩본(`/data/scuty/bitamin/reencoded`)에 `-an` 플래그로 음성이 없는 파일이 있습니다.
  `reencoded_av`(`src/reencode.py` 출력)는 `-map 0:a?`로 오디오를 보존하므로 이 문제가 없습니다.
- identity 기준 `GroupKFold` 필수 (leakage 방지)

---

## 8. 남은 작업 — 우선순위 순

### P0. 전처리 파라미터 교체 ★ 최우선 — 완료 (2026-08-13)

`preprocess.py`의 `reencode()`를 `src/reencode.py`(학습 데이터 재인코딩 스크립트) 파라미터로 교체 완료.
`-preset medium` → `fast`, 불필요한 강제 `-r 25` 제거, `-map 0:v:0 -map 0:a?` 명시적 스트림 매핑 추가.

확인 결과: 해상도(224×224)·fps(25)는 소스가 이미 해당 값이라 별도 변환 불필요.
오디오 샘플레이트 16kHz mono aac 128k 유지. `-an` 플래그 없음 확인.

**완료 조건:** 재인코딩 결과가 기존 `/data/scuty/bitamin/reencoded_av` 파일과 동일 파라미터 — 통과
(주의: `/data/scuty/bitamin/reencoded`는 구버전이라 기준으로 쓰지 말 것. 위 7장 참조)

### P1. 서버 기동 확인

```bash
python selftest.py <영상파일>     # ① 파이프라인만
uvicorn app:app --host $SERVER_HOST --port $SERVER_PORT   # ② 서버
```

**①을 먼저 하십시오.** 실패하면 원인이 모델, ①은 되는데 ②가 안 되면 원인이 웹입니다.

**완료 조건**
- [ ] `/api/health` 응답
- [ ] 업로드 → 결과 화면 → 보고서 3종 다운로드
- [ ] 브랜치 출력에서 필드를 빼면 job이 `failed`
- [ ] `cloudflared` 주소로 다른 기기 접속

### P2. 영상 브랜치 연결 — 진행 중 (2026-08-13 조사)

`GEND_CKPT`(1024→2 Linear)를 주면 **코드 수정 없이** `validated`가 됩니다.
헤드 구조가 다르면 `video_gend.py`의 `load()`만 수정하십시오.

**`GEND_CKPT` 아직 없음** (세빈 미전달). 현재는 `reference`(zero-shot) 상태로만 동작.

**프레임 샘플링 격차 — 예상보다 큽니다.** `GenD/detector.py`(학습·평가 기준)와 비교한 결과:

| 항목 | 현재 `video_gend.py` | `GenD/detector.py` |
|---|---|---|
| 얼굴 검출 | OpenCV Haar cascade | **RetinaFace** (`GenD/src/retinaface.py`, ONNX, 5점 랜드마크) |
| 정렬 | bbox 크롭 + 여백만 | **랜드마크 기반 affine 정렬** (`align_face()`) |
| 크롭 크기 | 미지정 (CLIPProcessor가 리사이즈) | 256×256, scale=1.3 |
| 프레임 수 | 16 | 32 |
| 프레임 선택 | 균등 간격 | CLI 기본값은 `at_least`(중앙에서 최대 분산 선택), 함수 기본값은 `fixed_num_frames`(균등) — **서로 다름, 실제 학습에 어느 쪽을 썼는지 확인 필요** |

단순히 프레임 수만 맞추는 문제가 아니라 얼굴 검출·정렬 알고리즘 자체가 다릅니다.
`RetinaFace`는 이식 가능(공개 ONNX 모델 자동 다운로드, `onnxruntime` 의존성 추가 필요)하지만
`GEND_CKPT`가 없는 지금은 `reference` 모드 결과에 영향이 없어 **보류**했습니다.

**재개 시 할 일:** `GEND_CKPT` 전달받으면 (1) 실제 학습에 쓴 프레임 선택 모드(`at_least` vs `fixed_num_frames`) 확인 후
(2) `video_gend.py`에 RetinaFace + `align_face()` 포팅 → (3) selftest로 재현성 확인.

### P3. 음성 브랜치 연결 — 보류 (2026-08-13, `AASIST_Robust.zip` 미전달)

디스크 전체 검색 결과 `AASIST_Robust` 코드·`AASIST_CKPT` 모두 어디에도 없음(진희 미전달).
`/home/scuty/project/bitamin/multimodal_new/`에 동일 스텁 파일 사본이 있었으나 확인 결과
이 저장소가 정리되기 전의 낡은 스캐폴드일 뿐 AASIST 관련 실제 코드가 아님 — 무관.

받으면: `audio_aasist.py`의 `load()` 안 주석 2줄을 실제 함수명으로 채우십시오.
출력 dict가 아래 키를 가지면 나머지는 그대로 동작합니다.

```
audio_embedding / audio_timeline / segment_fake_scores / audio_fake_score
```

**`audio_fake_score`를 그대로 `score`로 쓰지 마십시오.**
실측 사례: 조작 구간이 0.99인데 `audio_fake_score`는 0.3248 → 임계값 0.35 미만 → 조작을 놓칩니다.
현재 기본 집계는 `max`이며 `AUDIO_AGG` 환경변수로 `max`/`topk`/`mean` 전환됩니다.

### P4. 융합 연결

`fusion_gmu.py`의 주석 블록 해제. 4-class 확률 dict를 반환해야 합니다.

**GMU가 규칙 결합을 못 이기면 쓰지 않는 것이 맞습니다.** 비교 대상 4개를 모두 재십시오:
영상 단독 / **음성 단독** / 규칙(평균) 결합 / GMU.
음성 단독을 못 이기면 "그냥 음성만 쓰면 되지 않나"에 답할 수 없습니다.

### P5. 임계값 산출

검증셋에서 목표 FPR 기준으로 컷을 정하고 **`pipeline.CUTS`와 프론트 `CONFIG.cuts`를 함께** 교체.
집계 방식(max/topk)이 바뀌면 임계값도 다시 재야 합니다.

### P6. shortcut 점검 — 조사 완료, 판단 필요 (2026-08-13)

기존 `reports/eda/eda3_verdict.json`: `/data/scuty/bitamin/reencoded`(21,544건, GenD 실제 학습 프레임의 원본)
기준 metadata AUC = **0.7025 (위험)**. `eda3_shortcut.png`의 permutation importance를 다시 보면:

- **주범은 `duration`·`nb_frames`(영상 길이/프레임 수)입니다.** `bit_rate`/`bpp`의 기여도는 거의 0(음수 포함).
- 즉 **코덱/CRF 재인코딩으로는 해결되지 않는 종류의 shortcut**입니다. ffmpeg 재인코딩은 길이·프레임 수를 바꾸지 않습니다.
  `src/reencode.py`의 basic/equalize 모드 논의(인코딩 계보 맞추기)는 이 문제를 겨냥한 게 아닙니다.
- **완화 요인**: `GenD/detector.py`는 영상 길이와 무관하게 항상 고정 32프레임만 추출합니다(`-n 32`).
  즉 모델이 raw duration을 직접 입력받지는 않아, 이 컨테이너 레벨 shortcut을 GenD가 실제로
  악용 가능한지는 별개 문제입니다 — 안전하다고 단언할 수는 없습니다(예: 짧은 영상은 프레임 간격이
  촘촘해져 미세한 특징이 달라질 수 있음).

**참고**: `/data/scuty/bitamin/reencoded_av`(`src/reencode.py` 출력)는 **20개 파일 파일럿일 뿐**,
전체 21,544건 재실행은 아직 없었습니다. P0에서는 이 스크립트의 파라미터(preset fast, 오디오 보존
등)를 참고했을 뿐, "완료된 대체 데이터셋"이 있는 게 아닙니다.

**다음 확인이 필요하면:** real/fake 각 클래스별 duration 분포(중앙값·분산)를 비교해 어느 조작 기법
(wav2lip/faceswap/unknown)에서 특히 강한 신호인지 확인. 사람 판단 필요 — 재인코딩으로 못 고치는
문제라 데이터셋 구성(클립 길이 통일 여부) 자체를 다시 볼지 결정해야 합니다.

---

## 9. 함정 목록

| 함정 | 증상 | 대응 |
|---|---|---|
| CORS 제거 | 화면이 계속 "데모 모드". 콘솔에만 에러 | `app.py`의 미들웨어 유지 |
| 임계값 한쪽만 수정 | 화면 등급 ≠ 보고서 등급 | 두 파일 동시 수정 |
| 전체 평균 집계 | 국소 조작(0.65초)을 놓침 | max 또는 상위 k 평균 |
| `-an` 플래그 | 음성 트랙 소실 → 음성 브랜치 전멸 | ffmpeg 인자 확인 |
| worker 증설 | VRAM 충돌 | `max_workers=1` 유지 |
| 서버 PDF 생성 시도 | 한글 폰트 임베딩에서 시간 소모 | 브라우저 인쇄 유지 |
| 개별 파일 DVC 추적 | 원격 성능 저하 | 아카이브 단위로 추적 |
| 모델을 요청마다 로드 | 응답 수십 초 | `lifespan`에서 1회 로드 유지 |

---

## 10. 금지 사항

에이전트는 다음을 **하지 마십시오.**

1. `result.json` 스키마 변경 (사람 승인 없이)
2. 검증 배너 · `validity` 필드 · "참고 예시" 라벨 제거
3. 프론트에 판정 로직 추가
4. 전처리 우회 경로 추가
5. 설명 문단에 파이프라인이 산출하지 않은 근거 삽입
6. host/port 임의 변경 (0.0.0.0:8000 고정)
7. 임시 수치(임계값, PERF, ffmpeg 인자)를 "완료"로 표시
8. ⟨⟩ 가 남은 값 추측 입력
9. 브랜치 3개를 한 번에 교체 (하나씩, 각 단계 검증 후)
10. 브라우저 저장소(localStorage 등)에 분석 기록 저장 — 기록의 원본은 서버입니다
11. `/health` · `/dashboard` 라우트 제거 (이전 프로젝트 규약)
12. 경로·가중치를 코드에 하드코딩 (`.env`를 쓰십시오)

---

## 11. 작업 방식

- **한 번에 하나의 브랜치만** 교체하고 `/api/health`의 `validity.unvalidated`가 줄어드는지 확인
- 각 단계 후 커밋 + 태그 (`phase1-backend` 형식)
- 환경 오류는 원인 분석보다 **우회로를 먼저** 찾으십시오
- 설계 결정을 내렸다면 `docs/adr/`에 ADR로 남기십시오 (이전 프로젝트 관행)
- 수정 후 반드시 `python selftest.py <영상>`으로 계약 검증까지 통과하는지 확인
