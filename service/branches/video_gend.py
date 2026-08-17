"""
영상 브랜치.

세 가지 상태로 동작합니다.

  validated  GEND_CKPT 환경변수로 GenD LinearProbe 헤드를 주면 이 상태.
             CLIP 인코더 + GenD 헤드 = 논문 구성 그대로.
  reference  헤드가 없을 때. CLIP ViT-L 인코더는 실제로 돌지만 판정은
             zero-shot 텍스트 프롬프트로 냅니다. 딥페이크 탐지기로
             검증된 방식이 아니므로 점수에 의미를 두면 안 됩니다.
  stub       torch/transformers가 없을 때. 형식만 맞춰 돌려줍니다.

어느 상태든 밖으로 내보내는 것은 같습니다: score / timeline / embedding(1024-D)
"""
from __future__ import annotations

import os
import random
from pathlib import Path

NAME_BASE = "CLIP ViT-L/14"
AGG = "상위 4프레임 평균"
N_FRAMES = 16
TOPK = 4          # 전체 평균은 국소 조작(~0.65s)을 희석시킵니다
EMB_DIM = 1024    # ViT-L/14 vision pooler. GenD가 쓰는 차원과 같습니다

MODE = "stub"
_model = _proc = _head = _face = _text_feat = None
_device = "cpu"

# zero-shot 판정 프롬프트. 검증된 탐지 방식이 아닙니다.
PROMPTS_REAL = ["a photo of a real human face",
                "an authentic photograph of a person"]
PROMPTS_FAKE = ["a computer-generated synthetic face",
                "an AI-manipulated deepfake face"]


def status() -> str:
    return MODE


def name() -> str:
    return {
        "validated": f"GenD · {NAME_BASE} (fp16, {N_FRAMES}f)",
        "reference": f"{NAME_BASE} zero-shot (미검증 대체)",
        "stub": "스텁 (추론 없음)",
    }[MODE]


def load(device: str = "cuda:0") -> None:
    global MODE, _model, _proc, _head, _face, _device, _text_feat
    try:
        import cv2
        import torch
        from transformers import CLIPModel, CLIPProcessor
    except ImportError as e:
        print(f"[video] 의존성 없음 ({e}) → stub")
        MODE = "stub"
        return

    _device = device if torch.cuda.is_available() else "cpu"
    model_id = os.environ.get("CLIP_MODEL", "openai/clip-vit-large-patch14")
    print(f"[video] {model_id} 로딩 · device={_device}")

    _model = CLIPModel.from_pretrained(model_id).to(_device).eval()
    _proc = CLIPProcessor.from_pretrained(model_id)
    if _device.startswith("cuda"):
        _model = _model.half()

    # 얼굴 검출 — opencv에 포함돼 있어 별도 다운로드가 없습니다
    _face = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    ckpt = os.environ.get("GEND_CKPT")
    if ckpt and Path(ckpt).is_file():
        sd = torch.load(ckpt, map_location=_device)
        head = torch.nn.Linear(EMB_DIM, 2)
        head.load_state_dict(sd if "weight" in sd else sd["head"])
        _head = head.to(_device).eval()
        if _device.startswith("cuda"):
            _head = _head.half()
        MODE = "validated"
        print("[video] GenD 헤드 연결 → validated")
    else:
        with torch.no_grad():
            t = _proc(text=PROMPTS_REAL + PROMPTS_FAKE,
                      return_tensors="pt", padding=True).to(_device)
            f = _model.get_text_features(**t)
            _text_feat = (f / f.norm(dim=-1, keepdim=True)).float()
        MODE = "reference"
        print("[video] GEND_CKPT 없음 → reference (zero-shot · 미검증)")


def _sample_frames(video_path: Path, n: int):
    """균등 간격으로 n장을 뽑고 얼굴을 crop합니다."""
    import cv2
    cap = cv2.VideoCapture(str(video_path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0

    frames, times = [], []
    for k in range(n):
        i = int(k * total / n)
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, img = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        boxes = _face.detectMultiScale(gray, 1.15, 5, minSize=(60, 60))
        if len(boxes):
            x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])
            m = int(0.25 * w)                    # 턱·이마가 잘리지 않도록 여유
            img = img[max(y - m, 0):min(y + h + m, img.shape[0]),
                      max(x - m, 0):min(x + w + m, img.shape[1])]
        frames.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        times.append(i / fps)
    cap.release()
    return frames, times


def run(video_path: Path, duration_sec: float) -> dict:
    if MODE == "stub":
        return _stub(duration_sec)

    import torch
    frames, times = _sample_frames(video_path, N_FRAMES)
    if not frames:
        raise RuntimeError("영상에서 프레임을 읽지 못했습니다.")

    with torch.no_grad():
        inp = _proc(images=frames, return_tensors="pt").to(_device)
        px = inp["pixel_values"]
        if _device.startswith("cuda"):
            px = px.half()

        # GMU 입력용 1024-D (분류 직전 특징)
        pooled = _model.vision_model(pixel_values=px).pooler_output

        if MODE == "validated":
            probs = _head(pooled).softmax(-1)[:, 1].float().cpu().tolist()
        else:
            img = _model.get_image_features(pixel_values=px).float()
            img = img / img.norm(dim=-1, keepdim=True)
            sim = img @ _text_feat.T
            real = sim[:, :len(PROMPTS_REAL)].mean(1)
            fake = sim[:, len(PROMPTS_REAL):].mean(1)
            probs = torch.stack([real, fake], -1).mul(100).softmax(-1)[:, 1].cpu().tolist()

        emb = pooled.float().mean(0).cpu().tolist()

    step = duration_sec / max(len(probs), 1)
    timeline = []
    for i, p in enumerate(probs):
        t0 = times[i] if i < len(times) else i * step
        timeline.append({"start_sec": round(t0, 3),
                         "end_sec": round(min(t0 + step, duration_sec), 3),
                         "fake_score": round(float(p), 4)})
    top = sorted(probs, reverse=True)[:TOPK]
    return {"score": round(float(sum(top) / len(top)), 4),
            "timeline": timeline, "embedding": emb}


def _stub(duration_sec: float) -> dict:
    rng = random.Random(1234)
    n, step = 32, duration_sec / 32
    tl, probs = [], []
    for i in range(n):
        p = 0.05 + rng.random() * 0.12
        probs.append(p)
        tl.append({"start_sec": round(i * step, 3),
                   "end_sec": round((i + 1) * step, 3),
                   "fake_score": round(p, 4)})
    top = sorted(probs, reverse=True)[:TOPK]
    return {"score": round(sum(top) / len(top), 4),
            "timeline": tl, "embedding": [0.0] * EMB_DIM}
