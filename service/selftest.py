"""
서버 없이 파이프라인만 돌려봅니다.

    python selftest.py sample.mp4

브랜치 로딩 → 실제 추론 → 계약 검증까지 확인합니다.
서버가 안 뜰 때 원인이 모델인지 웹인지 가르는 데 씁니다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import jobs
import pipeline
from branches import audio_aasist, fusion_gmu, video_gend


def main() -> int:
    if len(sys.argv) < 2:
        print("사용법: python selftest.py <영상파일>")
        return 1
    src = Path(sys.argv[1])
    if not src.is_file():
        print(f"파일이 없습니다: {src}")
        return 1

    print("── 모델 로딩 ──")
    video_gend.load()
    audio_aasist.load()
    fusion_gmu.load()

    val = pipeline.validity()
    print(f"\n검증 상태: {val['level']}")
    for k, v in val["branches"].items():
        mark = "OK  " if v == "validated" else "미검증"
        print(f"  {mark} {k:6s} {v}")

    print("\n── 파이프라인 실행 ──")
    job_id = jobs.create(src.name)
    pipeline.run(job_id, src, src.name, is_upload=True)

    j = jobs.get(job_id)
    if j["status"] != "done":
        print(f"\n실패: {j['error']}")
        return 1

    r = j["result"]
    print(f"\n판정      {r['verdict']['class']} · {r['verdict']['level']}")
    print(f"융합      {r['verdict']['fusion']}")
    print(f"길이      {r['duration_sec']}s")
    print(f"SHA-256   {r['meta']['sha256'][:16]}…")
    for b in r["branches"]:
        print(f"  {b['label']}  score={b['score']:.4f}  "
              f"level={b['level']:6s}  구간 {len(b['timeline'])}개  [{b['model']}]")
    print(f"의심 구간  {len(r['suspicious_segments'])}개")
    for s in r["suspicious_segments"]:
        print(f"  {s['start_sec']:.2f}s – {s['end_sec']:.2f}s  "
              f"{','.join(s['branches'])}  peak={s['peak']}")

    out = Path(f"result_{job_id}.json")
    out.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n계약 검증 통과. 결과 저장 → {out}")
    if val["level"] != "validated":
        print(f"\n주의: {val['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
