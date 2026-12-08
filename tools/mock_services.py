"""Máy chủ GIẢ LẬP ComfyUI + ElevenLabs Flows + YouTube + Google Gemini API (ảnh, Veo) + OpenAI API + Claude API để kiểm thử tích hợp (không tạo nội dung AI thật).

- Kiểm tra định dạng yêu cầu (workflow không còn placeholder, ảnh đầu vào được tải lên,
  start_frame có ảnh, generate_audio=false...).
- Mô phỏng thời gian xử lý, trả kết quả: ảnh có chữ "GIẢ LẬP", clip zoom từ đúng ảnh đầu vào.
- GET /_mock/requests để xem lại các yêu cầu đã nhận (dùng trong test chống gửi trùng).

Chạy: python tools/mock_services.py --port 8199
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageDraw

app = FastAPI()
WORK = Path(tempfile.mkdtemp(prefix="bokin_mock_"))
(WORK / "input").mkdir()
(WORK / "output").mkdir()
STATE = {"prompts": {}, "flows": {}, "requests": [], "delay": 1.5}
LOCK = threading.Lock()


def _log(kind: str, body):
    with LOCK:
        STATE["requests"].append({"t": time.time(), "kind": kind, "body": body})


def _make_image(text: str, out: Path, size=(1024, 576)):
    im = Image.new("RGB", size, (60, 70, 90))
    d = ImageDraw.Draw(im)
    d.text((30, 30), "GIA LAP / MOCK", fill=(255, 200, 120))
    d.text((30, 70), text[:120], fill=(255, 255, 255))
    im.save(out)


def _make_video(src: Path | None, frames: int, out: Path, fps: int = 24):
    if src is None or not src.exists():
        src = WORK / "blank.png"
        _make_image("no input", src)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(src), "-f", "lavfi", "-i", "sine=frequency=440",
                    "-filter_complex", f"[0:v]scale=1280:720,zoompan=z='1+0.001*on':d={frames}:s=1280x720:fps={fps}[v]",
                    "-map", "[v]", "-map", "1:a", "-frames:v", str(frames), "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)


# ------------------------------------------------------------------ ComfyUI
@app.get("/system_stats")
def stats():
    return {"devices": [{"name": "MOCK GPU (giả lập)"}]}


@app.post("/upload/image")
async def upload(image: UploadFile = File(...), overwrite: str = Form("true"), type: str = Form("input")):
    dest = WORK / "input" / image.filename
    dest.write_bytes(await image.read())
    _log("comfy_upload", {"name": image.filename})
    return {"name": image.filename, "subfolder": "", "type": "input"}


@app.post("/prompt")
async def prompt(req: Request):
    body = await req.json()
    wf = body["prompt"]
    pid = body.get("prompt_id") or str(uuid.uuid4())
    raw = str(wf)
    if "{{" in raw:
        return JSONResponse({"error": "placeholder còn sót", "node_errors": {"x": raw[:200]}}, status_code=400)
    _log("comfy_prompt", {"prompt_id": pid, "classes": sorted({n["class_type"] for n in wf.values()})})
    with LOCK:
        if pid in STATE["prompts"]:
            return {"prompt_id": pid, "number": 0, "node_errors": {}}
        STATE["prompts"][pid] = {"wf": wf, "t": time.time()}
    return {"prompt_id": pid, "number": len(STATE["prompts"]), "node_errors": {}}


def _finish_comfy(pid: str):
    job = STATE["prompts"][pid]
    if "outputs" in job:
        return job["outputs"]
    wf = job["wf"]
    is_video = any(n["class_type"] == "SaveVideo" for n in wf.values())
    imgs = [n["inputs"]["image"] for n in wf.values() if n["class_type"] == "LoadImage"]
    if is_video:
        frames = next((int(n["inputs"]["length"]) for n in wf.values() if n["class_type"] == "Wan22ImageToVideoLatent"), 49)
        name = f"clip_{pid[:8]}.mp4"
        _make_video(WORK / "input" / imgs[0] if imgs else None, frames, WORK / "output" / name)
        job["outputs"] = {"12": {"images": [{"filename": name, "subfolder": "", "type": "output"}], "animated": [True]}}
    else:
        text = next((n["inputs"].get("text") or n["inputs"].get("prompt") for n in wf.values()
                     if n["class_type"] in ("CLIPTextEncode", "TextEncodeQwenImageEditPlus")), "")
        name = f"img_{pid[:8]}.png"
        _make_image(f"{text} | refs={len(imgs)}", WORK / "output" / name)
        job["outputs"] = {"10": {"images": [{"filename": name, "subfolder": "", "type": "output"}]}}
    return job["outputs"]


@app.get("/history/{pid}")
def history(pid: str):
    job = STATE["prompts"].get(pid)
    if not job or time.time() - job["t"] < STATE["delay"]:
        return {}
    outs = _finish_comfy(pid)
    return {pid: {"status": {"status_str": "success", "completed": True, "messages": []}, "outputs": outs}}


@app.get("/queue")
def queue():
    running = [[0, pid, {}, {}, []] for pid, j in STATE["prompts"].items() if time.time() - j["t"] < STATE["delay"]]
    return {"queue_running": running, "queue_pending": []}


@app.get("/view")
def view(filename: str, subfolder: str = "", type: str = "output"):
    p = WORK / type / filename
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# ------------------------------------------------------------------ ElevenLabs Flows
@app.post("/v1/flows/{kind}")
async def flows_create(kind: str, req: Request):
    body = await req.json()
    if not req.headers.get("xi-api-key"):
        raise HTTPException(401, {"detail": {"code": "unauthorized", "message": "missing key"}})
    summary = {k: (v if k not in ("images", "start_frame") else "…") for k, v in body.items()}
    if kind == "video" and body.get("model_id", "").startswith("creatify"):
        # hát nhép: ảnh + audio
        if (body.get("image") or {}).get("type") != "inline_base64" or (body.get("audio") or {}).get("type") != "inline_base64":
            raise HTTPException(422, "creatify cần image + audio")
        summary = {"model_id": body["model_id"], "image_bytes": len(base64.b64decode(body["image"]["content_base64"])),
                   "audio_bytes": len(base64.b64decode(body["audio"]["content_base64"])), "audio_mime": body["audio"]["mime_type"]}
        body = {**body, "start_frame": body["image"], "duration_secs": 4}
    elif kind == "video":
        sf = body.get("start_frame") or {}
        if sf.get("type") != "inline_base64":
            raise HTTPException(422, "start_frame bắt buộc")
        summary["start_frame_bytes"] = len(base64.b64decode(sf["content_base64"]))
        if body.get("generate_audio") is not False:
            raise HTTPException(422, "BOKIN phải tắt generate_audio")
    else:
        summary["n_images"] = len(body.get("images") or [])
    gid = uuid.uuid4().hex[:20]
    with LOCK:
        STATE["flows"][gid] = {"kind": kind, "body": body, "t": time.time()}
    _log(f"el_{kind}", summary)
    return {"id": gid, "status": "pending"}


@app.get("/v1/flows/{kind}")
def flows_list(kind: str):
    return {"generations": [{"id": g, "status": "completed"} for g, j in STATE["flows"].items() if j["kind"] == kind],
            "next_cursor": None, "has_more": False}


@app.get("/v1/flows/{kind}/{gid}")
def flows_get(kind: str, gid: str, request: Request):
    j = STATE["flows"].get(gid)
    if not j:
        raise HTTPException(404)
    if time.time() - j["t"] < STATE["delay"]:
        return {"id": gid, "status": "generating"}
    out = WORK / "output" / f"el_{gid}.{'mp4' if kind == 'video' else 'png'}"
    if not out.exists():
        if kind == "video":
            src = WORK / "input" / f"el_{gid}_start.png"
            Image.open(io.BytesIO(base64.b64decode(j["body"]["start_frame"]["content_base64"]))).convert("RGB").save(src)
            _make_video(src, int(j["body"].get("duration_secs", 4)) * 24, out)
        else:
            _make_image(j["body"]["prompt"], out)
    base = str(request.base_url).rstrip("/")
    return {"id": gid, "status": "completed", "content_url": f"{base}/_files/{out.name}",
            "content_mime_type": "video/mp4" if kind == "video" else "image/png"}


@app.post("/v1/forced-alignment")
async def forced_alignment(file: UploadFile = File(...), text: str = Form(...)):
    data = await file.read()
    words = [w for w in text.split() if w]
    _log("el_align", {"bytes": len(data), "words": len(words)})
    # giả lập: mỗi chữ 0,4 s bắt đầu từ 1,0 s
    return {"characters": [], "loss": 0.1,
            "words": [{"text": w, "start": 1.0 + 0.4 * i, "end": 1.0 + 0.4 * i + 0.35, "loss": 0.1} for i, w in enumerate(words)]}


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


@app.post("/upload/youtube/v3/videos")
async def yt_videos_init(request: Request):
    _yt_auth(request)
    if request.query_params.get("uploadType") != "resumable":
        raise HTTPException(400, "BOKIN phải dùng uploadType=resumable")
    meta = await request.json()
    sid = uuid.uuid4().hex[:12]
    with LOCK:
        STATE.setdefault("yt_sessions", {})[sid] = {"meta": meta, "size": int(request.headers.get("x-upload-content-length", 0))}
    _log("yt_init", {"title": meta["snippet"]["title"], "privacy": meta["status"]["privacyStatus"],
                     "lang": meta["snippet"].get("defaultAudioLanguage"), "size": STATE["yt_sessions"][sid]["size"]})
    base = str(request.base_url).rstrip("/")
    return JSONResponse({}, headers={"Location": f"{base}/upload/_yt_session/{sid}"})


@app.put("/upload/_yt_session/{sid}")
async def yt_videos_put(sid: str, request: Request):
    _yt_auth(request)
    sess = STATE.get("yt_sessions", {}).get(sid)
    if not sess:
        raise HTTPException(404)
    data = await request.body()
    if sess["size"] and len(data) != sess["size"]:
        raise HTTPException(400, "Kích thước không khớp")
    vid = "yt" + uuid.uuid4().hex[:9]
    _log("yt_upload", {"bytes": len(data), "video_id": vid, "is_mp4": data[4:8] == b"ftyp"})
    return {"id": vid, "snippet": sess["meta"]["snippet"], "status": sess["meta"]["status"]}


@app.post("/upload/youtube/v3/thumbnails/set")
async def yt_thumb(request: Request, videoId: str):
    _yt_auth(request)
    data = await request.body()
    _log("yt_thumbnail", {"video_id": videoId, "bytes": len(data), "is_jpeg": data[:2] == b"\xff\xd8"})
    return {"items": [{"default": {"url": "mock"}}]}


@app.post("/upload/youtube/v3/captions")
async def yt_captions(request: Request):
    _yt_auth(request)
    data = await request.body()
    ok = b'"language": "vi"' in data and b"-->" in data
    _log("yt_captions", {"bytes": len(data), "has_vi_srt": ok})
    if not ok:
        raise HTTPException(400, "Thiếu phụ đề")
    return {"id": "cap1"}


# ------------------------------------------------------------------ Google Gemini API (giả lập)
GEMINI_MODELS = [
    {"name": "models/gemini-3-pro-image-preview", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3-pro", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    {"name": "models/veo-3.1-generate-preview", "supportedGenerationMethods": ["predictLongRunning"]},
    {"name": "models/veo-3.1-fast-generate-preview", "supportedGenerationMethods": ["predictLongRunning"]},
]


def _g_auth(request: Request):
    if not request.headers.get("x-goog-api-key"):
        raise HTTPException(401, "missing key")


def _g_err(code: int, msg: str):
    return JSONResponse({"error": {"code": code, "message": msg, "status": "INVALID_ARGUMENT"}}, status_code=code)


@app.get("/v1beta/models")
def g_models(request: Request):
    _g_auth(request)
    return {"models": GEMINI_MODELS}


@app.post("/v1beta/models/{model_action}")
async def g_model_action(model_action: str, request: Request):
    _g_auth(request)
    model, _, action = model_action.partition(":")
    body = await request.json()
    if action == "generateContent":
        parts = body["contents"][0]["parts"]
        imgs = [p for p in parts if "inline_data" in p or "inlineData" in p]
        text = " ".join(p.get("text", "") for p in parts)
        gc = body.get("generationConfig") or {}
        _log("g_image", {"model": model, "refs": len(imgs), "aspect": (gc.get("imageConfig") or {}).get("aspectRatio"),
                         "size": (gc.get("imageConfig") or {}).get("imageSize"), "modalities": gc.get("responseModalities"),
                         "ref_bytes": [len(base64.b64decode((p.get("inline_data") or p.get("inlineData"))["data"])) for p in imgs]})
        if "BLOCKME" in text:
            return {"promptFeedback": {"blockReason": "SAFETY"}}
        out = WORK / "output" / f"g_{uuid.uuid4().hex[:8]}.png"
        _make_image(text[:200], out, size=(1408, 768))
        return {"candidates": [{"content": {"parts": [{"text": "Here is the image"},
                                                      {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(out.read_bytes()).decode()}}]},
                                "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 1120, "totalTokenCount": 2320}}
    if action == "predictLongRunning":
        inst = body["instances"][0]
        params = body.get("parameters") or {}
        if "seed" in params and STATE.get("veo_reject_seed", True):
            return _g_err(400, 'Invalid JSON payload received. Unknown name "seed" at \'parameters\': Cannot find field.')
        img = inst.get("image") or {}
        if "inlineData" in img:
            raw, form = base64.b64decode(img["inlineData"]["data"]), "inlineData"
        elif "bytesBase64Encoded" in img:
            raw, form = base64.b64decode(img["bytesBase64Encoded"]), "bytesBase64Encoded"
        else:
            return _g_err(400, "image is required for image-to-video")
        dur = int(params.get("durationSeconds", 8))
        if dur not in (4, 6, 8) or (params.get("resolution") == "1080p" and dur != 8):
            return _g_err(400, f"durationSeconds {dur} not supported for resolution {params.get('resolution')}")
        oid = uuid.uuid4().hex[:12]
        src = WORK / "input" / f"veo_{oid}.png"
        src.write_bytes(raw)
        with LOCK:
            STATE.setdefault("veo", {})[oid] = {"t": time.time(), "dur": dur, "prompt": inst.get("prompt", ""), "src": str(src)}
        _log("g_veo", {"model": model, "image_form": form, "image_bytes": len(raw), "params": params,
                       "prompt": inst.get("prompt", "")[:300]})
        return {"name": f"models/{model}/operations/{oid}"}
    return _g_err(404, f"unknown action {action}")


@app.get("/v1beta/models/{model}/operations/{oid}")
def g_operation(model: str, oid: str, request: Request):
    _g_auth(request)
    op = STATE.get("veo", {}).get(oid)
    if not op:
        raise HTTPException(404)
    name = f"models/{model}/operations/{oid}"
    if time.time() - op["t"] < STATE["delay"]:
        return {"name": name, "done": False}
    if "BLOCKME" in op["prompt"]:
        return {"name": name, "done": True, "response": {"generateVideoResponse": {
            "raiMediaFilteredCount": 1, "raiMediaFilteredReasons": ["Video bị lọc (giả lập)"]}}}
    base = str(request.base_url).rstrip("/")
    return {"name": name, "done": True, "response": {"@type": "type.googleapis.com/google.ai.generativelanguage.v1beta.PredictLongRunningResponse",
            "generateVideoResponse": {"generatedSamples": [{"video": {"uri": f"{base}/v1beta/files/{oid}:download?alt=media"}}]}}}


@app.get("/v1beta/files/{fid}")
def g_download(fid: str, request: Request):
    _g_auth(request)
    oid = fid.split(":")[0]
    op = STATE.get("veo", {}).get(oid)
    if not op:
        raise HTTPException(404)
    out = WORK / "output" / f"veo_{oid}.mp4"
    if not out.exists():
        _make_video(Path(op["src"]), op["dur"] * 24, out)
    return FileResponse(out, media_type="video/mp4")


# ------------------------------------------------------------------ OpenAI API (giả lập)
OPENAI_MODELS = ["gpt-5.5", "gpt-5.4", "gpt-5.4-mini", "gpt-image-2", "gpt-image-1.5", "text-embedding-3-large", "tts-1"]


def _o_auth(request: Request):
    if not (request.headers.get("authorization") or "").startswith("Bearer "):
        raise HTTPException(401, "Missing bearer authentication in header")


def _o_err(msg: str, param: str):
    return JSONResponse({"error": {"message": msg, "type": "invalid_request_error", "param": param,
                                   "code": "unsupported_parameter"}}, status_code=400)


def _fake(schema: dict, ids: list[str], depth: int = 0, text: str = "Mẹ đặt bát cơm lên bàn (giả lập)"):
    t = schema.get("type")
    if t == "object":
        return {k: (ids.pop(0) if k == "scene_id" and ids else _fake(v, ids, depth + 1, text)) for k, v in schema["properties"].items()}
    if t == "array":
        n = len(ids) if ids and "scene_id" in json.dumps(schema["items"]) else 3
        return [_fake(schema["items"], ids, depth + 1, text) for _ in range(n)]
    return text


@app.get("/v1/models")
def o_models(request: Request):
    _o_auth(request)
    return {"object": "list", "data": [{"id": m, "object": "model"} for m in OPENAI_MODELS]}


@app.post("/v1/chat/completions")
async def o_chat(request: Request):
    _o_auth(request)
    body = await request.json()
    if "temperature" in body:
        return _o_err("Unsupported value: 'temperature' does not support 0.8 with this model.", "temperature")
    if "max_tokens" in body:
        return _o_err("Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead.", "max_tokens")
    rf = body.get("response_format") or {}
    js = rf.get("json_schema") or {}
    user = body["messages"][-1]["content"]
    _log("o_chat", {"model": body.get("model"), "rf_type": rf.get("type"), "strict": js.get("strict"), "name": js.get("name"),
                    "max_completion_tokens": body.get("max_completion_tokens"), "reasoning_effort": body.get("reasoning_effort"),
                    "system_vi": "tiếng Việt" in body["messages"][0]["content"]})
    import re as _re
    ids = list(dict.fromkeys(_re.findall(r"sc_[0-9a-f]{6,}", user)))
    text = "Mother gently sets the rice bowl on the table (mock)" if js.get("name") == "translate_motion" else \
        "Mẹ đặt bát cơm lên bàn (giả lập)"
    content = json.dumps(_fake(js["schema"], ids, text=text), ensure_ascii=False) if js.get("schema") else "{}"
    return {"id": "chatcmpl-mock", "model": body.get("model"), "choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": content, "refusal": None}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 700, "total_tokens": 1600}}


def _o_image_resp(prompt: str):
    out = WORK / "output" / f"o_{uuid.uuid4().hex[:8]}.png"
    _make_image(prompt[:200], out, size=(1536, 1024))
    return {"created": int(time.time()), "data": [{"b64_json": base64.b64encode(out.read_bytes()).decode()}],
            "usage": {"input_tokens": 300, "output_tokens": 6000}}


@app.post("/v1/images/generations")
async def o_img_gen(request: Request):
    _o_auth(request)
    body = await request.json()
    _log("o_image", {"mode": "generations", "model": body.get("model"), "size": body.get("size"), "refs": 0,
                     "quality": body.get("quality")})
    return _o_image_resp(body.get("prompt", ""))


@app.post("/v1/images/edits")
async def o_img_edit(request: Request):
    _o_auth(request)
    form = await request.form()
    imgs = form.getlist("image[]")
    if "input_fidelity" in form and STATE.get("openai_reject_fidelity"):
        return _o_err("Unknown parameter: 'input_fidelity'.", "input_fidelity")
    sizes = [len(await f.read()) for f in imgs]
    _log("o_image", {"mode": "edits", "model": form.get("model"), "size": form.get("size"), "refs": len(imgs),
                     "ref_bytes": sizes, "fidelity": form.get("input_fidelity")})
    return _o_image_resp(form.get("prompt", ""))


# ------------------------------------------------------------------ Claude API (giả lập) — "Claude đề xuất" ảnh bìa
# STATE["anthropic_mode"]: ok (mặc định) | refusal | max_tokens | rate_limit | bad_json | empty

def _mock_thumb_proposals(ctx: dict) -> dict:
    hints = ctx.get("goi_y_san") or {}
    words = (hints.get("title") or ctx.get("ten_anh_bia") or "Tên Bài Hát").split()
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
            "sparkle": True, "swash": True}
    props = [
        {**base, "label": "Tím hoài niệm", "why": "Nền tối lạnh, chữ bạc ánh tím nổi rõ ở vùng trống.",
         "template": "mv", "side": side, "theme": "tim", "title_lines": alt(words[:4], "script"),
         "serif_font": "playfair", "script_font": "great-vibes"},
        {**base, "label": "Vàng phòng trà", "why": "Tông vàng ấm hợp ánh đèn, nêu tên nhạc sĩ.",
         "template": "mv-credit" if composer else "mv", "side": side, "theme": "vang",
         "title_lines": [[w(x, "serif") for x in words[:half]], [w(x, "script") for x in words[half:]]],
         "serif_font": "prata", "script_font": "pinyon", "text_scale": 1.05, "glow": 1.1},
        {**base, "label": "Xanh đêm", "why": "Xanh đêm dịu, chữ in hoa nổi bật hơn.",
         "template": "mv", "side": side, "theme": "xanh", "title_lines": alt(words[:4], "serif"),
         "serif_font": "playfair-bold", "script_font": "alex-brush", "shade": 0.45, "sparkle": False},
    ]
    return {"image_notes": f"(giả lập) Ca sĩ ở bên {'trái' if side == 'right' else 'phải'}, bên kia còn trống.",
            "proposals": props, "background_advice": "(giả lập) Ảnh nền đủ dùng; nên chừa thêm khoảng trống phía chữ.",
            "background_prompt": "(mock) Cinematic portrait of a singer holding a vintage microphone, soft purple stage "
                                 "light, empty dark space on one side, 16:9, no text, no letters, no logo, no watermark"}


@app.post("/v1/messages")
async def anthropic_messages(request: Request):
    body = await request.json()
    if not (request.headers.get("x-api-key") or request.headers.get("authorization", "").startswith("Bearer ")):
        raise HTTPException(401, "mock: thiếu khóa API")
    content = body["messages"][0]["content"]
    img = next((c for c in content if c.get("type") == "image"), None)
    text = next((c["text"] for c in content if c.get("type") == "text"), "")
    assert img and img["source"]["media_type"] == "image/jpeg", "mock: thiếu ảnh nền"
    with Image.open(io.BytesIO(base64.b64decode(img["source"]["data"]))) as im:
        img_size = im.size
    assert body["output_config"]["format"]["type"] == "json_schema", "mock: thiếu output_config.format"
    ctx = json.loads(text.split("(JSON):\n", 1)[1].rsplit("\n\nHãy", 1)[0])
    _log("anthropic", {"model": body["model"], "system": body.get("system"), "context": ctx, "image_size": img_size,
                       "effort": body["output_config"].get("effort"), "beta": request.headers.get("anthropic-beta"),
                       "fallbacks": body.get("fallbacks")})
    mode = STATE.get("anthropic_mode", "ok")
    await asyncio.sleep(float(STATE.get("anthropic_delay", 0.2)))
    if mode == "rate_limit":
        return JSONResponse({"type": "error", "error": {"type": "rate_limit_error", "message": "mock"}}, status_code=429,
                            headers={"retry-after": "0"})
    out = {"ok": _mock_thumb_proposals(ctx), "empty": {"image_notes": "", "proposals": [], "background_advice": "",
                                                       "background_prompt": ""}}.get(mode)
    text_out = "{không phải json" if mode == "bad_json" else json.dumps(out or _mock_thumb_proposals(ctx), ensure_ascii=False)
    stop = {"refusal": "refusal", "max_tokens": "max_tokens"}.get(mode, "end_turn")
    return {"id": "msg_mock_" + uuid.uuid4().hex[:8], "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "thinking", "thinking": "", "signature": "mock"}, {"type": "text", "text": text_out}],
            "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 2400, "output_tokens": 1500}}


# ------------------------------------------------------------------ trang Google Flow (giả lập giao diện web)
FLOW_LANDING = """<!doctype html><html><head><meta charset=utf-8><title>Flow (mock)</title></head><body>
<header>{signin}</header><main><h1>Flow</h1><button onclick="location.href='/fx/tools/flow/project/'+Math.random().toString(16).slice(2,10)">New project</button></main>
</body></html>"""

FLOW_PROJECT = r"""<!doctype html><html><head><meta charset=utf-8><title>Flow project (mock)</title>
<style>body{font-family:sans-serif} #results img{width:280px} #results video{width:280px} [hidden]{display:none}</style></head><body>
<main>
 <div id=results></div>
 <div id=progress></div>
 <div id=toast role=alert></div>
 <div id=dialog role=dialog hidden><p>Crop</p><button onclick="dialog.hidden=true">Crop and save</button></div>
 <div id=bar>
  <button id=modeBtn onclick="menu.hidden=!menu.hidden">Text to Video</button>
  <div id=menu role=listbox hidden>
   <div role=option onclick="setMode('frames')">Frames to Video</div>
   <div role=option onclick="setMode('image')">Create Image</div>
  </div>
  <button id=frameBtn aria-label="Add first frame" hidden onclick="target='frame';file.click()">+</button>
  <button id=ingBtn aria-label="Add ingredient" hidden onclick="target='ref';file.click()">+</button>
  <input type=file id=file accept="image/*" style="display:none">
  <button aria-label="Settings" onclick="settings.hidden=!settings.hidden">&#9881;</button>
  <div id=settings role=menu hidden>
   <div role=menuitemradio onclick="window.aspect='16:9'">Landscape (16:9)</div>
   <div role=menuitemradio onclick="window.outputs=1">1</div>
  </div>
  <textarea id=promptBox placeholder="Generate a video with text and frames..."></textarea>
  <button aria-label="Generate" onclick="gen()">&#8594;</button>
 </div>
</main>
<script>
let mode='text', target='frame', frame=null, refs=[]; window.aspect='';
function setMode(m){mode=m;menu.hidden=true;modeBtn.textContent=m=='frames'?'Frames to Video':'Create Image';
  frameBtn.hidden=m!='frames';ingBtn.hidden=m!='image';}
file.onchange=()=>{const f=file.files[0]; if(!f)return; if(target=='frame')frame=f; else refs.push(f); file.value=''; dialog.hidden=false;};
async function gen(){
  const fd=new FormData(); fd.append('mode',mode); fd.append("prompt",promptBox.value); fd.append('aspect',window.aspect||'');
  if(frame)fd.append('frame',frame); refs.forEach(r=>fd.append('refs',r));
  const r=await fetch('/fx/_mock/generate',{method:'POST',body:fd}); const d=await r.json();
  if(d.error){toast.textContent=d.error;return;}
  for(const p of [12,37,68,100]){progress.textContent=p+'%'; await new Promise(z=>setTimeout(z,350));}
  progress.textContent='';
  const el=document.createElement(mode=='image'?'img':'video'); el.src=d.url; results.appendChild(el);
  frame=null; refs=[];
}
</script></body></html>"""


@app.get("/fx/tools/flow")
def flow_landing(signed_out: int = 0):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(FLOW_LANDING.format(signin="<button>Sign in</button>" if signed_out else "<span>user@example.com · 1,000 AI credits</span>"))


@app.get("/fx/tools/flow/project/{pid}")
def flow_project(pid: str):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(FLOW_PROJECT)


@app.post("/fx/_mock/generate")
async def flow_generate(request: Request):
    form = await request.form()
    mode, prompt = form.get("mode"), form.get("prompt") or ""
    frame = form.get("frame")
    refs = form.getlist("refs")
    frame_bytes = await frame.read() if frame is not None and hasattr(frame, "read") else b""
    ref_sizes = [len(await r.read()) for r in refs]
    _log("flow_generate", {"mode": mode, "prompt": prompt[:300], "aspect": form.get("aspect"), "frame_bytes": len(frame_bytes),
                           "refs": len(refs), "ref_bytes": ref_sizes})
    if "BLOCKME" in prompt:
        return {"error": "This prompt violates our policies. Please try a different prompt."}
    gid = uuid.uuid4().hex[:10]
    if mode == "image":
        out = WORK / "output" / f"flow_{gid}.png"
        _make_image("FLOW " + prompt[:150], out, size=(1376, 768))
    elif mode == "frames" and frame_bytes:
        src = WORK / "input" / f"flow_{gid}.png"
        src.write_bytes(frame_bytes)
        out = WORK / "output" / f"flow_{gid}.mp4"
        _make_video(src, 48, out)
    else:
        return {"error": "Something went wrong (mock: thiếu khung đầu)"}
    return {"url": f"/_files/{out.name}"}


@app.post("/_mock/state")
async def set_state(request: Request):
    STATE.update(await request.json())
    return {"ok": True}


@app.get("/_files/{name}")
def files(name: str):
    return FileResponse(WORK / "output" / name)


@app.get("/_mock/requests")
def requests_log():
    return STATE["requests"]


@app.post("/_mock/delay")
def set_delay(seconds: float):
    STATE["delay"] = seconds
    return {"delay": seconds}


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
