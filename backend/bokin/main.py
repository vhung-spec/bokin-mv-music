"""BOKIN MV Studio — API backend (FastAPI) + phục vụ giao diện đã build."""
from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import service as S
from . import storage
from .config import REPO_ROOT, get_settings
from .db import get_db
from .jobs import get_manager
from .providers import ProviderError, get_provider, list_providers

log = logging.getLogger("bokin")


def _register_handlers() -> None:
    m = get_manager()
    m.register("image", S.handle_image_job)
    m.register("video", S.handle_video_job)
    m.register("export", S.handle_export_job)
    for k in ("story", "bible", "scenes", "image_prompt"):
        m.register(f"script_{k}", S.handle_script_job)
    m.register("lyrics_align", S.handle_align_job)

    def qa_job(ctx):
        from . import qa
        r = qa.check_project(ctx.job["project_id"], lambda p, m: ctx.progress(p, m))
        return {**r, "message": f"Đã kiểm tra {r['scenes']} cảnh, {r['warnings']} cảnh báo"}
    m.register("qa", qa_job)

    def lane(job: dict) -> str:
        if job["kind"] == "export":
            return "export"
        prov = job.get("provider") or ""
        if prov in ("sketch", "template"):
            return "fast"
        if prov in ("comfyui", "elevenlabs", "anthropic", "youtube"):
            return "remote"
        return "local"
    m.lane_of = lane


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    get_db()
    from . import library
    library.ensure_schema()
    _register_handlers()
    get_manager().start()
    log.info("BOKIN MV Studio sẵn sàng. Dữ liệu: %s", get_settings().data_dir)
    yield
    get_manager().stop()


app = FastAPI(title="BOKIN MV Studio", version="1.0", lifespan=lifespan)


@app.exception_handler(S.NotFound)
async def _nf(_: Request, e: S.NotFound):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(S.BadRequest)
async def _br(_: Request, e: S.BadRequest):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(ProviderError)
async def _pe(_: Request, e: ProviderError):
    return JSONResponse({"detail": str(e)}, status_code=400)


def _tmp_upload(f: UploadFile, max_mb: int = 500) -> Path:
    tmpdir = storage.data_dir() / "tmp"
    tmpdir.mkdir(exist_ok=True)
    fd, name = tempfile.mkstemp(dir=tmpdir, suffix=Path(f.filename or "").suffix.lower())
    size = 0
    with open(fd, "wb") as out:
        while chunk := f.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                Path(name).unlink(missing_ok=True)
                raise HTTPException(413, f"Tệp quá lớn (giới hạn {max_mb} MB)")
            out.write(chunk)
    return Path(name)


# ------------------------------------------------------------------ cấu hình / dịch vụ

@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/settings")
def settings():
    s = get_settings()
    return {"providers": {svc: list_providers(svc) for svc in ("script", "image", "video")},
            "pricing": s.get("pricing"), "export": s.get("export"), "config_file": str(s.path),
            "config_exists": s.path.exists(), "data_dir": str(s.data_dir)}


@app.post("/api/settings/check-comfyui")
def check_comfyui():
    """Kiểm tra máy chủ ComfyUI: kết nối, nút và file model mà từng workflow cần (trước khi chạy thật)."""
    from .providers import comfy_check
    s = get_settings()
    wfs = comfy_check.workflows_from_config(s.data, REPO_ROOT)
    by_url: dict[str, dict] = {}
    for name, w in wfs.items():
        by_url.setdefault(w["url"], {})[name] = w
    out = []
    for url, items in by_url.items():
        r = comfy_check.check_server(url, {n: w["path"] for n, w in items.items()},
                                     values={n: w["values"] for n, w in items.items()})
        out.append(r)
    return {"servers": out, "ok": all(r["ok"] for r in out)}


# ------------------------------------------------------------------ dự án

class ProjectIn(BaseModel):
    name: str = ""
    brief: dict = Field(default_factory=dict)


@app.get("/api/projects")
def projects():
    return S.list_projects()


@app.post("/api/projects")
def create_project(body: ProjectIn):
    p = S.create_project(body.name or body.brief.get("title") or "MV mới", body.brief)
    return S.project_state(p["id"])


@app.get("/api/projects/{pid}")
def project(pid: str):
    return S.project_state(pid)


class ProjectPatch(BaseModel):
    name: str | None = None
    brief: dict | None = None
    story: dict | None = None
    bible: dict | None = None
    settings: dict | None = None


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, body: ProjectPatch):
    S.update_project(pid, body.model_dump(exclude_none=True))
    return S.project_state(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    S.delete_project(pid)
    return {"ok": True}


@app.get("/api/projects/{pid}/bundle")
def bundle(pid: str, exports: str = "latest"):
    from . import bundle as bundle_mod
    p = S.get_project(pid)
    out = storage.data_dir() / "tmp" / f"{storage.slugify(p['name'])}_{pid}.bokin.zip"
    bundle_mod.export_bundle(pid, out, exports)
    return FileResponse(out, filename=out.name, media_type="application/zip")


@app.post("/api/projects/import")
def import_project(file: UploadFile = File(...)):
    from . import bundle as bundle_mod
    tmp = _tmp_upload(file, 4000)
    try:
        pid = bundle_mod.import_bundle(tmp)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e)) from e
    finally:
        tmp.unlink(missing_ok=True)
    return S.project_state(pid)


# ------------------------------------------------------------------ nhạc & lời

@app.post("/api/projects/{pid}/audio")
def upload_audio(pid: str, file: UploadFile = File(...)):
    tmp = _tmp_upload(file)
    try:
        S.set_audio(pid, tmp, file.filename or "nhac.mp3")
    except S.audio_mod.AudioError as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from e
    return S.project_state(pid)


@app.get("/api/projects/{pid}/audio/peaks")
def peaks(pid: str):
    return S.audio_peaks(pid)


@app.get("/api/projects/{pid}/audio/analysis")
def analysis(pid: str):
    a = S.audio_analysis(pid)
    a.pop("energy", None)
    return a


class LyricsIn(BaseModel):
    raw: str


@app.put("/api/projects/{pid}/lyrics")
def put_lyrics(pid: str, body: LyricsIn):
    S.set_lyrics(pid, body.raw)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/lyrics/file")
def lyrics_file(pid: str, file: UploadFile = File(...)):
    raw = file.file.read()
    for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    S.set_lyrics(pid, text)
    return S.project_state(pid)


class LinesIn(BaseModel):
    lines: list[dict]


@app.put("/api/projects/{pid}/lyrics/lines")
def put_lines(pid: str, body: LinesIn):
    S.update_lyric_lines(pid, body.lines)
    return S.project_state(pid)


class RedraftIn(BaseModel):
    vocal_start: float | None = None
    vocal_end: float | None = None


@app.post("/api/projects/{pid}/lyrics/redraft")
def redraft(pid: str, body: RedraftIn):
    S.redraft_lyrics(pid, body.vocal_start, body.vocal_end)
    return S.project_state(pid)


@app.get("/api/projects/{pid}/lyrics.lrc")
def lyrics_lrc(pid: str):
    from fastapi.responses import PlainTextResponse
    p = S.get_project(pid)
    return PlainTextResponse(S.lyr.to_lrc(p["lyrics"].get("lines") or [], p["name"]),
                             headers={"Content-Disposition": f"attachment; filename={storage.slugify(p['name'])}.lrc"})


# ------------------------------------------------------------------ kịch bản (AI / mẫu)

class ScriptIn(BaseModel):
    provider: str | None = None
    idempotency_key: str
    n: int = 3
    feedback: str = ""
    scene_ids: list[str] | None = None
    scene_id: str | None = None


@app.post("/api/projects/{pid}/script/{kind}")
def script_job(pid: str, kind: str, body: ScriptIn):
    if kind not in ("story", "bible", "scenes", "image_prompt"):
        raise HTTPException(404, "Không có tác vụ này")
    job = S.request_script(pid, kind, body.provider, body.idempotency_key, n=body.n, feedback=body.feedback,
                           scene_ids=body.scene_ids, scene_id=body.scene_id)
    return job


class ChooseIn(BaseModel):
    option_id: str | None = None
    custom: dict | None = None


@app.post("/api/projects/{pid}/story/choose")
def choose_story(pid: str, body: ChooseIn):
    S.choose_story(pid, body.option_id, body.custom)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/refs")
def add_ref(pid: str, file: UploadFile = File(...), entity_type: str = Form("character"), entity_key: str = Form(...),
            label: str = Form("")):
    tmp = _tmp_upload(file, 50)
    S.add_ref(pid, tmp, file.filename or "ref.png", entity_type, entity_key, label)
    return S.project_state(pid)


@app.delete("/api/projects/{pid}/refs/{rid}")
def del_ref(pid: str, rid: str):
    S.delete_ref(pid, rid)
    return S.project_state(pid)


# ------------------------------------------------------------------ cảnh

class SegmentIn(BaseModel):
    count: int | None = None
    replace: bool = True


@app.post("/api/projects/{pid}/scenes/segment")
def segment(pid: str, body: SegmentIn):
    S.segment_song(pid, body.count, body.replace)
    return S.project_state(pid)


class DraftScenesIn(BaseModel):
    count: int = 6
    planned: float = 5.0


@app.post("/api/projects/{pid}/scenes/draft")
def draft_scenes(pid: str, body: DraftScenesIn):
    S.create_draft_scenes(pid, body.count, body.planned)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/fit-audio")
def fit_audio(pid: str):
    S.fit_scenes_to_audio(pid)
    return S.project_state(pid)


class AddSceneIn(BaseModel):
    after_id: str | None = None


@app.post("/api/projects/{pid}/scenes")
def add_scene(pid: str, body: AddSceneIn):
    S.add_scene(pid, body.after_id)
    return S.project_state(pid)


class ScenePatch(BaseModel):
    label: str | None = None
    data: dict[str, Any] | None = None


@app.patch("/api/projects/{pid}/scenes/{sid}")
def patch_scene(pid: str, sid: str, body: ScenePatch):
    S.update_scene(pid, sid, body.model_dump(exclude_none=True))
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/choose")
def choose_option(pid: str, sid: str, body: ChooseIn):
    S.choose_option(pid, sid, body.option_id, body.custom)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/compose-prompt")
def compose_prompt(pid: str, sid: str):
    S.compose_prompt_now(pid, sid)
    return S.project_state(pid)


class CutIn(BaseModel):
    end: float


@app.post("/api/projects/{pid}/scenes/{sid}/cut")
def cut(pid: str, sid: str, body: CutIn):
    S.set_cut(pid, sid, body.end)
    return S.project_state(pid)


class SplitIn(BaseModel):
    t: float | None = None


@app.post("/api/projects/{pid}/scenes/{sid}/split")
def split(pid: str, sid: str, body: SplitIn):
    S.split_scene(pid, sid, body.t)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/merge-next")
def merge(pid: str, sid: str):
    S.merge_next(pid, sid)
    return S.project_state(pid)


@app.delete("/api/projects/{pid}/scenes/{sid}")
def delete_scene(pid: str, sid: str):
    S.delete_scene(pid, sid)
    return S.project_state(pid)


class OrderIn(BaseModel):
    order: list[str]


@app.post("/api/projects/{pid}/scenes/reorder")
def reorder(pid: str, body: OrderIn):
    S.reorder_scenes(pid, body.order)
    return S.project_state(pid)


# ------------------------------------------------------------------ ảnh

class ImageGenIn(BaseModel):
    provider: str | None = None
    count: int = 1
    idempotency_key: str
    prompt: str | None = None
    seed: int | None = None
    ref_ids: list[str] | None = None


@app.post("/api/projects/{pid}/scenes/{sid}/images/generate")
def gen_images(pid: str, sid: str, body: ImageGenIn):
    jobs = S.request_images(pid, sid, body.provider, body.count, body.idempotency_key, body.prompt, body.seed, body.ref_ids)
    return {"jobs": jobs}


@app.post("/api/projects/{pid}/scenes/{sid}/images/upload")
def upload_image(pid: str, sid: str, file: UploadFile = File(...)):
    tmp = _tmp_upload(file, 50)
    S.upload_image(pid, sid, tmp, file.filename or "anh.png")
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/images/{iid}/approve")
def approve_image(pid: str, sid: str, iid: str):
    S.approve_image(pid, sid, iid)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/unlock")
def unlock(pid: str, sid: str):
    S.unlock_image(pid, sid)
    return S.project_state(pid)


# ------------------------------------------------------------------ chuyển động

class MotionIn(BaseModel):
    scene_ids: list[str]
    provider: str | None = None
    variants: int = 1
    idempotency_key: str | None = None


@app.post("/api/projects/{pid}/motion/estimate")
def motion_estimate(pid: str, body: MotionIn):
    return S.motion_plan(pid, body.scene_ids, body.provider, body.variants)


@app.post("/api/projects/{pid}/motion/generate")
def motion_generate(pid: str, body: MotionIn):
    if not body.idempotency_key:
        raise HTTPException(400, "Thiếu idempotency_key")
    jobs = S.request_motion(pid, body.scene_ids, body.provider, body.variants, body.idempotency_key)
    return {"jobs": jobs}


@app.post("/api/projects/{pid}/scenes/{sid}/clips/upload")
def upload_clip(pid: str, sid: str, file: UploadFile = File(...), image_id: str | None = Form(None)):
    tmp = _tmp_upload(file, 2000)
    S.upload_clip(pid, sid, tmp, file.filename or "clip.mp4", image_id)
    return S.project_state(pid)


class ApproveClipIn(BaseModel):
    clip_id: str | None = None


@app.post("/api/projects/{pid}/scenes/{sid}/clips/approve")
def approve_clip(pid: str, sid: str, body: ApproveClipIn):
    S.approve_clip(pid, sid, body.clip_id)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/trim-to-clip")
def trim_to_clip(pid: str, sid: str):
    S.trim_scene_to_clip(pid, sid)
    return S.project_state(pid)


# ------------------------------------------------------------------ xuất

class ExportIn(BaseModel):
    kind: str
    idempotency_key: str
    aspect: str = "16:9"
    karaoke: bool | None = None


@app.post("/api/projects/{pid}/export")
def export(pid: str, body: ExportIn):
    return S.request_export(pid, body.kind, body.idempotency_key, body.aspect, body.karaoke)


@app.get("/api/projects/{pid}/export/plan")
def export_plan(pid: str, kind: str = "final", aspect: str = "16:9"):
    _, snapshot, _, meta = S.build_export_plan(pid, kind, aspect)
    return {"snapshot": snapshot, "warnings": meta["warnings"], "duration": meta["duration"], "size": [meta["cfg"]["width"], meta["cfg"]["height"]]}


class ExtendIn(BaseModel):
    provider: str | None = None
    idempotency_key: str


@app.post("/api/projects/{pid}/scenes/{sid}/clips/{cid}/extend")
def extend_clip(pid: str, sid: str, cid: str, body: ExtendIn):
    return S.request_extension(pid, sid, cid, body.provider, body.idempotency_key)


@app.post("/api/projects/{pid}/audio/vocal")
def upload_vocal(pid: str, file: UploadFile = File(...)):
    tmp = _tmp_upload(file)
    try:
        S.set_vocal(pid, tmp, file.filename or "giong_hat.wav")
    finally:
        tmp.unlink(missing_ok=True)
    return S.project_state(pid)


class AlignIn(BaseModel):
    idempotency_key: str


@app.post("/api/projects/{pid}/lyrics/align")
def align_lyrics(pid: str, body: AlignIn):
    """Căn lời tự động tới từng chữ bằng ElevenLabs (tính phí, cần quyền speech/alignment)."""
    S.get_project(pid)
    job, _ = get_manager().create(kind="lyrics_align", idempotency_key=body.idempotency_key, project_id=pid,
                                  provider="elevenlabs", paid=True, request={}, message="Đang chờ căn lời")
    return job


# ------------------------------------------------------------------ tác vụ

@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: str, active: bool = False):
    if active:
        return get_db().all("jobs", "project_id=? AND status IN ('queued','submitting','submitted','running','downloading','unknown')",
                            (pid,), order="created_at")
    return get_db().all("jobs", "project_id=?", (pid,), order="created_at DESC LIMIT 100")


@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    return j


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str):
    return get_manager().cancel(jid)


@app.post("/api/jobs/{jid}/check")
def check_job(jid: str):
    """Kiểm tra trạng thái ở dịch vụ trước khi gửi lại (dùng cho job 'unknown')."""
    m = get_manager()
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    service = {"image": "image", "video": "video"}.get(j["kind"])
    if j["status"] != "unknown" or not service:
        return {"job": j, "found": None, "message": "Tác vụ không ở trạng thái chưa rõ."}
    prov = get_provider(service, j["provider"])
    found = prov.find(j["id"], j)
    if found:
        return {"job": m.requeue_for_tracking(jid, found), "found": True,
                "message": f"Dịch vụ đã nhận yêu cầu (mã {found}). Đang theo dõi tiếp, không gửi lại."}
    j = get_db().update("jobs", jid, {"status": "failed", "message": "Dịch vụ không có yêu cầu này. Có thể gửi lại an toàn.",
                                     "error": "not_found_at_provider"})
    return {"job": j, "found": False, "message": "Dịch vụ không có yêu cầu này. Có thể gửi lại an toàn."}


class RetryIn(BaseModel):
    idempotency_key: str


@app.post("/api/jobs/{jid}/retry")
def retry_job(jid: str, body: RetryIn):
    """Gửi lại một tác vụ lỗi/hủy dưới dạng tác vụ MỚI (người dùng chủ động bấm)."""
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    if j["status"] not in ("failed", "cancelled"):
        raise HTTPException(400, "Chỉ gửi lại tác vụ đã lỗi hoặc đã hủy.")
    new, _ = get_manager().create(kind=j["kind"], idempotency_key=body.idempotency_key, project_id=j["project_id"],
                                  scene_id=j["scene_id"], provider=j["provider"], paid=bool(j["paid"]),
                                  request=j["request"], cost_estimate=j.get("cost_estimate"))
    return new


# ------------------------------------------------------------------ kiểm tra chất lượng & thư viện

class QaIn(BaseModel):
    idempotency_key: str


@app.post("/api/projects/{pid}/qa")
def run_qa(pid: str, body: QaIn):
    S.get_project(pid)
    job, _ = get_manager().create(kind="qa", idempotency_key=body.idempotency_key, project_id=pid, provider="qa",
                                  request={}, message="Đang chờ kiểm tra chất lượng")
    return job


@app.get("/api/library")
def library_list():
    from . import library
    return {"items": library.list_items(), "styles": library.STYLE_PRESETS}


class LibSaveIn(BaseModel):
    kind: str
    key: str


@app.post("/api/projects/{pid}/library/save")
def library_save(pid: str, body: LibSaveIn):
    from . import library
    return library.save_entity(pid, body.kind, body.key)


class LibUseIn(BaseModel):
    item_id: str


@app.post("/api/projects/{pid}/library/use")
def library_use(pid: str, body: LibUseIn):
    from . import library
    library.use_item(pid, body.item_id)
    return S.project_state(pid)


@app.delete("/api/library/{item_id}")
def library_delete(item_id: str):
    from . import library
    library.delete_item(item_id)
    return {"ok": True}


class StyleIn(BaseModel):
    preset_id: str


@app.post("/api/projects/{pid}/style")
def apply_style(pid: str, body: StyleIn):
    from . import library
    library.apply_style(pid, body.preset_id)
    return S.project_state(pid)


# ------------------------------------------------------------------ số liệu thí điểm

@app.get("/api/projects/{pid}/metrics")
def project_metrics(pid: str):
    from . import metrics
    S.get_project(pid)
    return metrics.project_metrics(pid)


@app.get("/api/metrics")
def all_metrics():
    from . import metrics
    return metrics.all_metrics()


@app.get("/api/metrics.csv")
def metrics_csv():
    from fastapi.responses import Response
    from . import metrics
    return Response(metrics.metrics_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=bokin_so_lieu.csv"})


# ------------------------------------------------------------------ media & giao diện

@app.get("/media/{path:path}")
def media(path: str):
    base = storage.data_dir().resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "Không có tệp")
    return FileResponse(p)


@app.get("/download/{path:path}")
def download(path: str):
    base = storage.data_dir().resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "Không có tệp")
    return FileResponse(p, filename=p.name)


DIST = REPO_ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{full:path}")
def spa(full: str):
    if full.startswith(("api/", "media/")):
        raise HTTPException(404)
    f = DIST / full
    if full and f.is_file():
        return FileResponse(f)
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return JSONResponse({"detail": "Chưa build giao diện. Chạy: cd frontend && npm install && npm run build"}, status_code=503)


def main():
    import uvicorn
    s = get_settings()
    uvicorn.run("bokin.main:app", host=s.get("server", "host"), port=int(s.get("server", "port")), log_level="info")


if __name__ == "__main__":
    main()
