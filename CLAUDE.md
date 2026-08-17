# CLAUDE.md — 멀티모달 딥페이크 탐지

## 프로젝트

BITAmin 4인 팀. 영상의 **어느 쪽(영상/음성)이 조작됐는지** 판정하는 멀티모달 탐지 + 대시보드.
이 저장소는 **전처리 + 서비스 레이어** 담당(현지훈). 발표 2026-08-28, 기능 동결 8/26.

4-class: `real` / `audio_fake` / `video_fake` / `both_fake`

| 담당 | 브랜치 |
|---|---|
| 지훈 | 전처리 · 대시보드 · 추론 서버 |
| 세빈 | 영상 (GenD · CLIP ViT-L) |
| 진희 | 음성 (AASIST-Robust) |
| 은희 | 융합 (GMU) |

## 절대 건드리지 말 것

1. **`data/` 이동·이름 변경 금지.** `data.dvc`가 추적 중이라 경로가 바뀌면 DVC가 깨집니다.
2. **`notebooks/` · `src/` 재구성 금지.** 상대 경로가 전부 깨집니다.
3. **가중치(`.pt`, `.pth`)를 git에 커밋하지 말 것.** `/data/scuty/bitamin/weights/`에 두고 심볼릭 링크.
4. **폴더 대량 rename 금지.** 스크립트가 옛 경로를 참조합니다.

변경이 필요하면 먼저 사람에게 확인하십시오.

## 저장소 정리 작업 (진행 중)

지금 루트가 지저분합니다. 정리하되 **확실한 것만** 하십시오.

| 대상 | 판단 |
|---|---|
| `config/` vs `configs/` | 내용 확인 후 `configs/`로 병합 |
| `report/` vs `reports/` | 내용 확인 후 `reports/`로 병합 |
| `dist/`, `log/` | 재생성 가능하면 `.gitignore` + `git rm -r --cached` |
| `weights/` | `/data/scuty/bitamin/weights/`로 이동 후 심볼릭 링크 |
| `deepfake-dashboard-v7.html` (루트) | `service/dashboard.html`과 중복 → 삭제 |
| `data/`, `data.dvc` | **그대로 둘 것** |
| `GenD/`, `lists/` | 내용 확인 후 사람에게 물어볼 것 |

정리는 반드시 별도 브랜치에서 하고, `git status`로 추적 상태를 먼저 확인하십시오.

## 환경

- Python 3.12 · lab 서버 (`/home/scuty/project/bitamin/multimodal`)
- 데이터 루트 `/data/scuty/bitamin`, DVC 캐시 `/data/scuty/bitamin/dvc-cache`
- DVC 원격은 Google Drive. **압축 아카이브 단위로 추적**할 것 — 개별 파일 수천 개를 추적하면 원격 성능이 심하게 저하됩니다.
- **sudo 없음.** 시스템 패키지 설치가 필요하면 pip/conda 우회로를 먼저 찾으십시오.
- 서버 규약은 이전 프로젝트와 동일: `0.0.0.0:8000`, `/dashboard`, `/health`

## 이 프로젝트의 핵심 교훈

새로 합류한 사람이 모르면 같은 실수를 반복하는 것들입니다.

1. **shortcut을 항상 의심할 것.** FakeAVCeleb에서 코덱만으로 metadata AUC 0.974가 나온 적이 있습니다. 재인코딩만으로는 부족하고, meta-feature(길이·해상도·비트레이트·코덱) 단독 로지스틱 회귀로 AUC 0.6 미만인지 확인해야 합니다.
2. **identity 기준 `GroupKFold` 필수.** 같은 인물이 train/test에 겹치면 안 됩니다.
3. **전체 평균 집계는 국소 조작을 놓칩니다.** LAV-DF 조작 구간은 평균 0.65초 / 영상 8.58초입니다. 실측 사례: 조작 구간 점수가 0.99인데 전체 평균은 0.32였습니다. 상위 k 평균 또는 max를 쓰십시오.
4. **calibration이 필요합니다.** 클래스 불균형(약 1:20) 때문에 raw 확률을 UI에 그대로 노출하면 오해를 부릅니다. 화면에는 등급(높음/보통/낮음)만 씁니다.
5. **없는 것을 있는 척하지 말 것.** 미검증 모델, 임시 수치, 예시 결과는 화면과 보고서에 표시됩니다. 이 표시를 제거하지 마십시오.

## 작업 방식

- 환경 오류는 원인 분석보다 **우회로를 먼저** 찾으십시오.
- 설계 결정은 `docs/adr/`에 ADR로 남기십시오.
- 커밋 메시지는 한국어. 각 단계 후 태그.
- 서비스 레이어(대시보드·추론 서버) 작업은 `service/CLAUDE.md`를 따르십시오.
