"""Máy chủ GIẢ LẬP YouTube (OAuth + thumbnails.set) và Claude API (/v1/messages) cho test app Ảnh bìa.

Không tạo nội dung AI thật: Claude giả lập trả 3 phương án dựng từ bối cảnh gửi lên.
- POST /_mock/state       đổi chế độ (anthropic_mode: ok | refusal | max_tokens | rate_limit | bad_json | empty;
                          anthropic_reply: JSON trả về một lần thay cho phương án giả lập)
- GET  /_mock/requests    xem lại các yêu cầu đã nhận
- GET  /models/{tệp}      tệp model tách nền giả (kiểm tải model + md5)

Chạy riêng: python tests/mock_services.py --port 8199
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import threading
import time
import uuid

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from PIL import Image

app = FastAPI()
STATE: dict = {"requests": []}
LOCK = threading.Lock()


def _log(kind: str, body):
    with LOCK:
        STATE["requests"].append({"t": time.time(), "kind": kind, "body": body})


# ------------------------------------------------------------------ YouTube Data API v3 (giả lập)


@app.post("/oauth2/token")
async def yt_token(request: Request):
    form = dict((await request.form()).items())
    if form.get("grant_type") != "refresh_token" or not form.get("refresh_token"):
        raise HTTPException(400, "invalid_grant")
    _log("yt_token", {"client_id": form.get("client_id")})
    return {"access_token": "mock-yt-token", "expires_in": 3600, "token_type": "Bearer"}


def _yt_auth(request: Request):
    if request.headers.get("authorization") != "Bearer mock-yt-token":
        raise HTTPException(401, "auth")


@app.post("/upload/youtube/v3/thumbnails/set")
async def yt_thumb(request: Request, videoId: str):
    _yt_auth(request)
    data = await request.body()
    _log("yt_thumbnail", {"video_id": videoId, "bytes": len(data), "is_jpeg": data[:2] == b"\xff\xd8"})
    return {"items": [{"default": {"url": "mock"}}]}


# kênh của token giả lập; video "OTHERCHAN01" thuộc kênh khác; "PRIVATE0001" không đọc được (riêng tư)
MOCK_CHANNEL = {"id": "UCmockNhacTrinh", "title": "Nhạc Trịnh Tân Thời (giả lập)"}


@app.get("/youtube/v3/channels")
async def yt_channels(request: Request, mine: str = ""):
    _yt_auth(request)
    if STATE.get("yt_scope") == "upload":  # token chỉ có youtube.upload: YouTube trả 403
        raise HTTPException(403, "insufficientPermissions")
    return {"items": [{"id": MOCK_CHANNEL["id"], "snippet": {"title": MOCK_CHANNEL["title"],
                                                            "thumbnails": {"default": {"url": "/mock/kenh.jpg"}}}}]}


@app.get("/youtube/v3/videos")
async def yt_videos(request: Request, id: str = ""):
    _yt_auth(request)
    if STATE.get("yt_scope") == "upload":
        raise HTTPException(403, "insufficientPermissions")
    if id.startswith("PRIVATE"):
        return {"items": []}
    other = id.startswith("OTHERCHAN")
    return {"items": [{"id": id, "snippet": {
        "title": f"Video giả lập {id}", "channelId": "UCkhac" if other else MOCK_CHANNEL["id"],
        "channelTitle": "Kênh khác" if other else MOCK_CHANNEL["title"],
        "thumbnails": {"medium": {"url": f"/mock/{id}.jpg"}}}, "status": {"privacyStatus": "public"}}]}


@app.get("/oembed")
async def yt_oembed(url: str = ""):
    vid = url.rsplit("v=", 1)[-1]
    if vid.startswith("PRIVATE"):
        raise HTTPException(401, "private")
    return {"title": f"Video giả lập {vid}", "author_name": "Kênh khác" if vid.startswith("OTHERCHAN") else MOCK_CHANNEL["title"],
            "thumbnail_url": f"/mock/{vid}.jpg"}


# ------------------------------------------------------------------ Claude API (giả lập) — "Claude đề xuất" ảnh bìa
# STATE["anthropic_mode"]: ok (mặc định) | refusal | max_tokens | rate_limit | bad_json | empty


def _mock_thumb_proposals(ctx: dict) -> dict:
    hints = ctx.get("goi_y_san") or {}
    design = ctx.get("thiet_ke_hien_tai") or {}
    words = (hints.get("title") or design.get("ten_bai") or ctx.get("ten_anh_bia") or "Tên Bài Hát").split()
    faces = ctx.get("khung_mat_tim_duoc") or []
    face_x = (faces[0]["x"] + faces[0]["w"] / 2) if faces else 0.3
    side = "right" if face_x < 0.5 else "left"
    singer, composer = hints.get("singer") or "", hints.get("composer") or ""

    def w(text, style):
        return {"text": text, "style": style}

    def alt(ws, first):
        return [[w(x, first if i % 2 == 0 else ("serif" if first == "script" else "script"))] for i, x in enumerate(ws)]

    half = max(1, len(words) // 2)
    base = {"kicker": "MV OFFICIAL", "singer": singer, "credit_label": "Sáng tác:", "composer": composer,
            "album_label": "Album", "subtitle": "PHỐI MỚI AI TUYỆT ĐỈNH", "text_scale": 1.0, "glow": 1.0, "shade": 0.3,
            "sparkle": True, "swash": True, "person_behind": False, "rim_light": 0.0, "background_dim": 0.0,
            "caps_font": "cormorant-sc", "line_gap": 1.0, "ornament": "none", "kicker_below": False, "background_scene": ""}
    person = ctx.get("nguoi_tach_nen")
    props = [
        {**base, "label": "Tím hoài niệm", "why": "Nền tối lạnh, chữ bạc ánh tím nổi rõ ở vùng trống.",
         "template": "mv", "side": side, "theme": "tim", "title_lines": alt(words[:4], "script"),
         "serif_font": "playfair", "script_font": "great-vibes"},
        {**base, "label": "Vàng phòng trà", "ornament": "star", "kicker_below": True, "why": "Tông vàng ấm hợp ánh đèn, nêu tên nhạc sĩ.",
         "template": "mv-credit" if composer else "mv", "side": side, "theme": "vang",
         "title_lines": [[w(x, "serif") for x in words[:half]], [w(x, "script") for x in words[half:]]],
         "serif_font": "prata", "script_font": "pinyon", "text_scale": 1.05, "glow": 1.1},
        {**base, "label": "Xanh đêm", "why": "Xanh đêm dịu, chữ in hoa nổi bật hơn.",
         "template": "mv", "side": side, "theme": "xanh", "title_lines": alt(words[:4], "serif"),
         "serif_font": "playfair-bold", "script_font": "alex-brush", "shade": 0.45, "sparkle": False},
    ]
    if person:  # có vùng người: phương án đầu thêm viền sáng + làm tối nền, phương án 2 đặt chữ sau ca sĩ
        props[0].update(rim_light=0.45, background_dim=0.3)
        props[1].update(person_behind=True)
        props[2].update(background_scene="hoa-dao", theme="kim", person_x=-0.08, person_y=0.05, person_scale=1.15)
        if person["khung"]["x"] + person["khung"]["w"] / 2 >= 0.5:
            for p in props:
                p["side"] = "left"
    else:  # mô phỏng Claude "lỡ" bật hiệu ứng khi chưa tách nền: máy chủ phải tắt
        props[2].update(person_behind=True, rim_light=0.5, background_scene="noel", person_x=0.3, person_scale=1.4, person_flip=True)
    return {"image_notes": f"(giả lập) Ca sĩ ở bên {'trái' if side == 'right' else 'phải'}, bên kia còn trống.",
            "proposals": props, "background_advice": "(giả lập) Ảnh nền đủ dùng; nên chừa thêm khoảng trống phía chữ.",
            "background_prompt": "(mock) Cinematic portrait of a singer holding a vintage microphone, soft purple stage "
                                 "light, empty dark space on one side, 16:9, no text, no letters, no logo, no watermark"}


def _mock_review(ctx: dict) -> dict:
    """Lượt xem lại: giữ phương án cũ, sửa cái có cảnh báo (giãn dòng, làm tối nền), xếp phương án đẹp nhất đầu."""
    props = []
    for p, warns in zip(ctx["phuong_an_truoc"], ctx.get("canh_bao_tu_dong") or []):
        q = {**p, "label": p["label"] + " (đã chỉnh)", "why": "(giả lập) Đã giãn dòng, tăng độ tối nền sau chữ."}
        if warns:
            q.update(line_gap=1.4, shade=0.45)
        props.append(q)
    props.sort(key=lambda q: q["shade"] != 0.45)
    return {"image_notes": f"(giả lập) Đã xem {len(props)} bản vẽ thử.", "proposals": props,
            "background_advice": "(giả lập) Nền ổn.", "background_prompt": "(mock) stage, no text, no logo"}


@app.post("/v1/messages")
async def anthropic_messages(request: Request):
    body = await request.json()
    if not (request.headers.get("x-api-key") or request.headers.get("authorization", "").startswith("Bearer ")):
        raise HTTPException(401, "mock: thiếu khóa API")
    content = body["messages"][0]["content"]
    img = next((c for c in content if c.get("type") == "image"), None)
    n_images = sum(1 for c in content if c.get("type") == "image")
    text = next((c["text"] for c in content if c.get("type") == "text"), "")
    assert img and img["source"]["media_type"] == "image/jpeg", "mock: thiếu ảnh nền"
    with Image.open(io.BytesIO(base64.b64decode(img["source"]["data"]))) as im:
        img_size = im.size
    assert body["output_config"]["format"]["type"] == "json_schema", "mock: thiếu output_config.format"
    ctx, _ = json.JSONDecoder().raw_decode(text.split("(JSON):\n", 1)[1])
    _log("anthropic", {"model": body["model"], "system": body.get("system"), "context": ctx, "image_size": img_size,
                       "effort": body["output_config"].get("effort"), "beta": request.headers.get("anthropic-beta"),
                       "fallbacks": body.get("fallbacks"), "n_images": n_images, "ask": text.rsplit("\n\n", 1)[-1]})
    mode = STATE.get("anthropic_mode", "ok")
    await asyncio.sleep(float(STATE.get("anthropic_delay", 0.2)))
    if mode == "rate_limit":
        return JSONResponse({"type": "error", "error": {"type": "rate_limit_error", "message": "mock"}}, status_code=429,
                            headers={"retry-after": "0"})
    out = {"ok": _mock_review(ctx) if ctx.get("phuong_an_truoc") else _mock_thumb_proposals(ctx), "empty": {"image_notes": "", "proposals": [], "background_advice": "",
                                                       "background_prompt": ""}}.get(mode)
    if STATE.get("anthropic_reply"):  # trả lời đặt sẵn (một lần) — để xem thử phương án viết tay qua đúng luồng app
        out = STATE.pop("anthropic_reply")
    text_out = "{không phải json" if mode == "bad_json" else json.dumps(out or _mock_thumb_proposals(ctx), ensure_ascii=False)
    stop = {"refusal": "refusal", "max_tokens": "max_tokens"}.get(mode, "end_turn")
    return {"id": "msg_mock_" + uuid.uuid4().hex[:8], "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "thinking", "thinking": "", "signature": "mock"}, {"type": "text", "text": text_out}],
            "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 2400, "output_tokens": 1500}}


# ------------------------------------------------------------------ tệp model tách nền (giả lập GitHub releases)
MODEL_BYTES = b"mock-onnx-model\n" * 4096


@app.get("/models/{name}")
async def model_file(name: str):
    _log("model", {"name": name})
    if name.startswith("missing"):
        raise HTTPException(404, "not found")
    return Response(MODEL_BYTES, media_type="application/octet-stream")


# ------------------------------------------------------------------ điều khiển giả lập


@app.post("/_mock/state")
async def set_state(request: Request):
    STATE.update(await request.json())
    return {"ok": True}


@app.get("/_mock/requests")
def requests_log():
    return STATE["requests"]


def serve_in_thread(port: int) -> threading.Thread:
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(cfg)
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return th


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8199)
    a = ap.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=a.port)
