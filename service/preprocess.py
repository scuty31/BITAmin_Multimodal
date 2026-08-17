"""
전처리.

핵심: 업로드 영상도 학습 때와 동일한 재인코딩을 반드시 통과해야 합니다.
건너뛰는 경로를 만들지 마십시오. 코덱 분포가 달라지면 점수가 무의미해집니다.
(FakeAVCeleb에서 metadata 단독 AUC 0.974를 만든 것과 같은 문제)

ffmpeg는 아래 순서로 찾습니다. sudo 없이도 동작하도록 되어 있습니다.
    1. FFMPEG_BIN 환경변수
    2. PATH
    3. imageio-ffmpeg 패키지에 들어 있는 정적 바이너리
    4. static-ffmpeg 패키지
ffprobe는 쓰지 않습니다. 길이는 cv2 / soundfile로 읽습니다.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

MIN_DURATION_SEC = 4.0  # 분석 창을 채우지 못하는 영상은 받지 않습니다


class PreprocessError(Exception):
    pass


@lru_cache(maxsize=1)
def ffmpeg_bin() -> str:
    """sudo 없이 쓸 수 있는 ffmpeg를 찾습니다."""
    env = os.environ.get("FFMPEG_BIN")
    if env and Path(env).is_file():
        return env

    found = shutil.which("ffmpeg")
    if found:
        return found

    try:  # pip install imageio-ffmpeg
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        pass

    try:  # pip install static-ffmpeg
        import static_ffmpeg
        static_ffmpeg.add_paths()
        found = shutil.which("ffmpeg")
        if found:
            return found
    except Exception:  # noqa: BLE001
        pass

    raise PreprocessError(
        "ffmpeg를 찾을 수 없습니다. sudo 없이 설치하려면:\n"
        "    pip install static-ffmpeg && "
        "python -c \"import static_ffmpeg; static_ffmpeg.add_paths()\"\n"
        "  또는  conda install -c conda-forge ffmpeg\n"
        "  또는  FFMPEG_BIN=/경로/ffmpeg 로 직접 지정"
    )


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def video_duration(path: Path) -> float:
    """cv2로 길이를 읽습니다. ffprobe가 없어도 동작합니다."""
    try:
        import cv2
    except ImportError as e:
        raise PreprocessError("opencv-python-headless가 필요합니다.") from e

    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    if fps <= 0 or n <= 0:
        raise PreprocessError("영상 길이를 읽을 수 없습니다. 손상된 파일일 수 있습니다.")
    return float(n) / float(fps)


def _run(cmd: list[str], what: str) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise PreprocessError(f"{what} 실패:\n{r.stderr[-800:]}")


def reencode(src: Path, dst: Path) -> None:
    """
    학습 데이터와 동일한 조건으로 정규화합니다.

    파라미터는 src/reencode.py(학습 데이터 재인코딩 스크립트)와 동일합니다.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run([
        ffmpeg_bin(), "-y", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a?",
        # ── 영상 ──
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        # ── 음성 ──
        "-c:a", "aac", "-b:a", "128k", "-ar", "16000", "-ac", "1",
        "-movflags", "+faststart",
        str(dst),
    ], "재인코딩")
    if not dst.exists():
        raise PreprocessError("재인코딩 결과 파일이 생성되지 않았습니다.")


def extract_audio(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run([
        ffmpeg_bin(), "-y", "-i", str(src), "-vn",
        "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(dst),
    ], "음성 추출")
    if not dst.exists():
        raise PreprocessError("음성 트랙이 없는 영상일 수 있습니다.")


def prepare(src: Path, work: Path) -> dict:
    """업로드 원본 → 정규화 영상 + 음성 wav."""
    dur = video_duration(src)
    if dur < MIN_DURATION_SEC:
        raise PreprocessError(
            f"영상이 너무 짧습니다 ({dur:.1f}초). "
            f"{MIN_DURATION_SEC:.0f}초 이상이어야 분석할 수 있습니다."
        )

    video = work / "normalized.mp4"
    audio = work / "audio.wav"
    reencode(src, video)
    extract_audio(video, audio)

    return {
        "video": video,
        "audio": audio,
        "duration_sec": round(video_duration(video), 2),
        "sha256": sha256(src),
    }
