"""
음성 브랜치 — AASIST-Robust 어댑터.

진희 님 출력 형식(4주차 문서 기준)을 그대로 받습니다.
    result["audio_embedding"]      160-D  → GMU 입력
    result["audio_timeline"]       [{start_sec, end_sec, fake_score}]  → 그대로 계약 형식
    result["segment_fake_scores"]  구간별 점수
    result["audio_fake_score"]     전체 score (평균 성격)
    result["audio_fake_logit_margin"]

★ score 집계 주의 ★
진희 님 fake 예시에서 조작 구간은 0.99인데 audio_fake_score는 0.3248입니다.
현재 임계값(보통 0.35)이면 이 fake가 '낮음'으로 판정됩니다.
LAV-DF는 조작 구간이 평균 0.65초라 희석이 더 심합니다.
→ 기본값을 max로 둡니다. 오탐이 늘어나므로 임계값을 이 집계 기준으로
   다시 산출해야 합니다. AUDIO_AGG 환경변수로 바꿀 수 있습니다.

상태
  validated  AASIST_CKPT + 로딩 코드 연결
  reference  실제 파형을 읽어 스펙트럼 평탄도 계산 (탐지 아님)
  stub       의존성 없음
"""
from __future__ import annotations

import os
import random
from pathlib import Path

WINDOW = 4.04          # 진희 님 현재 설정
HOP = WINDOW / 2
EMB_DIM = 160

# max | topk | mean
AGG_MODE = os.environ.get("AUDIO_AGG", "max")
TOPK = 2

MODE = "stub"
_infer = None


def status() -> str:
    return MODE


def name() -> str:
    return {
        "validated": f"AASIST-Robust ({WINDOW}s / 50% overlap)",
        "reference": "스펙트럼 평탄도 (미검증 대체)",
        "stub": "스텁 (추론 없음)",
    }[MODE]


def agg_label() -> str:
    return {
        "max": f"{WINDOW}s 창 / 50% overlap · 구간 최대값",
        "topk": f"{WINDOW}s 창 / 50% overlap · 상위 {TOPK}구간 평균",
        "mean": f"{WINDOW}s 창 / 50% overlap · 전체 평균",
    }[AGG_MODE]


AGG = agg_label()


def aggregate(segment_scores: list[float]) -> float:
    """구간 점수를 영상 전체 score 하나로 줄입니다."""
    if not segment_scores:
        return 0.0
    if AGG_MODE == "mean":
        return sum(segment_scores) / len(segment_scores)
    if AGG_MODE == "topk":
        top = sorted(segment_scores, reverse=True)[:TOPK]
        return sum(top) / len(top)
    return max(segment_scores)


def load(device: str = "cuda:0") -> None:
    global MODE, _infer, AGG
    AGG = agg_label()

    ckpt = os.environ.get("AASIST_CKPT")
    if ckpt and Path(ckpt).is_file():
        try:
            # ── 진희 님 코드 연결 지점 (AASIST_Robust.zip) ──────────────
            # 실제 함수명에 맞춰 두 줄만 고치면 됩니다.
            #
            #   from aasist_robust import analyze_audio
            #   _infer = lambda p: analyze_audio(p, ckpt_path=ckpt, device=device)
            #
            # 출력 dict가 위 docstring의 키를 가지면 나머지는 그대로 돕니다.
            raise ImportError("AASIST 로딩 코드가 아직 비어 있습니다")
        except Exception as e:  # noqa: BLE001
            print(f"[audio] AASIST 연결 실패 ({e}) → reference")
        else:
            MODE = "validated"
            print(f"[audio] AASIST 연결 → validated · 집계={AGG_MODE}")
            return

    try:
        import numpy  # noqa: F401
        import soundfile  # noqa: F401
    except ImportError as e:
        print(f"[audio] 의존성 없음 ({e}) → stub")
        MODE = "stub"
        return

    MODE = "reference"
    print("[audio] AASIST_CKPT 없음 → reference (스펙트럼 평탄도 · 탐지 아님)")


def run(audio_path: Path, duration_sec: float) -> dict:
    if MODE == "stub":
        return _stub(duration_sec)

    if MODE == "validated":
        r = _infer(str(audio_path))

        timeline = r["audio_timeline"]          # 이미 계약 형식입니다
        seg = r.get("segment_fake_scores") or [s["fake_score"] for s in timeline]

        # 마지막 창은 영상 끝에 맞춰 붙어 앞 창과 크게 겹칩니다.
        # 프론트는 각 시점의 최대값으로 그리므로 그대로 넘겨도 됩니다.
        return {
            "score": round(float(aggregate(seg)), 4),
            "timeline": timeline,
            "embedding": r["audio_embedding"],
            # 참고용. 계약에는 안 들어가지만 로그에 남겨두면 비교할 때 편합니다.
            "_reported_score": r.get("audio_fake_score"),
            "_logit_margin": r.get("audio_fake_logit_margin"),
        }

    # ── reference: 실제 파형을 읽지만 탐지가 아닙니다 ──
    import numpy as np
    import soundfile as sf

    wav, sr = sf.read(str(audio_path), dtype="float32", always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(1)
    if wav.size == 0:
        raise RuntimeError("음성을 읽지 못했습니다.")

    timeline, feats = [], []
    start = 0.0
    while True:
        a = min(start, max(duration_sec - WINDOW, 0.0))
        b = min(a + WINDOW, duration_sec)
        seg = wav[int(a * sr):max(int(b * sr), int(a * sr) + 1)]
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) + 1e-10
        flat = float(np.exp(np.log(spec).mean()) / spec.mean())
        feats.append(flat)
        timeline.append({"start_sec": round(a, 4), "end_sec": round(b, 4),
                         "fake_score": round(min(max(flat * 3.0, 0.0), 1.0), 6)})
        if b >= duration_sec:
            break
        start += HOP

    emb = np.resize(np.array(feats, dtype="float32"), EMB_DIM).tolist()
    return {"score": round(aggregate([s["fake_score"] for s in timeline]), 4),
            "timeline": timeline, "embedding": emb}


def _stub(duration_sec: float) -> dict:
    rng = random.Random(5678)
    tl, start = [], 0.0
    while True:
        a = min(start, max(duration_sec - WINDOW, 0.0))
        b = min(a + WINDOW, duration_sec)
        tl.append({"start_sec": round(a, 4), "end_sec": round(b, 4),
                   "fake_score": round(0.004 + rng.random() * 0.03, 6)})
        if b >= duration_sec:
            break
        start += HOP
    return {"score": round(aggregate([s["fake_score"] for s in tl]), 4),
            "timeline": tl, "embedding": [0.0] * EMB_DIM}
