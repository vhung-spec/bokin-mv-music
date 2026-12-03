"""Số liệu thí điểm (KPI) để quyết định dùng API hay GPU.

Theo dự án:
- thời gian từ lúc tạo dự án (ý tưởng) đến bản MV cuối đầu tiên
- tỷ lệ cảnh được duyệt ngay ảnh đầu tiên (ảnh duyệt là v1)
- số lượt tạo lại ảnh / clip (mọi lượt ngoài lượt đầu của mỗi cảnh)
- số giây video và số ảnh phải tạo cho MỖI PHÚT MV đã duyệt (gồm cả lượt hỏng/bỏ)
- chi phí ước tính (gồm cả lượt hỏng) và chi phí trên mỗi phút MV đã duyệt
- thời gian xử lý theo dịch vụ
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime

from .db import get_db


def _ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def project_metrics(pid: str) -> dict:
    db = get_db()
    p = db.get("projects", pid)
    if not p:
        raise KeyError(pid)
    scenes = db.all("scenes", "project_id=? AND deleted=0", (pid,), order="position")
    images = db.all("images", "project_id=?", (pid,))
    clips = db.all("clips", "project_id=?", (pid,))
    jobs = db.all("jobs", "project_id=?", (pid,))
    exports = db.all("exports", "project_id=?", (pid,), order="created_at")
    dur = (p.get("audio") or {}).get("duration") or (scenes[-1]["end"] if scenes else 0)
    minutes = dur / 60 if dur else 0
    approved_imgs = [db.get("images", s["approved_image_id"]) for s in scenes if s.get("approved_image_id")]
    approved_imgs = [i for i in approved_imgs if i]
    first_pass = sum(1 for i in approved_imgs if i["version"] == 1 and i["source"] != "copy")
    by_scene_img: dict[str, int] = defaultdict(int)
    for i in images:
        if i.get("scene_id") and i["source"] != "copy":
            by_scene_img[i["scene_id"]] += 1
    by_scene_clip: dict[str, int] = defaultdict(int)
    gen_seconds = 0.0
    for c in clips:
        by_scene_clip[c["scene_id"]] += 1
        gen_seconds += float((c.get("params") or {}).get("requested_duration") or c.get("duration") or 0)
    gen_images = sum(1 for i in images if i["source"] in ("ai", "sketch"))
    ai_images = sum(1 for i in images if i["source"] == "ai")
    cost = sum(float(j.get("cost_estimate") or 0) for j in jobs if j["status"] in ("succeeded", "failed", "unknown")
               or (j["status"] == "cancelled" and j.get("provider_job_id")))
    providers: dict[str, dict] = {}
    for j in jobs:
        key = f"{j['kind']}:{j.get('provider') or '-'}"
        d = providers.setdefault(key, {"kind": j["kind"], "provider": j.get("provider"), "so_lan": 0, "thanh_cong": 0,
                                        "loi": 0, "huy": 0, "chua_ro": 0, "chi_phi": 0.0, "giay_xu_ly": 0.0})
        d["so_lan"] += 1
        d["thanh_cong"] += j["status"] == "succeeded"
        d["loi"] += j["status"] == "failed"
        d["huy"] += j["status"] == "cancelled"
        d["chua_ro"] += j["status"] == "unknown"
        d["chi_phi"] += float(j.get("cost_estimate") or 0) if j["status"] != "cancelled" or j.get("provider_job_id") else 0
        a, b = _ts(j["created_at"]), _ts(j.get("finished_at"))
        if a and b:
            d["giay_xu_ly"] += (b - a).total_seconds()
    for d in providers.values():
        d["chi_phi"] = round(d["chi_phi"], 4)
        d["giay_xu_ly"] = round(d["giay_xu_ly"], 1)
        d["giay_tb_moi_lan"] = round(d["giay_xu_ly"] / d["so_lan"], 1) if d["so_lan"] else 0
    first_final = next((e for e in exports if e["kind"] == "final"), None)
    hours = None
    if first_final:
        a, b = _ts(p["created_at"]), _ts(first_final["created_at"])
        if a and b:
            hours = round((b - a).total_seconds() / 3600, 2)
    render = [((e.get("report") or {}).get("timing") or {}) for e in exports if e["kind"] in ("final", "draft")]
    n_sc = len(scenes) or 1
    return {
        "project_id": pid, "ten": p["name"], "tao_luc": p["created_at"],
        "thoi_luong_giay": round(dur, 3), "so_canh": len(scenes),
        "canh_da_duyet_anh": len(approved_imgs),
        "canh_da_chon_clip": sum(1 for s in scenes if s.get("approved_clip_id")),
        "ty_le_duyet_anh_dau": round(first_pass / len(approved_imgs), 3) if approved_imgs else None,
        "so_anh_da_tao": gen_images, "so_anh_ai": ai_images, "so_anh_tai_len": sum(1 for i in images if i["source"] == "upload"),
        "luot_tao_lai_anh": sum(max(0, n - 1) for n in by_scene_img.values()),
        "so_clip_da_tao": len(clips), "luot_tao_lai_clip": sum(max(0, n - 1) for n in by_scene_clip.values()),
        "giay_video_da_tao": round(gen_seconds, 1),
        "giay_video_moi_phut_mv": round(gen_seconds / minutes, 1) if minutes else None,
        "anh_moi_phut_mv": round(gen_images / minutes, 1) if minutes else None,
        "anh_tb_moi_canh": round(gen_images / n_sc, 2),
        "chi_phi_uoc_tinh": round(cost, 4),
        "chi_phi_moi_phut_mv": round(cost / minutes, 4) if minutes else None,
        "gio_tu_y_tuong_den_mv": hours,
        "so_ban_xuat": len(exports), "giay_dung_tong": round(sum(r.get("seconds_total", 0) for r in render), 1),
        "theo_dich_vu": sorted(providers.values(), key=lambda d: (d["kind"], d["provider"] or "")),
    }


def pilot_report(pid: str, idle_minutes: float = 15.0) -> dict:
    """Số liệu bài thí điểm để quyết định model và tỷ lệ cảnh giao cho API / Flow / GPU nội bộ.

    - lượt tạo (ảnh, video, hát nhép) gồm cả lượt lỗi;
    - giây video ĐÃ TRẢ PHÍ (tác vụ trả phí đã gửi đi) và giây AI THỰC DÙNG trong bản MV cuối;
    - tiền API (ước tính theo đơn giá) tách khỏi credit Flow (ước tính theo [pricing.flow_credits]);
    - thời gian người dựng: cộng các phiên thao tác trong nhật ký (nghỉ quá idle_minutes thì tính phiên mới).
    """
    from . import service as S
    db = get_db()
    p = db.get("projects", pid)
    if not p:
        raise KeyError(pid)
    jobs = db.all("jobs", "project_id=?", (pid,))
    sent = [j for j in jobs if not (j["status"] == "cancelled" and not j.get("provider_job_id"))]
    gen = {"anh": sum(1 for j in sent if j["kind"] == "image"),
           "video": sum(1 for j in sent if j["kind"] == "video" and not (j.get("request") or {}).get("lipsync")),
           "hat_nhep": sum(1 for j in sent if j["kind"] == "video" and (j.get("request") or {}).get("lipsync")),
           "loi": sum(1 for j in sent if j["status"] in ("failed", "unknown"))}
    paid_sec = sum(float((j.get("request") or {}).get("duration") or 0) for j in sent if j["kind"] == "video" and j["paid"])
    final = db.one("exports", "project_id=? AND kind='final' ORDER BY created_at DESC", (pid,))
    fps = int((p.get("settings") or {}).get("fps") or 24)
    ai_frames, lip_frames, lip_ai_frames, total_frames = 0, 0, 0, 0
    for e in (final.get("snapshot") or []) if final else []:
        total_frames += int(e.get("frames") or 0)
        if e.get("kind") == "clip" and e.get("clip_id"):
            c = db.get("clips", e["clip_id"])
            if not c:
                continue
            is_ai = c.get("source") == "ai"
            is_lip = bool((c.get("params") or {}).get("lipsync"))
            ai_frames += int(e["frames"]) if is_ai else 0
            lip_frames += int(e["frames"]) if is_lip else 0
            lip_ai_frames += int(e["frames"]) if is_ai and is_lip else 0
    flow_clips = [c for c in db.all("clips", "project_id=?", (pid,)) if c.get("provider") in S.FLOW_PROVIDERS]
    b = S.budget_status(pid)
    rows = db.all("audit", "project_id=?", (pid,), order="at") if _has_table("audit") else []
    sessions, total, by_user = 0, 0.0, {}
    last: dict[str, datetime] = {}
    for r in rows:
        t = _ts(r["at"])
        u = r.get("username") or "?"
        if not t:
            continue
        prev = last.get(u)
        if prev and (t - prev).total_seconds() <= idle_minutes * 60:
            gap = (t - prev).total_seconds()
            total += gap
            by_user[u] = by_user.get(u, 0.0) + gap
        else:
            sessions += 1
        last[u] = t
    return {"project_id": pid, "ten": p["name"], "luot_tao": gen,
            "giay_video_tra_phi": round(paid_sec, 1),
            "giay_ai_trong_ban_cuoi": round(ai_frames / fps, 2), "giay_hat_nhep_trong_ban_cuoi": round(lip_frames / fps, 2),
            "giay_hat_nhep_ai_trong_ban_cuoi": round(lip_ai_frames / fps, 2),
            "giay_ban_cuoi": round(total_frames / fps, 2), "ban_cuoi": final["id"] if final else None,
            "ty_le_ai_dung_tren_tra_phi": round((ai_frames / fps) / paid_sec, 3) if paid_sec else None,
            "tien_api": {"uoc_tinh": b["spent"], "da_xac_minh": b["spent_verified"], "don_vi": b["currency"]},
            "credit_flow": {"uoc_tinh": b["flow"]["credits_used"], "luot_video": len(flow_clips),
                            "luot_anh": b["flow"]["takes_image"]},
            "thoi_gian_nguoi_dung_phut": round(total / 60, 1), "so_phien_thao_tac": sessions,
            "theo_nguoi": {u: round(v / 60, 1) for u, v in by_user.items()},
            "ghi_chu": "Tiền API là ƯỚC TÍNH theo đơn giá cấu hình (gồm lượt lỗi), chưa đối chiếu hóa đơn; credit Flow ước tính "
                       "theo [pricing.flow_credits]. Thời gian người dựng chỉ tính khoảng giữa các thao tác ghi nhật ký "
                       f"(nghỉ > {idle_minutes:.0f} phút là phiên mới), không tính thời gian chỉ xem/nghe."}


def _has_table(name: str) -> bool:
    return bool(get_db().execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def monthly_plan() -> dict:
    """Dự toán tháng (cấu hình [budget]; chưa chốt thì 0). Tiền API và credit Flow tách riêng."""
    from .config import get_settings
    cfg = get_settings().get("budget") or {}
    month = datetime.now().strftime("%Y-%m")
    rep = cost_report(month)
    return {"thang": month, "tien_api_uoc_tinh": rep["tong"], "ngan_sach_usd": cfg.get("monthly_usd") or None,
            "ngan_sach_credit_flow": cfg.get("monthly_flow_credits") or None,
            "san_luong_mv_du_kien": cfg.get("planned_mv_per_month") or None,
            "cloud_credits_da_xac_minh": bool(cfg.get("cloud_credits_verified")),
            "ghi_chu": "Cloud developer credits chỉ tính vào ngân sách sau khi đã kiểm tra trên tài khoản billing "
                       "(đặt [budget] cloud_credits_verified = true)."}


def all_metrics() -> dict:
    db = get_db()
    rows = [project_metrics(p["id"]) for p in db.all("projects", "archived=0", order="created_at")]
    agg: dict[str, dict] = {}
    for r in rows:
        for d in r["theo_dich_vu"]:
            k = f"{d['kind']}:{d['provider']}"
            a = agg.setdefault(k, {"kind": d["kind"], "provider": d["provider"], "so_lan": 0, "thanh_cong": 0, "loi": 0,
                                   "chi_phi": 0.0, "giay_xu_ly": 0.0})
            for f in ("so_lan", "thanh_cong", "loi", "chi_phi", "giay_xu_ly"):
                a[f] += d[f]
    for a in agg.values():
        a["chi_phi"] = round(a["chi_phi"], 4)
        a["giay_xu_ly"] = round(a["giay_xu_ly"], 1)
        a["ty_le_loi"] = round(a["loi"] / a["so_lan"], 3) if a["so_lan"] else 0
    minutes = sum(r["thoi_luong_giay"] for r in rows if r["canh_da_chon_clip"] or r["so_ban_xuat"]) / 60
    cost = sum(r["chi_phi_uoc_tinh"] for r in rows)
    return {"du_an": rows, "theo_dich_vu": sorted(agg.values(), key=lambda d: (d["kind"], d["provider"] or "")),
            "tong": {"so_du_an": len(rows), "phut_mv": round(minutes, 2), "chi_phi": round(cost, 4),
                     "chi_phi_moi_phut_mv": round(cost / minutes, 4) if minutes else None}}


CSV_COLS = ["project_id", "ten", "thoi_luong_giay", "so_canh", "canh_da_duyet_anh", "canh_da_chon_clip",
            "ty_le_duyet_anh_dau", "so_anh_da_tao", "luot_tao_lai_anh", "so_clip_da_tao", "luot_tao_lai_clip",
            "giay_video_da_tao", "giay_video_moi_phut_mv", "anh_moi_phut_mv", "chi_phi_uoc_tinh", "chi_phi_moi_phut_mv",
            "gio_tu_y_tuong_den_mv", "so_ban_xuat", "giay_dung_tong"]


def metrics_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLS)
    for r in all_metrics()["du_an"]:
        w.writerow([r.get(c) for c in CSV_COLS])
    return "﻿" + buf.getvalue()


def cost_report(month: str | None = None) -> dict:
    """Chi phí ước tính theo tháng (YYYY-MM), theo dự án và dịch vụ, gồm cả lượt lỗi."""
    db = get_db()
    names = {p["id"]: p["name"] + (" (đã xóa)" if p.get("archived") else "") for p in db.all("projects")}
    rows: dict[tuple, dict] = {}
    for j in db.all("jobs", "1=1", (), order="created_at"):
        if month and not j["created_at"].startswith(month):
            continue
        if j["status"] == "cancelled" and not j.get("provider_job_id"):
            continue
        k = (j.get("project_id"), j["kind"], j.get("provider"))
        r = rows.setdefault(k, {"project_id": k[0], "ten": names.get(k[0], "?"), "kind": k[1], "provider": k[2],
                                "so_lan": 0, "loi": 0, "chi_phi": 0.0})
        r["so_lan"] += 1
        r["loi"] += j["status"] in ("failed", "unknown")
        r["chi_phi"] += float(j.get("cost_estimate") or 0)
    out = sorted(rows.values(), key=lambda r: (r["ten"], r["kind"]))
    for r in out:
        r["chi_phi"] = round(r["chi_phi"], 4)
    months = sorted({j["created_at"][:7] for j in db.all("jobs")}, reverse=True)
    return {"thang": month, "cac_thang": months, "dong": out, "tong": round(sum(r["chi_phi"] for r in out), 4)}


def cost_csv(month: str | None = None) -> str:
    rep = cost_report(month)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["thang", "project_id", "ten", "kind", "provider", "so_lan", "loi", "chi_phi"])
    for r in rep["dong"]:
        w.writerow([month or "tat_ca", r["project_id"], r["ten"], r["kind"], r["provider"], r["so_lan"], r["loi"], r["chi_phi"]])
    w.writerow([month or "tat_ca", "", "TỔNG", "", "", "", "", rep["tong"]])
    return "\ufeff" + buf.getvalue()
