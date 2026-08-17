"""
파이프라인.

여기가 '주장'을 만드는 유일한 곳입니다.
판정, 등급, 의심 구간, 신뢰도 문구가 전부 여기서 결정됩니다.
LLM은 나중에 붙더라도 이 결과를 다시 쓰기만 할 뿐,
새 근거를 만들지 않습니다.
"""
from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

import contracts
import jobs
import preprocess
from branches import audio_aasist, fusion_gmu, video_gend

# ── 설정 ─────────────────────────────────────────────
# ★ 임계값은 LAV-DF 검증셋에서 목표 FPR 기준으로 산출한 값으로 교체하십시오.
#   현재 값은 화면 확인용입니다. 프론트 CONFIG.cuts와 반드시 같아야 합니다.
CUTS = {"high": 0.70, "medium": 0.35}
SEG_CUT = 0.60
SEG_MIN_DUR = 0.4
DATASET = "LAV-DF (검증셋)"

PIPELINE_VERSION = "v0.4"
MEDIA_DIR = Path("media")

CLASS_NOTE = {
    "video_fake": "영상 조작 유형은 입 주변만 바뀌는 방식이라 다른 유형보다 탐지 성능이 낮습니다.",
    "both_fake": "영상 조작 유형은 입 주변만 바뀌는 방식이라 다른 유형보다 탐지 성능이 낮습니다.",
    "audio_fake": "이 유형은 검증셋에서 안정적으로 탐지됐습니다.",
    "real": "이 유형은 검증셋에서 안정적으로 탐지됐습니다.",
}


def branch_status() -> dict:
    return {
        "video": video_gend.status(),
        "audio": audio_aasist.status(),
        "fusion": fusion_gmu.status(),
    }


def validity() -> dict:
    """
    판정을 믿어도 되는 상태인지 알려줍니다.

    브랜치 하나라도 validated가 아니면 판정에 의미가 없습니다.
    이 값은 화면과 보고서에 그대로 표시됩니다. 숨기지 마십시오.
    """
    st = branch_status()
    unvalidated = [k for k, v in st.items() if v != "validated"]
    return {
        "level": "validated" if not unvalidated else "operational_test",
        "branches": st,
        "unvalidated": unvalidated,
        "note": (
            "모든 브랜치가 검증된 가중치로 동작합니다."
            if not unvalidated else
            "일부 브랜치가 검증되지 않은 대체 모델로 동작 중입니다. "
            "파이프라인 동작 확인용이며 판정 결과에 의미를 두면 안 됩니다: "
            + ", ".join(f"{k}={st[k]}" for k in unvalidated)
        ),
    }


def level_of(score: float) -> str:
    if score >= CUTS["high"]:
        return "high"
    if score >= CUTS["medium"]:
        return "medium"
    return "low"


def extract_segments(branches: list[dict]) -> list[dict]:
    """timeline에서 임계값을 넘는 구간을 병합합니다. 프론트가 아니라 여기서 합니다."""
    marks = []
    for b in branches:
        if not b["available"]:
            continue
        for s in b["timeline"]:
            if s["fake_score"] >= SEG_CUT:
                marks.append({**s, "branch": b["id"]})
    if not marks:
        return []

    marks.sort(key=lambda m: m["start_sec"])
    out, cur = [], {
        "start_sec": marks[0]["start_sec"], "end_sec": marks[0]["end_sec"],
        "branches": {marks[0]["branch"]}, "peak": marks[0]["fake_score"],
    }
    for m in marks[1:]:
        if m["start_sec"] <= cur["end_sec"] + 0.15:
            cur["end_sec"] = max(cur["end_sec"], m["end_sec"])
            cur["branches"].add(m["branch"])
            cur["peak"] = max(cur["peak"], m["fake_score"])
        else:
            out.append(cur)
            cur = {"start_sec": m["start_sec"], "end_sec": m["end_sec"],
                   "branches": {m["branch"]}, "peak": m["fake_score"]}
    out.append(cur)

    return [
        {"start_sec": round(s["start_sec"], 2), "end_sec": round(s["end_sec"], 2),
         "branches": sorted(s["branches"]), "peak": round(s["peak"], 3)}
        for s in out
        if s["end_sec"] - s["start_sec"] >= SEG_MIN_DUR
    ]


def explain(cls: str, branches: list[dict], suspicious_segments: list[dict],
            reliability_note: str) -> list[str]:
    """설명 문단. verdict/suspicious_segments/reliability 세 필드만 입력으로 씁니다 (AGENTS.md 3-4)."""
    on = [b for b in branches if b["available"] and b["level"] in ("high", "medium")]
    if cls == "real":
        p1 = "분석한 브랜치 모두에서 조작 신호가 임계값을 넘지 않았습니다."
    else:
        p1 = f"{'과 '.join(b['label'] for b in on)} 분석에서 조작 신호가 나타났습니다."
        if suspicious_segments:
            s = suspicious_segments[0]
            p1 += f" 특히 {s['start_sec']:.1f}~{s['end_sec']:.1f}초 구간에서 신호가 가장 강했습니다."
    return [p1, reliability_note]


def run(job_id: str, src: Path, display_name: str, is_upload: bool = True) -> None:
    """백그라운드 스레드에서 실행됩니다. 예외는 job에 기록합니다."""
    work = MEDIA_DIR / job_id
    try:
        work.mkdir(parents=True, exist_ok=True)

        jobs.set_stage(job_id, 0)
        prep = preprocess.prepare(src, work)
        dur = prep["duration_sec"]

        jobs.set_stage(job_id, 1)  # 얼굴 crop은 브랜치 내부에서 수행

        jobs.set_stage(job_id, 2)
        v = video_gend.run(prep["video"], dur)

        jobs.set_stage(job_id, 3)
        a = audio_aasist.run(prep["audio"], dur)

        jobs.set_stage(job_id, 4)
        fused = fusion_gmu.run(v["embedding"], a["embedding"],
                               v["score"], a["score"], CUTS)
        probs = fused["probs"]
        cls = max(probs, key=probs.get)

        jobs.set_stage(job_id, 5)

        branches = [
            {"id": "video", "label": "영상", "model": video_gend.name(),
             "agg": video_gend.AGG, "available": True,
             "score": v["score"], "level": level_of(v["score"]),
             "timeline": v["timeline"]},
            {"id": "audio", "label": "음성", "model": audio_aasist.name(),
             "agg": audio_aasist.AGG, "available": True,
             "score": a["score"], "level": level_of(a["score"]),
             "timeline": a["timeline"]},
            # 싱크 브랜치 연동 시 여기에 추가하면 프론트가 자동으로 표시합니다.
        ]
        segs = extract_segments(branches)

        result = contracts.validate({
            "job_id": job_id,
            "display_name": display_name,
            "source": "upload" if is_upload else "sample",
            "video_url": f"/media/{job_id}/normalized.mp4",
            "duration_sec": dur,
            "analyzed_window": {"start_sec": 0.0, "end_sec": dur},
            "verdict": {
                "class": cls,
                "level": "low" if cls == "real" else level_of(max(v["score"], a["score"])),
                "fusion": fusion_gmu.name(),
            },
            "branches": branches,
            "suspicious_segments": segs,
            "reliability": {"dataset": DATASET, "note": CLASS_NOTE[cls]},
            "explanation": explain(cls, branches, segs, CLASS_NOTE[cls]),
            "validity": validity(),
            "meta": {
                "preprocessed": True,
                # 업로드 영상은 학습 분포 밖일 가능성이 높습니다.
                "ood_warning": is_upload,
                "sha256": prep["sha256"],
            },
            "versions": {
                "pipeline": PIPELINE_VERSION,
                "video": video_gend.name(),
                "audio": audio_aasist.name(),
                "fusion": fusion_gmu.name(),
            },
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        })
        jobs.done(job_id, result)

    except Exception as e:  # noqa: BLE001
        jobs.fail(job_id, str(e))
        shutil.rmtree(work, ignore_errors=True)
