"""
추론 서버.

이전 프로젝트(p3_dacon)의 서버 규약을 그대로 따릅니다.
    host 0.0.0.0 / port 8000
    GET /health     서버 상태
    GET /dashboard  대시보드 HTML
    루트는 JSON 안내

실행:
    python app.py                                   # 규약 방식
    uvicorn app:app --host 0.0.0.0 --port 8000      # 동일

외부 시연:
    cloudflared tunnel --url http://localhost:8000
"""
from __future__ import annotations

import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import jobs
import pipeline
from branches import audio_aasist, fusion_gmu, video_gend

# 이전 프로젝트와 동일한 host/port. .env 로 덮어쓸 수 있습니다.
SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("SERVER_PORT", "8000"))

DEVICE = os.getenv("DEVICE", "cuda:0")
PROJECT_ROOT = Path(__file__).resolve().parent
MEDIA_DIR = PROJECT_ROOT / "media"
STATIC_DIR = PROJECT_ROOT / "static"
DASHBOARD_PATH = PROJECT_ROOT / "dashboard.html"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "200"))

# GPU가 하나면 worker도 하나여야 합니다. 늘리면 VRAM에서 충돌합니다.
POOL = ThreadPoolExecutor(max_workers=1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 모델은 서버 시작 시 한 번만 올립니다.
    # 요청마다 로드하면 GenD 가중치 읽는 데만 수십 초가 걸립니다.
    MEDIA_DIR.mkdir(exist_ok=True)
    video_gend.load(DEVICE)
    audio_aasist.load(DEVICE)
    fusion_gmu.load(DEVICE)
    val = pipeline.validity()
    print(f"[ready] http://{SERVER_HOST}:{SERVER_PORT}/dashboard · device={DEVICE}")
    for k, v in val["branches"].items():
        print(f"        {k:7s} {v}")
    if val["unvalidated"]:
        print(f"        → {val['level']} · {', '.join(val['unvalidated'])} 미검증")
    yield
    POOL.shutdown(wait=False)


app = FastAPI(title="Multimodal Deepfake Analysis", lifespan=lifespan)

# 대시보드를 다른 출처에서 열 수 있으므로 필요합니다.
# 이걸 빠뜨리면 요청이 전부 막히는데, 화면에는 "데모 모드"로만 보여 원인 찾기가 어렵습니다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


@app.get("/")
def root():
    return {"message": "Multimodal Deepfake Analysis API",
            "dashboard": "/dashboard", "docs": "/docs"}


@app.get("/dashboard")
def serve_dashboard():
    """이전 프로젝트와 동일하게 /dashboard 로 대시보드를 서빙합니다."""
    for p in (DASHBOARD_PATH, STATIC_DIR / "index.html"):
        if p.is_file():
            return FileResponse(p)
    raise HTTPException(404, "dashboard.html을 프로젝트 루트에 놓아주세요")


# /health 가 이전 규약, /api/health 는 대시보드가 쓰는 경로. 둘 다 같은 응답입니다.
@app.get("/health")
@app.get("/api/health")
def health():
    val = pipeline.validity()
    return {
        "ok": True,
        # 검증 상태를 숨기지 않습니다. 화면 뱃지에 그대로 뜹니다.
        "device": f"{DEVICE} · {val['level']}",
        "models": [video_gend.name(), audio_aasist.name(), fusion_gmu.name()],
        "validity": val,
        "pipeline": pipeline.PIPELINE_VERSION,
        "cuts": pipeline.CUTS,
    }


@app.post("/api/analyze")
async def analyze(file: UploadFile):
    if not (file.content_type or "").startswith("video/"):
        raise HTTPException(400, "영상 파일만 업로드할 수 있습니다.")

    tmp = Path(tempfile.mkdtemp()) / (file.filename or "upload.mp4")
    size = 0
    with open(tmp, "wb") as f:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_MB * 1024 * 1024:
                shutil.rmtree(tmp.parent, ignore_errors=True)
                raise HTTPException(413, f"파일이 {MAX_UPLOAD_MB}MB를 넘습니다.")
            f.write(chunk)

    job_id = jobs.create(file.filename or "upload.mp4")
    POOL.submit(pipeline.run, job_id, tmp, file.filename or "upload.mp4", True)
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404, "없는 job입니다.")
    return j


@app.get("/api/jobs")
def list_jobs():
    """사이드바 분석 기록. 서버가 기록의 원본입니다."""
    return {"jobs": jobs.recent()}


@app.get("/media/{job_id}/{name}")
def media(job_id: str, name: str):
    p = MEDIA_DIR / job_id / name
    if ".." in job_id or ".." in name or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


# 정적 자산. 대시보드 본체는 /dashboard 가 담당합니다.
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    uvicorn.run("app:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
