"""Đo lường sản xuất (1.4 Đợt 3).

- Thời gian: giờ làm thật của người (phiên thao tác trong nhật ký) / giờ máy (tác vụ chạy) / thời gian CHỜ duyệt
  (clip nộp -> duyệt hoặc trả sửa) và thời gian nhân viên làm clip (giao -> nộp, tính theo lịch).
- Lượt: số lượt tạo ảnh trên mỗi cảnh đã duyệt; tỷ lệ trả sửa clip + lý do; cảnh phải làm lại sau khi giao.
- Chi phí: ba nhóm TÁCH RIÊNG — tiền API trong app (ước tính theo đơn giá), credit công cụ ngoài (ghi theo LÔ nộp:
  công cụ, số take, credit / tiền), và phần CHƯA GHI (take nộp về chưa thuộc lô nào). Credit chỉ quy ra tiền khi có
  đơn giá (nhập ở lô hoặc [pricing.credit_unit_price]). Lô ghi lại (nhập lại cùng tệp / cùng mã hóa đơn) không cộng hai lần.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from datetime import datetime

from .config import get_settings
from .db import get_db, new_id, now


def _S():
    from . import service
    return service


def _ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _hours(a: str | None, b: str | None) -> float | None:
    x, y = _ts(a), _ts(b)
    if not x or not y:
        return None
    if (x.tzinfo is None) != (y.tzinfo is None):
        x, y = x.replace(tzinfo=None), y.replace(tzinfo=None)
    return max(0.0, (y - x).total_seconds() / 3600)


def _stats(vals: list[float]) -> dict:
    v = sorted(x for x in vals if x is not None)
    if not v:
        return {"so": 0, "tb": None, "trung_vi": None, "max": None, "tong": 0.0}
    return {"so": len(v), "tb": round(sum(v) / len(v), 2), "trung_vi": round(v[len(v) // 2], 2), "max": round(v[-1], 2),
            "tong": round(sum(v), 2)}


# ------------------------------------------------------------------ chi phí theo lô

def unit_price(tool: str | None) -> float | None:
    v = get_settings().get("pricing", "credit_unit_price", tool or "")
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _file_hash(path: str) -> str:
    from . import storage
    h = hashlib.sha1()
    with open(storage.abs_path(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def batch_key(pid: str, tool: str, clip_ids: list[str], invoice: str | None = None) -> str:
    """Khóa lô: mã hóa đơn / mã lô do người nhập (nếu có), không thì băm NỘI DUNG các tệp clip của lô + công cụ —
    nhập lại cùng tệp (bản ghi clip mới) vẫn ra cùng khóa nên không bị cộng hai lần."""
    if invoice and invoice.strip():
        return f"{pid}:{tool}:hd:{invoice.strip().lower()}"
    db = get_db()
    hashes = []
    for cid in clip_ids:
        c = db.get("clips", cid)
        if c and c["project_id"] == pid:
            hashes.append(_file_hash(c["path"]))
    if not hashes:
        raise _S().BadRequest("Lô không có clip nào của dự án này — nhập mã hóa đơn / mã lô nếu ghi chi phí không kèm clip")
    return f"{pid}:{tool}:" + hashlib.sha1("|".join(sorted(hashes)).encode()).hexdigest()[:20]


def add_cost_entry(pid: str, body: dict, user: dict | None) -> dict:
    """Ghi chi phí một lô nộp: công cụ, số take, credit và/hoặc tiền. Lô đã ghi -> trả về bản cũ, duplicate=True."""
    S = _S()
    from . import flow_pack
    S.get_project(pid)
    tool = body.get("tool") or ""
    flow_pack.tool_info(tool)
    clip_ids = [c for c in body.get("clip_ids") or [] if c]
    key = batch_key(pid, tool, clip_ids, body.get("invoice"))
    db = get_db()
    with db.lock:
        old = db.one("cost_entries", "batch_key=?", (key,))
        if old:
            return {**old, "duplicate": True}
        credits = body.get("credits")
        amount = body.get("amount")
        takes = int(body.get("takes") or len(clip_ids) or 0)
        price = body.get("unit_price")
        try:
            price = float(price) if price not in (None, "") else None
        except (TypeError, ValueError):
            price = None
        rec = {"id": new_id("cp"), "project_id": pid, "batch_key": key, "tool": tool, "takes": takes,
               "credits": float(credits) if credits not in (None, "") else None,
               "amount": float(amount) if amount not in (None, "") else None,
               "currency": body.get("currency") or get_settings().get("pricing", "currency") or "USD",
               "unit_price": price, "invoice": (body.get("invoice") or "").strip() or None,
               "clip_ids": clip_ids, "note": (body.get("note") or "").strip()[:500],
               "created_by": (user or {}).get("display_name") or "khách", "created_at": now()}
        if rec["credits"] is None and rec["amount"] is None:
            raise S.BadRequest("Nhập số credit hoặc số tiền của lô (không biết thì để lô ở mục 'chưa ghi chi phí')")
        db.insert("cost_entries", rec)
    S.touch(pid)
    return {**db.get("cost_entries", rec["id"]), "duplicate": False}


def cost_entries(pid: str) -> list[dict]:
    return get_db().all("cost_entries", "project_id=?", (pid,), order="created_at")


def delete_cost_entry(eid: str) -> str:
    db = get_db()
    e = db.get("cost_entries", eid)
    if not e:
        raise _S().NotFound("Không thấy lô chi phí")
    db.delete("cost_entries", eid)
    _S().touch(e["project_id"])
    return e["project_id"]


# ------------------------------------------------------------------ báo cáo

def project_ops(pid: str, idle_minutes: float = 15.0) -> dict:
    S = _S()
    from . import metrics
    db = get_db()
    p = S.get_project(pid)
    scenes = S.alive_scenes(pid)
    images = db.all("images", "project_id=?", (pid,))
    clips = db.all("clips", "project_id=?", (pid,))
    jobs = db.all("jobs", "project_id=?", (pid,))
    rounds = db.all("assignments", "project_id=?", (pid,), order="scene_id, round")
    entries = cost_entries(pid)
    dur = (p.get("audio") or {}).get("duration") or (scenes[-1]["end"] if scenes else 0)
    minutes = dur / 60 if dur else 0

    # --- thời gian
    pilot = metrics.pilot_report(pid, idle_minutes)
    machine = defaultdict(float)
    for j in jobs:
        h = _hours(j.get("claimed_at") or j["created_at"], j.get("finished_at"))
        if h is not None:
            machine[j["kind"]] += h
    make = [_hours(r["created_at"], r.get("submitted_at")) for r in rounds if r.get("submitted_at")]
    wait = [_hours(r.get("submitted_at"), r.get("reviewed_at")) for r in rounds if r.get("submitted_at") and r.get("reviewed_at")]
    pending = [r for r in rounds if r["status"] == "nop"]
    waiting_now = [_hours(r.get("submitted_at"), now()) for r in pending]

    # --- lượt
    approved = [s for s in scenes if s.get("approved_image_id")]
    gen_imgs = [i for i in images if i["source"] in ("ai", "sketch", "upload") and i.get("scene_id")]
    per_scene = Counter(i["scene_id"] for i in gen_imgs)
    submitted = [r for r in rounds if r.get("submitted_at")]
    returned = [r for r in rounds if r["status"] == "tra"]
    reasons = Counter(r.get("return_reason") or "khac" for r in returned)
    from .assignments import RETURN_REASONS
    by_scene_rounds: dict[str, list[dict]] = defaultdict(list)
    for r in rounds:
        by_scene_rounds[r["scene_id"]].append(r)
    redo = []
    alive = {s["id"]: s for s in scenes}
    for sid, rs in by_scene_rounds.items():
        srcs = {((r.get("source") or {}).get("image_id"), (r.get("source") or {}).get("frame_start"),
                 (r.get("source") or {}).get("frame_end")) for r in rs}
        s = alive.get(sid)
        late = any(h.get("action") == "nop" and h.get("source_changes") for r in rs for h in (r.get("history") or []))
        if len(srcs) > 1 or late or s is None:
            redo.append({"scene_id": sid, "rounds": len(rs), "ly_do": "cảnh đã xóa" if s is None else
                         ("ảnh / điểm cắt đổi giữa các lượt" if len(srcs) > 1 else "clip nộp khi nguồn đã đổi")})

    # --- chi phí: 3 nhóm tách riêng
    b = S.budget_status(pid)
    in_batch = {cid for e in entries for cid in (e.get("clip_ids") or [])}
    external = [c for c in clips if (c.get("params") or {}).get("made_with") or (c.get("params") or {}).get("flow_take")]
    unrecorded = [c for c in external if c["id"] not in in_batch]
    from . import flow_pack
    round_of = {r["clip_id"]: r for r in rounds if r.get("clip_id")}
    num = {s["id"]: i + 1 for i, s in enumerate(scenes)}

    def _clip_row(c: dict) -> dict:
        pr = c.get("params") or {}
        r = round_of.get(c["id"])
        tool = (r or {}).get("tool") or (pr.get("lipsync_take") or {}).get("tool") or pr.get("made_with") or None
        if tool not in flow_pack.TOOLS:
            tool = next((k for k, v in flow_pack.TOOLS.items() if v[0] == tool), None)
        return {"clip_id": c["id"], "scene_id": c["scene_id"], "scene_number": num.get(c["scene_id"]),
                "code": (pr.get("flow_take") or {}).get("code") or (r or {}).get("code"),
                "file_name": (pr.get("flow_take") or {}).get("file_name"), "tool": tool, "created_at": c["created_at"]}
    by_tool: dict[str, dict] = {}
    converted = 0.0
    for e in entries:
        t = by_tool.setdefault(e["tool"], {"tool": e["tool"], "lo": 0, "take": 0, "credit": 0.0, "tien": 0.0,
                                           "credit_chua_quy_doi": 0.0, "don_gia": unit_price(e["tool"])})
        t["lo"] += 1
        t["take"] += int(e.get("takes") or 0)
        if e.get("credits") is not None:
            t["credit"] += float(e["credits"])
            price = e.get("unit_price") or unit_price(e["tool"])
            if e.get("amount") is None:
                if price:
                    converted += float(e["credits"]) * price
                else:
                    t["credit_chua_quy_doi"] += float(e["credits"])
        if e.get("amount") is not None:
            t["tien"] += float(e["amount"])
    money_ext = sum(t["tien"] for t in by_tool.values())
    unconverted = {k: round(v["credit_chua_quy_doi"], 2) for k, v in by_tool.items() if v["credit_chua_quy_doi"]}
    cur = b["currency"]
    api_money = b["spent"]
    known_money = api_money + money_ext + converted
    include = ["tiền API trong app (ước tính theo đơn giá cấu hình, gồm lượt lỗi)"]
    if money_ext:
        include.append("tiền công cụ ngoài đã ghi theo lô")
    if converted:
        include.append("credit công cụ ngoài đã quy đổi theo đơn giá")
    clip_on = bool(get_settings().get("app", "clip_workflow", default=False))
    exclude = ["giờ công người dựng / nhân viên",
               "thuê bao tháng của công cụ (nếu không ghi vào lô)" if clip_on else "thuê bao tháng của công cụ"]
    if unconverted:
        exclude.append("credit chưa có đơn giá: " + ", ".join(f"{k} {v:g}" for k, v in unconverted.items()))
    if not clip_on:  # 1.5: app chỉ lên ý tưởng + tạo ảnh — phần làm clip / dựng diễn ra ngoài app
        exclude.append("chi phí làm chuyển động và dựng MV ngoài app (app không theo dõi)")
    elif unrecorded:
        exclude.append(f"{len(unrecorded)} clip làm ngoài chưa ghi chi phí")
    if b["flow"]["credits_used"] and "flow" not in by_tool:
        exclude.append(f"credit Google Flow ước tính {b['flow']['credits_used']:g} theo số lượt (chưa ghi lô Flow nào)")
    return {
        "project_id": pid, "ten": p["name"], "thoi_luong_giay": round(dur, 2), "so_canh": len(scenes),
        "thoi_gian": {
            "gio_lam_that": round(pilot["thoi_gian_nguoi_dung_phut"] / 60, 2), "theo_nguoi_phut": pilot["theo_nguoi"],
            "so_phien": pilot["so_phien_thao_tac"],
            "gio_may": round(sum(machine.values()), 3), "gio_may_theo_loai": {k: round(v, 3) for k, v in machine.items()},
            "lam_clip_gio": _stats(make), "cho_duyet_gio": _stats(wait),
            "dang_cho_duyet": {"so": len(pending), "lau_nhat_gio": round(max([w for w in waiting_now if w is not None] or [0]), 2)},
            "ghi_chu": "Giờ làm thật = cộng khoảng giữa các thao tác có ghi nhật ký (nghỉ quá "
                       f"{idle_minutes:.0f} phút là phiên mới; chỉ xem/nghe không được tính). Giờ máy = thời gian tác vụ chạy "
                       "(xếp hàng không tính). Làm clip = giao -> nộp (theo lịch, gồm cả giờ nghỉ). Chờ duyệt = nộp -> duyệt / trả sửa.",
        },
        "luot": {
            "anh_tao": len(gen_imgs), "canh_da_duyet_anh": len(approved),
            "anh_moi_canh_duyet": round(len(gen_imgs) / len(approved), 2) if approved else None,
            "canh_duyet_ngay_anh_dau": sum(1 for s in approved if per_scene.get(s["id"], 0) <= 1),
            "luot_giao": len(rounds), "clip_nop": len(submitted), "clip_tra_sua": len(returned),
            "ty_le_tra_sua": round(len(returned) / len(submitted), 3) if submitted else None,
            "ly_do_tra_sua": [{"ma": k, "ly_do": RETURN_REASONS.get(k, k), "so": v} for k, v in reasons.most_common()],
            "canh_lam_lai_sau_giao": redo,
        },
        "chi_phi": {
            "tien_api": {"so_tien": api_money, "don_vi": cur, "da_xac_minh": b["spent_verified"], "co_so": "ước tính theo đơn giá"},
            "cong_cu_ngoai": {"theo_cong_cu": sorted(by_tool.values(), key=lambda t: t["tool"]), "tien": round(money_ext, 4),
                              "quy_doi_tu_credit": round(converted, 4), "credit_chua_quy_doi": unconverted},
            "credit_flow_uoc_tinh": b["flow"]["credits_used"],
            "chua_ghi": {"clip": len(unrecorded), "clip_ids": [c["id"] for c in unrecorded][:200],
                         "items": [_clip_row(c) for c in unrecorded][:200]},
            "cong_cu": {k: v[1] for k, v in flow_pack.TOOLS.items() if v[2]},
            "moi_phut_mv": {"so_tien": round(known_money / minutes, 4) if minutes else None, "don_vi": cur,
                            "bao_gom": include, "khong_gom": exclude},
            "lo": entries,
        },
    }
