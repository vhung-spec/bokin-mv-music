"""Dựng video bằng FFmpeg với độ chính xác theo khung hình.

Nguyên tắc đồng bộ:
- Ranh giới cảnh i (giây) được quy về khung hình F_i = round(t_i * fps).
- Mỗi cảnh render đúng n_i = F_{i+1} - F_i khung hình (ảnh tĩnh, clip cắt đoạn,
  giữ khung cuối hoặc làm chậm), không có âm thanh.
- Ghép các đoạn bằng concat (không nén lại), sau đó ghép NHẠC GỐC chạy liên tục
  từ đầu đến cuối. Âm thanh do model video tự sinh bị loại bỏ (-an).
- Tổng số khung = round(thời lượng nhạc * fps) => lệch hình/nhạc ≤ 1/2 khung.
Mỗi đoạn được lưu cache theo nội dung, nên xuất lại chỉ render cảnh đã đổi.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

RENDER_VERSION = "r4"


class RenderError(RuntimeError):
    pass


def run(cmd: list[str], timeout: int = 3600, cwd: str | Path | None = None) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if p.returncode != 0:
        raise RenderError(f"FFmpeg lỗi: {p.stderr.strip()[-800:]}")
    return p.stdout


def probe_media(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-show_entries",
               "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames,duration,sample_rate,channels,pix_fmt,profile",
               "-of", "json", str(path)])
    info = json.loads(out)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)

    def fr(s: str | None) -> float:
        if not s or s == "0/0":
            return 0.0
        n, d = s.split("/")
        return float(n) / float(d) if float(d) else 0.0

    res = {"duration": float(info.get("format", {}).get("duration") or 0), "has_video": v is not None,
           "has_audio": a is not None}
    if v:
        res.update({"width": v.get("width"), "height": v.get("height"), "fps": round(fr(v.get("r_frame_rate")), 3),
                    "avg_fps": round(fr(v.get("avg_frame_rate")), 3), "video_codec": v.get("codec_name"),
                    "pix_fmt": v.get("pix_fmt"), "profile": v.get("profile"),
                    "nb_frames": int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else None,
                    "video_duration": float(v.get("duration") or 0)})
    if a:
        res.update({"audio_codec": a.get("codec_name"), "audio_duration": float(a.get("duration") or 0),
                    "sample_rate": int(a.get("sample_rate") or 0), "channels": a.get("channels")})
    return res


def image_size(path: Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def crop_scale_filter(src_w: int, src_h: int, out_w: int, out_h: int, crop: dict | None) -> str:
    """Giữ tỷ lệ: cắt vùng 16:9 (vùng người dựng chọn, mặc định ở giữa) rồi phóng."""
    target = out_w / out_h
    if crop and all(k in crop for k in ("x", "y", "w")):
        cw = max(16, int(round(crop["w"] * src_w)))
        ch = int(round(cw / target))
        if ch > src_h:
            ch = src_h
            cw = int(round(ch * target))
        cx = int(round(crop["x"] * src_w))
        cy = int(round(crop["y"] * src_h))
    else:
        if src_w / src_h > target:
            ch, cw = src_h, int(round(src_h * target))
        else:
            cw, ch = src_w, int(round(src_w / target))
        cx, cy = (src_w - cw) // 2, (src_h - ch) // 2
    cw -= cw % 2
    ch -= ch % 2
    cx = max(0, min(cx, src_w - cw))
    cy = max(0, min(cy, src_h - ch))
    return f"crop={cw}:{ch}:{cx}:{cy},scale={out_w}:{out_h}:flags=lanczos,setsar=1"


@dataclass
class SegmentSpec:
    kind: str                 # image | clip | chain | black
    frames: int
    path: Path | None = None
    crop: dict | None = None
    source_in: float = 0.0
    fit: str = "freeze"       # freeze | slow
    still_motion: str = "none"  # none | zoom_in | zoom_out
    meta: dict = field(default_factory=dict)
    pieces: list[Path] | None = None   # chain: clip gốc + các clip nối tiếp (từ khung cuối)
    fade_in: int = 0          # số khung mờ từ đen ở đầu cảnh
    fade_out: int = 0         # số khung mờ về đen ở cuối cảnh
    pre_pad: int = 0          # hát nhép: giữ khung đầu N khung trước khi clip chạy (dịch hình chậm lại so với tiếng)

    def key(self, cfg: dict) -> str:
        def stat(p: Path):
            s = p.stat()
            return [str(p), s.st_size, int(s.st_mtime)]
        st = stat(self.path) if self.path else None
        ps = [stat(p) for p in self.pieces] if self.pieces else None
        parts = [RENDER_VERSION, self.kind, self.frames, st, ps, self.crop, round(self.source_in, 3), self.fit,
                 self.still_motion, self.fade_in, self.fade_out, cfg]
        if self.pre_pad:
            parts.append({"pre_pad": self.pre_pad})
        payload = json.dumps(parts, sort_keys=True)
        return hashlib.sha1(payload.encode()).hexdigest()[:20]


def _x264(cfg: dict) -> list[str]:
    return ["-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]), "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-g", str(cfg["fps"] * 2), "-video_track_timescale", str(cfg["fps"] * 512),
            "-r", str(cfg["fps"]), "-an"]


def _fades(spec: SegmentSpec) -> str:
    n = spec.frames
    f = []
    if spec.fade_in:
        f.append(f"fade=t=in:s=0:n={min(spec.fade_in, n)}")
    if spec.fade_out:
        k = min(spec.fade_out, n)
        f.append(f"fade=t=out:s={n - k}:n={k}")
    return ("," + ",".join(f)) if f else ""


def render_segment(spec: SegmentSpec, out: Path, cfg: dict) -> None:
    W, H, fps, n = cfg["width"], cfg["height"], cfg["fps"], spec.frames
    tmp = out.with_suffix(".part.mp4")
    fades = _fades(spec)
    if spec.kind == "black" or (not spec.path and not spec.pieces):
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={fps}",
               "-frames:v", str(n), *_x264(cfg), str(tmp)]
    elif spec.kind == "chain" and spec.pieces:
        # clip gốc (từ source_in) + các clip nối tiếp (bỏ khung đầu trùng với khung cuối clip trước)
        inputs, parts, total = [], [], 0.0
        for i, p in enumerate(spec.pieces or []):
            info = probe_media(p)
            dur = info.get("video_duration") or info["duration"]
            start = spec.source_in if i == 0 else 1.0 / fps
            total += max(0.0, dur - start)
            inputs += ["-i", str(p)]
            parts.append(f"[{i}:v]trim=start={start:.4f},setpts=PTS-STARTPTS,fps={fps},"
                         f"{crop_scale_filter(info['width'], info['height'], W, H, spec.crop)},format=yuv420p[v{i}]")
        k = len(spec.pieces or [])
        pad = max(0.0, n / fps - total) + 2.0 / fps
        graph = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(k)) + \
            f"concat=n={k}:v=1:a=0,tpad=stop_mode=clone:stop_duration={pad:.4f}{fades},format=yuv420p[out]"
        cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[out]",
               "-frames:v", str(n), *_x264(cfg), str(tmp)]
    elif spec.kind == "image":
        sw, sh = image_size(spec.path)
        cs = crop_scale_filter(sw, sh, W, H, spec.crop)
        if spec.still_motion in ("zoom_in", "zoom_out"):
            # đẩy/kéo rất chậm trên ảnh tĩnh, phóng 2x trước để giảm rung
            z = "1+0.08*on/{n}" if spec.still_motion == "zoom_in" else "1.08-0.08*on/{n}"
            z = z.format(n=max(1, n - 1))
            vf = (f"{cs},scale={W * 2}:{H * 2}:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':"
                  f"y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={fps}{fades},format=yuv420p")
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(spec.path), "-vf", vf, "-frames:v", str(n), *_x264(cfg), str(tmp)]
        else:
            cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(fps), "-i", str(spec.path),
                   "-vf", f"{cs}{fades},format=yuv420p", "-frames:v", str(n), *_x264(cfg), str(tmp)]
    elif spec.kind == "clip":
        info = probe_media(spec.path)
        dur = info.get("video_duration") or info["duration"]
        sw, sh = info["width"], info["height"]
        s0 = max(0.0, min(spec.source_in, max(0.0, dur - 1.0 / fps)))
        avail = max(1.0 / fps, dur - s0)
        need = n / fps
        chain = ["setpts=PTS-STARTPTS"]
        if spec.fit == "slow" and avail < need - 1e-3:
            chain.append(f"setpts=PTS*{need / avail:.6f}")
        chain.append(f"fps={fps}")
        if spec.pre_pad:
            chain.append(f"tpad=start_mode=clone:start_duration={spec.pre_pad / fps:.4f}")
            avail += spec.pre_pad / fps
        chain.append(crop_scale_filter(sw, sh, W, H, spec.crop))
        pad = max(0.0, need - avail) + 2.0 / fps
        chain.append(f"tpad=stop_mode=clone:stop_duration={pad:.4f}{fades}")
        chain.append("format=yuv420p")
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{s0:.4f}", "-i", str(spec.path), "-an", "-vf", ",".join(chain),
               "-frames:v", str(n), *_x264(cfg), str(tmp)]
    else:
        raise RenderError(f"Loại đoạn không hỗ trợ: {spec.kind}")
    run(cmd)
    got = probe_media(tmp).get("nb_frames")
    if got is not None and got != n:
        raise RenderError(f"Đoạn render sai số khung: cần {n}, có {got} ({spec.meta.get('scene_id')})")
    tmp.replace(out)


def frame_plan(bounds: list[tuple[float, float]], duration: float, fps: int) -> list[tuple[int, int]]:
    """Quy ranh giới cảnh về khung hình; phủ kín [0, round(duration*fps))."""
    total = int(round(duration * fps))
    out = []
    for s, e in bounds:
        out.append((int(round(s * fps)), int(round(e * fps))))
    if out:
        out[0] = (0, out[0][1])
        out[-1] = (out[-1][0], total)
    return out


def export_video(segments: list[SegmentSpec], audio_path: Path | None, out_path: Path, cache_dir: Path, cfg: dict,
                 progress: Callable[[float, str], None] | None = None, workers: int = 2,
                 title: str = "", subtitles_ass: str | None = None) -> dict:
    """Render từng đoạn (có cache), ghép, gắn nhạc gốc. Trả về thông tin thời gian render."""
    t0 = time.time()
    cache_dir.mkdir(parents=True, exist_ok=True)
    progress = progress or (lambda p, m: None)
    seg_files: list[Path] = []
    todo = []
    for spec in segments:
        if spec.frames <= 0:
            continue
        f = cache_dir / f"seg_{spec.key(cfg)}.mp4"
        seg_files.append(f)
        if not f.exists():
            todo.append((spec, f))
    reused = len(seg_files) - len(todo)
    done = 0

    def work(item):
        spec, f = item
        render_segment(spec, f, cfg)
        return f

    if todo:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for _ in ex.map(work, todo):
                done += 1
                progress(0.05 + 0.8 * done / len(todo), f"Đã dựng {done}/{len(todo)} đoạn (dùng lại {reused})")
    t_seg = time.time() - t0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_path.parent) as td:
        lst = Path(td) / "list.txt"
        lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in seg_files), encoding="utf-8")
        video_only = Path(td) / "video.mp4"
        progress(0.88, "Đang ghép các đoạn")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video_only)])
        progress(0.94, "Đang ghép nhạc gốc")
        tmp_out = out_path.with_suffix(".part.mp4")
        vcodec = ["-c:v", "copy"]
        if subtitles_ass:
            # in chữ karaoke lên hình: phải nén lại luồng hình một lần (libass)
            (Path(td) / "karaoke.ass").write_text(subtitles_ass, encoding="utf-8")
            vcodec = ["-vf", "ass=karaoke.ass", *_x264(cfg)[:-1]]
            progress(0.9, "Đang in chữ karaoke")
        if audio_path:
            run(["ffmpeg", "-y", "-v", "error", "-i", str(video_only.resolve()), "-i", str(Path(audio_path).resolve()),
                 "-map", "0:v:0", "-map", "1:a:0", *vcodec, "-c:a", "aac", "-b:a", cfg.get("audio_bitrate", "192k"), "-ar", "48000", "-ac", "2",
                 "-metadata", f"title={title}", "-metadata", "encoder=BOKIN MV Studio", "-movflags", "+faststart",
                 str(tmp_out.resolve())], cwd=td)
        else:
            run(["ffmpeg", "-y", "-v", "error", "-i", str(video_only.resolve()), *vcodec, "-movflags", "+faststart",
                 str(tmp_out.resolve())], cwd=td)
        tmp_out.replace(out_path)
    return {"segments": len(seg_files), "rendered": len(todo), "reused": reused,
            "seconds_segments": round(t_seg, 2), "seconds_total": round(time.time() - t0, 2)}


def verify_export(path: Path, audio_duration: float | None, cfg: dict) -> dict:
    """Kiểm tra bằng ffprobe: kích thước, fps, codec, audio, độ lệch thời lượng."""
    info = probe_media(path)
    fps = cfg["fps"]
    frames = info.get("nb_frames")
    vdur = frames / fps if frames else info.get("video_duration", 0)
    checks = []

    def chk(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    chk("Kích thước", info.get("width") == cfg["width"] and info.get("height") == cfg["height"],
        f"{info.get('width')}×{info.get('height')}")
    chk("Tốc độ khung hình", abs((info.get("fps") or 0) - fps) < 0.01, f"{info.get('fps')} fps")
    chk("Codec hình", info.get("video_codec") == "h264", f"{info.get('video_codec')} {info.get('profile') or ''} {info.get('pix_fmt')}")
    if audio_duration is not None:
        chk("Codec tiếng", info.get("audio_codec") == "aac", f"{info.get('audio_codec')} {info.get('sample_rate')} Hz")
        diff = abs(vdur - audio_duration)
        chk("Lệch hình/nhạc ≤ 1 khung", diff <= 1.0 / fps + 1e-6,
            f"hình {vdur:.4f}s, nhạc gốc {audio_duration:.4f}s, lệch {diff * 1000:.1f} ms ({diff * fps:.2f} khung)")
        adur = info.get("audio_duration") or 0
        chk("Tiếng trong MP4 đủ dài", abs(adur - audio_duration) <= 0.05,
            f"luồng tiếng {adur:.4f}s")
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "probe": info, "video_duration": round(vdur, 4)}


def _tc(seconds: float, fps: int) -> str:
    f = int(round(seconds * fps))
    h, rem = divmod(f, 3600 * fps)
    m, rem = divmod(rem, 60 * fps)
    s, fr = divmod(rem, fps)
    return f"{h:02d}:{m:02d}:{s:02d}:{fr:02d}"


def premiere_package(rows: list[dict], audio_path: Path | None, out_dir: Path, fps: int, title: str) -> Path:
    """Thư mục dựng tiếp trong Premiere: nhạc gốc, media đánh số, CSV điểm vào/ra, XML timeline.

    rows: [{index, scene_id, label, kind ('clip'|'image'|'none'), path, source_in, source_out,
            tl_in, tl_out, fit, lyrics}]
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    if audio_path:
        a = out_dir / f"00_nhac_goc{audio_path.suffix.lower()}"
        shutil.copy2(audio_path, a)
        files.append(a.name)
    for r in rows:
        if r["kind"] == "clip":
            name = f"{r['index']:02d}_{r['scene_id']}.mp4"
            info = probe_media(Path(r["path"]))
            if abs(float(info.get("fps") or fps) - fps) < 0.01:
                # bỏ tiếng do model tự sinh, không nén lại hình
                run(["ffmpeg", "-y", "-v", "error", "-i", str(r["path"]), "-map", "0:v:0", "-c", "copy", "-an",
                     str(out_dir / name)])
            else:
                # clip khác fps timeline (vd hát nhép 16 fps): đổi về đúng fps để điểm vào/ra trong XML khớp từng khung
                run(["ffmpeg", "-y", "-v", "error", "-i", str(r["path"]), "-map", "0:v:0", "-an", "-vf", f"fps={fps}",
                     "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(out_dir / name)])
        elif r["kind"] == "image":
            name = f"{r['index']:02d}_{r['scene_id']}{Path(r['path']).suffix.lower()}"
            shutil.copy2(r["path"], out_dir / name)
        else:
            name = ""
        r["file"] = name
    with open(out_dir / "timeline.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["thu_tu", "canh_id", "nhan", "ten_file", "loai", "nguon_vao_s", "nguon_ra_s", "nguon_vao_tc",
                    "nguon_ra_tc", "timeline_vao_s", "timeline_ra_s", "timeline_vao_tc", "timeline_ra_tc",
                    "thoi_luong_s", "xu_ly_do_dai", "loi_hat", "hat_nhep_dich_khung"])
        for r in rows:
            w.writerow([r["index"], r["scene_id"], r["label"], r["file"], r["kind"], f"{r['source_in']:.3f}",
                        f"{r['source_out']:.3f}", _tc(r["source_in"], fps), _tc(r["source_out"], fps),
                        f"{r['tl_in']:.3f}", f"{r['tl_out']:.3f}", _tc(r["tl_in"], fps), _tc(r["tl_out"], fps),
                        f"{r['tl_out'] - r['tl_in']:.3f}", r.get("fit", ""), r.get("lyrics", ""),
                        r.get("lipsync_offset", "")])
    (out_dir / "timeline_premiere.xml").write_text(_xmeml(rows, audio_path, out_dir, fps, title), encoding="utf-8")
    from .config import get_settings
    lip = bool(get_settings().get("app", "clip_workflow", default=False))  # 1.5 mặc định: không còn hát nhép
    (out_dir / "HUONG_DAN.txt").write_text(
        "BỘ DỰNG TIẾP TRONG PREMIERE PRO\n"
        "================================\n"
        "1. Giải nén cả thư mục vào ổ máy (giữ nguyên tên file).\n"
        "2. Premiere > File > Import > chọn timeline_premiere.xml để có sẵn timeline (nếu Premiere hỏi đường dẫn,\n"
        "   chọn Link Media và trỏ tới thư mục này).\n"
        "   Hoặc import toàn bộ file media và đặt theo cột timeline_vao_tc/timeline_ra_tc trong timeline.csv.\n"
        f"3. Thông số: {fps} fps, 1920x1080. Nhạc gốc là 00_nhac_goc.* đặt tại 00:00:00:00.\n"
        + ("4. Clip đã bỏ tiếng do model tự sinh. Cột nguon_vao/nguon_ra là đoạn trích trong clip gốc;\n"
           "   cột xu_ly_do_dai cho biết cảnh dùng 'giữ khung cuối' hay 'làm chậm' khi clip ngắn hơn cảnh.\n" if lip else
           "4. Mỗi cảnh là ẢNH ĐÃ DUYỆT, đúng độ dài cảnh (loai = image trong timeline.csv). App không nhận clip về:\n"
           "   làm chuyển động bằng công cụ của bạn rồi thay ảnh như mục 7. Luôn dùng nhạc gốc, bỏ tiếng của clip.\n")
        + ("5. Cảnh hát nhép: clip bắt đầu đúng mốc đầu cảnh, tốc độ 100%. Cột hat_nhep_dich_khung = số khung đã dịch\n"
           "   (+ hình vào muộn, - bỏ khung đầu). Không đổi tốc độ clip hát nhép khi chỉnh trong Premiere.\n" if lip else
           "5. Mỗi cảnh trên timeline đã đúng điểm vào / ra theo nhạc: thay clip thì giữ nguyên điểm vào / ra để không lệch\n"
           "   nhạc (clip dài hơn thì cắt bớt đuôi).\n") +
        "6. Mở ở máy Windows khác: bấm đúp NOI_LAI_MEDIA.bat (trong thư mục đã giải nén) -> tạo\n"
        "   timeline_premiere_may_nay.xml trỏ tới media ngay trong thư mục này; import tệp đó thay cho timeline_premiere.xml.\n"
        "   Vẫn báo thiếu media: chọn Locate/Link Media, trỏ tới một tệp trong thư mục này, Premiere tự nối các tệp còn lại.\n"
        + ("7. Tự làm chuyển động ngay trong Premiere: cảnh chưa có clip là ẢNH TĨNH (loai = image trong timeline.csv).\n" if lip
           else "7. Thay ảnh bằng clip tự làm (gói bàn giao ở khu Bàn giao có khung đầu, đoạn nhạc và prompt từng cảnh).\n")
        + ("   Ảnh gốc đã duyệt của mọi cảnh nằm trong anh_goc/ (tên tệp = mã lượt), chỉ dẫn chuyển động + cảnh nào hát nhép\n"
           "   trong chuyen_dong.csv. Làm clip bằng công cụ của bạn rồi thay ảnh tĩnh: chuột phải > Replace With Clip /\n"
           "   Replace Footage; clip đặt ở đúng đầu cảnh, cảnh hát nhép để tốc độ 100%.\n" if lip else
           "   Ảnh gốc đã duyệt của mọi cảnh nằm trong anh_goc/, chỉ dẫn chuyển động + prompt tiếng Anh trong\n"
           "   chuyen_dong.csv. Làm clip bằng công cụ của bạn rồi thay ảnh tĩnh: chuột phải > Replace With Clip /\n"
           "   Replace Footage; clip đặt ở đúng đầu cảnh.\n"),
        encoding="utf-8")
    (out_dir / "noi_lai_media_windows.ps1").write_text(RELINK_PS1, encoding="ascii", newline="\r\n")
    (out_dir / "NOI_LAI_MEDIA.bat").write_text(RELINK_BAT, encoding="ascii", newline="\r\n")
    zpath = out_dir.with_suffix(".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
        for p in sorted(x for x in out_dir.rglob("*") if x.is_file()):
            z.write(p, f"{out_dir.name}/{p.relative_to(out_dir).as_posix()}")
    return zpath


# Nối lại media trên máy Windows khác: viết lại mọi <pathurl> về thư mục chứa script (bộ dựng để phẳng, mọi media
# nằm cùng thư mục). Chỉ ký tự ASCII để Windows PowerShell 5.1 đọc đúng.
RELINK_PS1 = r"""# BOKIN MV Studio - noi lai media cho Premiere tren may nay
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path $dir 'timeline_premiere.xml'
$dst = Join-Path $dir 'timeline_premiere_may_nay.xml'
$parts = ($dir -replace '\\', '/').Split('/') | ForEach-Object { [Uri]::EscapeDataString($_) }
$base = 'file://localhost/' + ($parts -join '/')
$text = [IO.File]::ReadAllText($src, [Text.Encoding]::UTF8)
$n = 0
$text = [regex]::Replace($text, '<pathurl>[^<]*/([^/<]+)</pathurl>', {
    param($m)
    $script:n++
    '<pathurl>' + $base + '/' + $m.Groups[1].Value + '</pathurl>'
})
[IO.File]::WriteAllText($dst, $text, (New-Object Text.UTF8Encoding $false))
$missing = @()
foreach ($m in [regex]::Matches($text, '<pathurl>[^<]*/([^/<]+)</pathurl>')) {
    $f = Join-Path $dir ([Uri]::UnescapeDataString($m.Groups[1].Value))
    if (-not (Test-Path -LiteralPath $f)) { $missing += $f }
}
Write-Host "Da tao: $dst ($n duong dan media)"
if ($missing.Count -gt 0) { Write-Host "THIEU TEP:"; $missing | ForEach-Object { Write-Host "  $_" } }
else { Write-Host 'Du media. Premiere: File > Import > timeline_premiere_may_nay.xml' }
"""
RELINK_BAT = r"""@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0noi_lai_media_windows.ps1"
pause
"""


def _xmeml(rows: list[dict], audio_path: Path | None, out_dir: Path, fps: int, title: str) -> str:
    """Timeline dạng Final Cut Pro 7 XML (Premiere Pro import được)."""
    from xml.sax.saxutils import escape

    def fr(t: float) -> int:
        return int(round(t * fps))

    total = max([fr(r["tl_out"]) for r in rows] or [0])
    rate = f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"
    vitems = []
    for i, r in enumerate(rows):
        if not r.get("file"):
            continue
        p = (out_dir / r["file"]).resolve().as_uri()
        is_img = r["kind"] == "image"
        src_len = fr(r["source_out"]) if not is_img else fr(r["tl_out"] - r["tl_in"])
        pre = max(0, int(r.get("pre_pad") or 0))  # hát nhép dịch hình chậm lại N khung: clip vào muộn N khung
        start, end = fr(r["tl_in"]) + pre, fr(r["tl_out"])
        vitems.append(f"""
        <clipitem id="clip-{i}">
          <name>{escape(r['file'])}</name>
          <duration>{max(src_len, fr(r['source_out']))}</duration>{rate}
          <start>{start}</start><end>{end}</end>
          <in>{0 if is_img else fr(r['source_in'])}</in><out>{end - start if is_img else fr(r['source_in']) + end - start}</out>
          <file id="file-{i}"><name>{escape(r['file'])}</name><pathurl>{escape(p)}</pathurl>{rate}
            <media><video><samplecharacteristics><width>1920</width><height>1080</height></samplecharacteristics></video></media>
          </file>
        </clipitem>""")
    aitem = ""
    if audio_path:
        an = f"00_nhac_goc{audio_path.suffix.lower()}"
        ap = (out_dir / an).resolve().as_uri()
        aitem = f"""
      <audio><track>
        <clipitem id="audio-0"><name>{escape(an)}</name><duration>{total}</duration>{rate}
          <start>0</start><end>{total}</end><in>0</in><out>{total}</out>
          <file id="file-audio"><name>{escape(an)}</name><pathurl>{escape(ap)}</pathurl>{rate}
            <media><audio><channelcount>2</channelcount></audio></media></file>
        </clipitem>
      </track></audio>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="5">
  <sequence id="seq-1">
    <name>{escape(title or 'BOKIN MV')}</name>
    <duration>{total}</duration>{rate}
    <media>
      <video>
        <format><samplecharacteristics><width>1920</width><height>1080</height>{rate}</samplecharacteristics></format>
        <track>{''.join(vitems)}
        </track>
      </video>{aitem}
    </media>
  </sequence>
</xmeml>
"""
