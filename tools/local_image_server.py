"""Máy chủ ảnh AI cục bộ cho BOKIN MV Studio (chạy được trên CPU, không cần GPU).

Model: Lykon/dreamshaper-8-lcm (Stable Diffusion 1.5 tinh chỉnh + LCM, giấy phép
CreativeML OpenRAIL-M) + h94/IP-Adapter (Apache-2.0) để nhận ẢNH THAM CHIẾU thật.

Cài đặt (máy chủ, môi trường Python riêng):
    pip install torch diffusers transformers accelerate safetensors pillow fastapi uvicorn
    hf download Lykon/dreamshaper-8-lcm --local-dir models/dreamshaper-8-lcm
    hf download h94/IP-Adapter models/ip-adapter-plus_sd15.safetensors models/image_encoder/config.json \
        models/image_encoder/model.safetensors --local-dir models/ip-adapter
Chạy:
    python tools/local_image_server.py --models models --port 8082
API:
    GET  /health
    POST /generate {prompt, negative_prompt, seed, width, height, steps, ref_images:[base64], ip_scale} -> PNG
"""
from __future__ import annotations

import argparse
import base64
import io
import threading
import time
from pathlib import Path

import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel

app = FastAPI(title="BOKIN local image server")
STATE: dict = {}
LOCK = threading.Lock()


class AnalyzeIn(BaseModel):
    image: str                 # base64
    refs: list[str] = []       # base64 ảnh tham chiếu nhân vật


class GenIn(BaseModel):
    prompt: str
    negative_prompt: str = ""
    seed: int | None = None
    width: int = 896
    height: int = 504
    steps: int = 8
    guidance: float = 1.5
    ref_images: list[str] = []
    ip_scale: float = 0.55


def load(models: Path, threads: int):
    from diffusers import LCMScheduler, StableDiffusionPipeline
    torch.set_num_threads(threads)
    t0 = time.time()
    pipe = StableDiffusionPipeline.from_pretrained(str(models / "dreamshaper-8-lcm"), torch_dtype=torch.float32,
                                                   safety_checker=None, requires_safety_checker=False)
    pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
    ipa = models / "ip-adapter"
    has_ipa = (ipa / "models" / "ip-adapter-plus_sd15.safetensors").exists()
    if has_ipa:
        pipe.load_ip_adapter(str(ipa), subfolder="models", weight_name="ip-adapter-plus_sd15.safetensors",
                             image_encoder_folder="image_encoder")
    pipe.set_progress_bar_config(disable=True)
    STATE.update(pipe=pipe, has_ipa=has_ipa, load_seconds=round(time.time() - t0, 1))
    print(f"Đã nạp model trong {STATE['load_seconds']}s (IP-Adapter: {has_ipa})", flush=True)


@app.get("/health")
def health():
    if "pipe" not in STATE:
        raise HTTPException(503, "Đang nạp model")
    return {"ok": True, "model": "dreamshaper-8-lcm" + ("+ip-adapter-plus" if STATE["has_ipa"] else ""),
            "load_seconds": STATE["load_seconds"]}


@app.post("/generate")
def generate(body: GenIn):
    if "pipe" not in STATE:
        raise HTTPException(503, "Đang nạp model")
    pipe = STATE["pipe"]
    seed = body.seed if body.seed is not None else int(time.time()) % 2**31
    w, h = body.width - body.width % 8, body.height - body.height % 8
    kw = dict(prompt=body.prompt[:900], negative_prompt=body.negative_prompt or None, width=w, height=h,
              num_inference_steps=body.steps, guidance_scale=body.guidance,
              generator=torch.Generator("cpu").manual_seed(seed))
    refs = []
    for b in body.ref_images[:2]:
        refs.append(Image.open(io.BytesIO(base64.b64decode(b))).convert("RGB"))
    with LOCK:
        t0 = time.time()
        if STATE["has_ipa"]:
            if refs:
                pipe.set_ip_adapter_scale(body.ip_scale)
                kw["ip_adapter_image"] = refs[0] if len(refs) == 1 else [refs]
                if len(refs) > 1:
                    kw["ip_adapter_image"] = refs[0]
            else:
                pipe.set_ip_adapter_scale(0.0)
                kw["ip_adapter_image"] = Image.new("RGB", (224, 224), (128, 128, 128))
        with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16):
            img = pipe(**kw).images[0]
        dt = time.time() - t0
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"x-gen-seed": str(seed), "x-gen-seconds": f"{dt:.1f}", "x-gen-refs": str(len(refs)),
                             "x-gen-model": "dreamshaper-8-lcm" + ("+ip-adapter-plus" if refs else "")})


def _faces(img: Image.Image):
    import cv2
    import numpy as np
    g = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    min_side = max(24, int(min(g.shape) * 0.06))
    found = casc.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(min_side, min_side))
    return sorted([tuple(int(v) for v in f) for f in found], key=lambda f: -f[2] * f[3])


def _face_crop(img: Image.Image, box) -> Image.Image:
    x, y, w, h = box
    m = int(0.35 * w)
    return img.crop((max(0, x - m), max(0, y - m), min(img.width, x + w + m), min(img.height, y + h + m)))


def _embed(pipe, img: Image.Image):
    enc = getattr(pipe, "image_encoder", None)
    fe = getattr(pipe, "feature_extractor", None)
    if enc is None or fe is None:
        return None
    with torch.inference_mode():
        px = fe(images=img.convert("RGB"), return_tensors="pt").pixel_values.to(enc.dtype)
        e = enc(px).image_embeds[0]
    return e / e.norm()


@app.post("/analyze")
def analyze(body: AnalyzeIn):
    """Kiểm tra chất lượng: đếm khuôn mặt + độ giống (CLIP) giữa mặt trong ảnh và mặt trong ảnh tham chiếu."""
    if "pipe" not in STATE:
        raise HTTPException(503, "Đang nạp model")
    img = Image.open(io.BytesIO(base64.b64decode(body.image))).convert("RGB")
    faces = _faces(img)
    sims = []
    with LOCK:
        target = _embed(STATE["pipe"], _face_crop(img, faces[0]) if faces else img)
        for r in body.refs[:3]:
            ref = Image.open(io.BytesIO(base64.b64decode(r))).convert("RGB")
            rf = _faces(ref)
            e = _embed(STATE["pipe"], _face_crop(ref, rf[0]) if rf else ref)
            sims.append(round(float((target * e).sum()), 3) if target is not None and e is not None else None)
    return {"faces": len(faces), "boxes": faces[:5], "similarity": sims, "size": [img.width, img.height]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="models")
    ap.add_argument("--port", type=int, default=8082)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    threading.Thread(target=load, args=(Path(a.models), a.threads), daemon=True).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
