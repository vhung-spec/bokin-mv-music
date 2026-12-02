"""Đánh giá độ nhất quán nhân vật ở 3 cỡ cảnh (toàn / trung / cận), có và không có ảnh tham chiếu.

Gọi máy chủ ảnh cục bộ (tools/local_image_server.py). Kết quả: một bảng ảnh 2 hàng × 3 cột
(hàng trên: chỉ prompt; hàng dưới: prompt + ảnh tham chiếu qua IP-Adapter) để người dựng so sánh.

python tools/consistency_test.py --ref data/ref_me.png --out docs/nghiem_thu/nhat_quan_nhan_vat.jpg
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

CHAR = ("an elderly Vietnamese woman about 60, thin face, high cheekbones, salt-and-pepper hair in a low bun, "
        "wearing a faded brown ao ba ba blouse and black trousers")
SHOTS = [
    ("Toàn cảnh", f"Wide establishing shot, {CHAR}, standing small in the yard of an old wooden house beside a Mekong delta canal, coconut palms, golden evening light, cinematic film still"),
    ("Trung cảnh", f"Medium shot, {CHAR}, setting two white porcelain bowls on a low wooden tray table in a rustic kitchen, warm evening light, cinematic film still"),
    ("Cận cảnh", f"Close-up portrait, {CHAR}, looking toward the lane with longing eyes, soft backlight, cinematic film still"),
]


def gen(url: str, prompt: str, seed: int, ref: Path | None, scale: float = 0.6) -> tuple[Image.Image, float]:
    body = {"prompt": prompt, "negative_prompt": "text, watermark, two people, extra people, deformed hands",
            "seed": seed, "width": 896, "height": 504, "steps": 8}
    if ref:
        body["ref_images"] = [base64.b64encode(ref.read_bytes()).decode()]
        body["ip_scale"] = scale
    t = time.time()
    r = httpx.post(url + "/generate", json=body, timeout=900)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB"), time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8082")
    ap.add_argument("--ref", required=True)
    ap.add_argument("--out", default="docs/nghiem_thu/nhat_quan_nhan_vat.jpg")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--scales", default="0,0.35,0.6", help="mức ảnh hưởng ảnh tham chiếu (0 = không dùng)")
    a = ap.parse_args()
    ref = Path(a.ref)
    W, H = 448, 252
    scales = [float(x) for x in a.scales.split(",")]
    sheet = Image.new("RGB", (W * 3 + 200, H * len(scales) + 60), (20, 22, 27))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    except OSError:
        f = ImageFont.load_default()
    rf = Image.open(ref).convert("RGB")
    rf.thumbnail((180, 180))
    sheet.paste(rf, (10, 60 + H * (len(scales) - 1) + (H - rf.height) // 2))
    d.text((10, 60 + H * (len(scales) - 1) - 24), "Ảnh tham chiếu", font=f, fill=(255, 200, 140))
    times = []
    for col, (name, prompt) in enumerate(SHOTS):
        d.text((200 + col * W + 8, 20), name, font=f, fill=(255, 255, 255))
        for row, sc in enumerate(scales):
            im, dt = gen(a.url, prompt, a.seed + col, ref if sc > 0 else None, sc)
            times.append(round(dt, 1))
            im = im.resize((W, H))
            sheet.paste(im, (200 + col * W, 50 + row * H))
    for row, sc in enumerate(scales):
        d.text((10, 60 + row * H + 20), "Chỉ prompt" if sc == 0 else f"Tham chiếu {sc}", font=f, fill=(200, 200, 200))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(a.out, quality=88)
    print(json.dumps({"out": a.out, "seconds_per_image": times}))


if __name__ == "__main__":
    main()
