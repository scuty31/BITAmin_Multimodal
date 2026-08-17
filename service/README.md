# 추론 서버

## 1. 설치

```bash
pip install -r requirements.txt      # 또는 uv sync
cp .env.example .env
```

ffmpeg가 없고 sudo도 없다면:
```bash
pip install static-ffmpeg
```

CLIP ViT-L 가중치(약 1.7GB)는 첫 실행 시 자동으로 받습니다.

## 2. 먼저 파이프라인만 확인

서버를 띄우기 전에 이걸 먼저 돌리십시오. 안 되면 원인이 모델이고, 되는데 서버가
안 되면 원인이 웹입니다. 이 구분이 디버깅 시간을 크게 줄입니다.

```bash
python selftest.py /path/to/sample.mp4
```

출력에서 확인할 것: 검증 상태 · 브랜치별 score · timeline 구간 수 ·
embedding 차원(영상 1024 / 음성 160) · 의심 구간 · 계약 검증 통과

## 3. 서버 실행

이전 프로젝트(p3_dacon)와 동일한 규약입니다 — `0.0.0.0:8000`, `/dashboard`, `/health`.

```bash
python app.py
# 또는
uvicorn app:app --host 0.0.0.0 --port 8000
```

접속: `http://<서버IP>:8000/dashboard`

## 4. 외부 시연 (하루짜리)

```bash
cloudflared tunnel --url http://localhost:8000
```

계정이 필요 없고, 서버에서 열어야 할 포트도 없습니다(바깥으로 나가는 연결만 씁니다).
프로세스를 종료하면 주소도 사라집니다.

대시보드를 노트북에서 따로 열 경우:
`dashboard.html?api=https://xxxx.trycloudflare.com`

---

## 브랜치 상태 — 지금 어디까지 진짜인가

| 상태 | 의미 |
|---|---|
| `validated` | 팀 체크포인트 연결. 판정에 의미 있음 |
| `reference` | 실제 신경망은 돌지만 **검증되지 않은 대체 모델** |
| `stub` | 형식만. 추론 없음 |

하나라도 `validated`가 아니면 결과 전체가 `operational_test`로 표시되고,
화면 배너·보고서 도장·유의사항에 그대로 노출됩니다. **이 표시를 지우지 마십시오.**

### 지금 상태

| 브랜치 | 현재 | 무엇이 도는가 |
|---|---|---|
| 영상 | `reference` | CLIP ViT-L 인코더 실추론 + zero-shot 프롬프트 판정. 얼굴 crop도 실제 수행 |
| 음성 | `reference` | 실제 파형을 읽어 구간별 스펙트럼 평탄도 계산. **탐지가 아닙니다** |
| 융합 | `reference` | 규칙 결합. 이것이 곧 평가 규칙의 baseline입니다 |

영상 브랜치의 embedding(1024-D)은 **지금도 진짜입니다.** GenD가 쓰는 것과 같은
CLIP 분류 직전 특징이라, 은희 님 GMU 입력 실험에 그대로 쓸 수 있습니다.

## 체크포인트 연결 — 코드 수정 없이

환경변수만 주면 `validated`로 올라갑니다.

```bash
export GEND_CKPT=/path/to/gend_linear_probe.pt    # 1024 → 2 Linear
export AASIST_CKPT=/path/to/aasist_robust.pt
export GMU_CKPT=/path/to/gmu_4class.pt
uvicorn app:app --host 0.0.0.0 --port 8000
```

`GEND_CKPT`는 바로 동작합니다. `AASIST_CKPT` / `GMU_CKPT`는 각 파일의
주석 처리된 로딩·추론 블록을 푸십시오(모델 클래스를 알아야 하므로 비워뒀습니다).

**한 번에 하나씩만** 붙이십시오. `/api/health`의 `validity.unvalidated` 배열이
줄어드는지 확인하면 됩니다.

---

## 반드시 교체할 것

| 위치 | 내용 |
|---|---|
| `preprocess.reencode()` | ffmpeg 파라미터를 **기존 전처리 스크립트 값**으로. 학습과 다르면 모든 점수가 어긋납니다 |
| `pipeline.CUTS` | LAV-DF 산출 임계값. 프론트 `CONFIG.cuts`와 **반드시 동일**하게 |

두 번째가 어긋나면 화면 등급과 보고서 등급이 갈립니다. 값이 확정되면 두 파일을 같이 여십시오.

## 점검

```bash
curl localhost:8000/health | python -m json.tool
curl -F "file=@sample.mp4" localhost:8000/api/analyze
curl localhost:8000/api/jobs/J-XXXXXX | python -m json.tool
```

계약 위반은 `contracts.py`가 잡습니다. 브랜치 출력에서 필드를 하나 빼보고
job이 `failed`로 떨어지는지 한 번 확인해두십시오.

## 성능 참고

CLIP ViT-L 16프레임 기준 GPU에서 영상당 0.2~0.5초, CPU에서 5~15초입니다.
CPU만 있으면 `CLIP_MODEL=openai/clip-vit-base-patch32`로 낮춰 동작만 확인하십시오
(embedding 차원이 768로 바뀌므로 GMU 실험에는 쓸 수 없습니다).
