"""Ảnh phác thảo (không AI) và ảnh AI chạy CPU cục bộ (Stable Diffusion LCM + IP-Adapter)."""
from __future__ import annotations

import base64
import hashlib
import io
import platform
import textwrap
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .base import BaseProvider, ImageRequest, MediaResult, ProviderError

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf",
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = FONT_CANDIDATES[:]
    if bold:
        cands.insert(0, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        cands.insert(1, "C:/Windows/Fonts/arialbd.ttf")
    for c in cands:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _color(seed: str, i: int) -> tuple[int, int, int]:
    h = hashlib.sha1(f"{seed}{i}".encode()).digest()
    return (40 + h[0] % 120, 40 + h[1] % 100, 40 + h[2] % 110)


class SketchImageProvider(BaseProvider):
    name = "sketch"
    label = "Phác thảo nhanh (không AI)"
    service = "image"
    is_ai = False
    description = "Thẻ storyboard có chữ mô tả cảnh. Dùng để dựng thử nhịp trước khi tạo ảnh AI."

    def run(self, req: ImageRequest, out_path: Path, progress) -> MediaResult:
        W, H = 1920, 1080
        st = req.scene_text or {}
        seed = f"{st.get('title', '')}{req.seed}"
        top, bot = _color(seed, 0), _color(seed, 1)
        img = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(img)
        for y in range(H):
            a = y / H
            d.line([(0, y), (W, y)], fill=tuple(int(top[k] * (1 - a) + bot[k] * a) for k in range(3)))
        # đường chân trời + khối gợi bố cục theo cỡ cảnh
        size = (st.get("shot_size") or "").lower()
        hz = int(H * (0.62 if "toàn" in size else 0.75))
        d.rectangle([0, hz, W, H], fill=tuple(max(0, c - 25) for c in bot))
        fig_h = {"toàn": 0.22, "trung": 0.5, "cận": 0.85, "đặc": 0.95}.get(next((k for k in ["toàn", "trung", "cận", "đặc"] if k in size), "trung"), 0.5)
        fw = int(H * fig_h * 0.42)
        cx = W // 2 + (hashlib.sha1(seed.encode()).digest()[3] % 400) - 200
        d.ellipse([cx - fw // 4, hz - int(H * fig_h), cx + fw // 4, hz - int(H * fig_h) + fw // 2], fill=(20, 20, 24))
        d.rounded_rectangle([cx - fw // 2, hz - int(H * fig_h) + fw // 2, cx + fw // 2, hz + 40], radius=40, fill=(20, 20, 24))
        img = img.filter(ImageFilter.GaussianBlur(2))
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([0, H - 330, W, H], fill=(0, 0, 0, 150))
        d.text((60, 40), "PHÁC THẢO", font=font(34, True), fill=(255, 255, 255, 170))
        d.text((60, H - 310), (st.get("title") or "Cảnh").strip()[:70], font=font(56, True), fill=(255, 255, 255))
        meta = " · ".join(x for x in [st.get("shot_size"), st.get("characters"), st.get("location")] if x)
        d.text((60, H - 230), meta[:110], font=font(34), fill=(255, 220, 150))
        action = st.get("action") or req.prompt
        for i, line in enumerate(textwrap.wrap(action, 88)[:3]):
            d.text((60, H - 170 + i * 46), line, font=font(34), fill=(240, 240, 240))
        img.save(out_path, "JPEG", quality=90)
        return MediaResult(path=out_path, model="sketch-v1", seed=req.seed)


class LocalSDImageProvider(BaseProvider):
    """Gọi máy chủ ảnh cục bộ (tools/local_image_server.py): Dreamshaper-8 LCM + IP-Adapter."""
    name = "local_sd"
    label = "AI cục bộ trên CPU (Dreamshaper 8 LCM + IP-Adapter)"
    service = "image"
    supports_refs = True
    max_refs = 2
    description = ("Chạy trên máy chủ không cần GPU (~30–90 giây/ảnh). Nhận ảnh tham chiếu qua IP-Adapter. "
                   "Chất lượng thấp hơn Qwen-Image/Gemini; dùng để thử luồng khi chưa có GPU hoặc API.")

    def status(self):
        url = self.cfg.get("url", "").rstrip("/")
        try:
            r = httpx.get(f"{url}/health", timeout=3)
            if r.status_code == 200:
                return True, f"Máy chủ ảnh cục bộ sẵn sàng ({r.json().get('model', '')})"
            return False, f"Máy chủ ảnh trả lỗi {r.status_code}"
        except Exception:  # noqa: BLE001
            return False, f"Chưa chạy máy chủ ảnh cục bộ ở {url} (xem tools/local_image_server.py)"

    def run(self, req: ImageRequest, out_path: Path, progress) -> MediaResult:
        url = self.cfg.get("url", "").rstrip("/")
        refs = []
        for p in req.ref_paths[: self.max_refs]:
            refs.append(base64.b64encode(Path(p).read_bytes()).decode())
        # Mức ảnh hưởng ảnh tham chiếu theo cỡ cảnh: SD1.5 + IP-Adapter dễ biến mọi cảnh thành chân dung,
        # nên cảnh toàn dùng mức thấp (giữ bố cục), cảnh cận dùng mức cao (giữ gương mặt).
        shot = (req.scene_text.get("shot_size") or "").lower()
        by_shot = {"toàn": 0.12, "trung": 0.2, "cận": 0.4, "đặc": 0.4, **(self.cfg.get("ip_scale_by_shot") or {})}
        scale = next((v for k, v in by_shot.items() if k in shot), float(self.cfg.get("ip_scale", 0.2)))
        body = {"prompt": req.prompt, "negative_prompt": req.negative_prompt, "seed": req.seed,
                "width": int(self.cfg.get("width", 1024)), "height": int(self.cfg.get("height", 576)),
                "steps": int(self.cfg.get("steps", 8)), "ref_images": refs, "ip_scale": scale}
        progress(0.1, "Đang tạo ảnh bằng AI cục bộ (CPU)…")
        try:
            r = httpx.post(f"{url}/generate", json=body, timeout=float(self.cfg.get("timeout", 900)))
        except httpx.HTTPError as e:
            raise ProviderError(f"Không gọi được máy chủ ảnh cục bộ: {e}") from e
        if r.status_code != 200:
            raise ProviderError(f"Máy chủ ảnh cục bộ lỗi {r.status_code}: {r.text[:300]}")
        Image.open(io.BytesIO(r.content)).convert("RGB").save(out_path, "PNG")
        meta = {k[len("x-gen-"):]: v for k, v in r.headers.items() if k.lower().startswith("x-gen-")}
        return MediaResult(path=out_path, model=meta.get("model", "dreamshaper-8-lcm"),
                           seed=int(meta.get("seed", req.seed or 0)), params={**body, "ref_images": len(refs),
                                                                               "seconds": meta.get("seconds"),
                                                                               "host": platform.node()})
