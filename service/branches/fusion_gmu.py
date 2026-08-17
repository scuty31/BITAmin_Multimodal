"""
융합.

  validated  GMU_CKPT 환경변수로 은희 님 GMU를 주면 이 상태.
  reference  없을 때. 브랜치 score를 임계값으로 나눠 4-class를 정합니다.
             이것이 곧 팀 평가 규칙의 baseline(규칙/평균 결합)입니다.
             GMU가 이걸 못 이기면 GMU를 쓸 이유가 없습니다.

GMU는 브랜치를 대체하지 않습니다. embedding을 받는 상위 층이라
GenD·AASIST는 계속 돌아야 하고, 시간 정보는 GMU에 남지 않습니다.
"""
from __future__ import annotations

import os
from pathlib import Path

CLASSES = ["real", "audio_fake", "video_fake", "both_fake"]

MODE = "reference"
_model = None
_device = "cpu"


def status() -> str:
    return MODE


def name() -> str:
    return {"validated": "GMU (영상 + 음성)",
            "reference": "규칙 결합 (GMU baseline)"}[MODE]


def load(device: str = "cuda:0") -> None:
    global MODE, _model, _device
    ckpt = os.environ.get("GMU_CKPT")
    if ckpt and Path(ckpt).is_file():
        # import torch
        # _model = torch.load(ckpt, map_location=device).eval()
        # MODE = "validated"; _device = device
        # print("[fusion] GMU 연결 → validated"); return
        print("[fusion] GMU_CKPT가 있지만 로딩 코드가 비어 있습니다 → reference")
    MODE = "reference"
    print("[fusion] 규칙 결합 사용 (GMU baseline)")


def run(video_emb, audio_emb, video_score, audio_score, cuts) -> dict:
    if MODE == "validated":
        # import torch
        # with torch.no_grad():
        #     xv = torch.tensor(video_emb).unsqueeze(0).to(_device)
        #     xa = torch.tensor(audio_emb).unsqueeze(0).to(_device)
        #     p = _model(xv, xa).softmax(-1).squeeze(0).tolist()
        # return {"probs": dict(zip(CLASSES, p))}
        raise NotImplementedError("GMU 추론 코드를 채우십시오")

    m = cuts["medium"]
    vf, af = video_score >= m, audio_score >= m
    cls = ("both_fake" if (vf and af) else
           "video_fake" if vf else
           "audio_fake" if af else "real")
    probs = {c: 0.05 for c in CLASSES}
    probs[cls] = 0.85
    return {"probs": probs}
