"""
job 상태 저장소.

동시 사용자 1명 전제라 메모리 딕셔너리로 충분합니다.
서버를 재시작하면 기록이 사라집니다. 발표 범위에서는 문제없고,
남겨야 한다면 done() 안에서 JSON 파일로 떨어뜨리면 됩니다.
"""
from __future__ import annotations

import secrets
import threading
from datetime import datetime, timezone

STAGES = [
    "재인코딩 정규화",
    "얼굴 검출 · crop",
    "영상 브랜치 (GenD)",
    "음성 브랜치 (AASIST)",
    "융합 판정 (GMU)",
    "설명 생성",
]

_LOCK = threading.Lock()
_JOBS: dict[str, dict] = {}


def new_id() -> str:
    return "J-" + secrets.token_hex(3).upper()


def create(display_name: str) -> str:
    job_id = new_id()
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "display_name": display_name,
            "status": "queued",
            "stage": 0,
            "stage_names": STAGES,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "result": None,
            "error": None,
        }
    return job_id


def set_stage(job_id: str, i: int) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if j:
            j["status"] = "running"
            j["stage"] = i


def done(job_id: str, result: dict) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if j:
            j.update(status="done", stage=len(STAGES), result=result)


def fail(job_id: str, message: str) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if j:
            j.update(status="failed", error=message)


def get(job_id: str) -> dict | None:
    with _LOCK:
        return _JOBS.get(job_id)


def recent(n: int = 50) -> list[dict]:
    """사이드바 분석 기록용. 완료된 것만, 최신순."""
    with _LOCK:
        items = [j for j in _JOBS.values() if j["status"] == "done"]
    items.sort(key=lambda j: j["created_at"], reverse=True)
    return [
        {
            "job_id": j["job_id"],
            "display_name": j["display_name"],
            "analyzed_at": j["result"]["analyzed_at"],
            "verdict": j["result"]["verdict"],
        }
        for j in items[:n]
    ]
