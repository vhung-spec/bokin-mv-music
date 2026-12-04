"""Việc đang chờ theo vai trò (1.4): trang chủ mở thẳng vào việc của người dựng / người duyệt / người làm clip."""
from __future__ import annotations

from .db import get_db


def D():
    return get_db()


def _item(p: dict, kind: str, title: str, href: str, count: int = 0, detail: str = "", prio: int = 5, who: str = "dung") -> dict:
    return {"project_id": p["id"], "project_name": p["name"], "kind": kind, "title": title, "detail": detail,
            "count": count, "href": f"#/p/{p['id']}/{href}", "priority": prio, "for": who, "updated_at": p["updated_at"]}


def project_items(p: dict, user: dict | None) -> list[dict]:
    from . import review, service
    pid = p["id"]
    scenes = service.alive_scenes(pid)
    if not scenes:
        return [_item(p, "bat_dau", "Chưa chia cảnh", "bai-hat" if not p.get("audio") else "kich-ban/canh", prio=8)]
    out: list[dict] = []
    role = (user or {}).get("role")
    me = (user or {}).get("id")
    editor = role in (None, "admin", "editor")
    reviewer = role in (None, "admin", "reviewer")
    rv = review.review_status(pid, p, scenes)
    fixes = review.open_fixes(pid)
    imgs = D().all("images", "project_id=?", (pid,))
    has_img = {im["scene_id"] for im in imgs}
    unapproved = [s for s in scenes if s["id"] in has_img and not s.get("approved_image_id")]
    no_img = [s for s in scenes if s["id"] not in has_img]
    if editor and fixes:
        first = fixes[0]
        out.append(_item(p, "can_sua", f"{len(fixes)} ghi chú cần sửa", "duyet/ghi-chu", len(fixes),
                         f"Đầu tiên: {first['text'][:60]}", prio=1))
    if rv["scenes"] and rv["state"] in ("da_duyet_co_thay_doi", "can_sua"):
        n = len(rv["scenes"])
        if reviewer:
            out.append(_item(p, "duyet_lai", f"{n} cảnh cần duyệt lại", "duyet/thay-doi", n,
                             "Ảnh / điểm cắt đổi sau lần duyệt toàn bài", prio=2, who="duyet"))
    if editor and unapproved:
        out.append(_item(p, "duyet_anh", f"{len(unapproved)} cảnh chờ duyệt ảnh", "duyet", len(unapproved), prio=3))
    if editor and no_img:
        out.append(_item(p, "tao_anh", f"{len(no_img)} cảnh chưa có ảnh", "duyet", len(no_img), prio=4))
    if reviewer and not unapproved and not no_img and rv["state"] == "chua_duyet":
        out.append(_item(p, "duyet_toan_bai", "Chờ duyệt toàn bài", "duyet/ca-bai", len(scenes),
                         "Đủ ảnh duyệt — nghe cả bài rồi chốt", prio=2, who="duyet"))
    if role == "reviewer" and me:
        mine = [c for c in fixes if c.get("user_id") == me]
        if mine:
            out.append(_item(p, "cho_sua", f"{len(mine)} ghi chú của bạn đang chờ sửa", "duyet/ghi-chu", len(mine),
                             prio=6, who="duyet"))
    if not service.clip_workflow():  # 1.5: app dừng ở ảnh đã duyệt -> việc tiếp theo là tải gói bàn giao
        if editor and rv["state"] == "da_duyet" and not unapproved and not no_img:
            out.append(_item(p, "ban_giao", "Đã duyệt toàn bài — tải gói bàn giao", "ban-giao", len(scenes),
                             "Ảnh + prompt + nhạc từng cảnh, bộ Premiere ảnh tĩnh", prio=5))
        return out
    try:
        from . import assignments
        out.extend(assignments.inbox_items(p, scenes, user))
    except ImportError:
        pass
    if editor and rv["state"] == "da_duyet":
        temp = [s for s in scenes if s.get("approved_image_id") and not s.get("approved_clip_id")
                and not (s["data"] or {}).get("hold_still")]
        if temp and not any(i["kind"].startswith("giao") for i in out):
            out.append(_item(p, "cho_clip", f"{len(temp)} cảnh chờ clip", "giao-viec", len(temp), prio=5))
    return out


def inbox(user: dict | None) -> dict:
    items: list[dict] = []
    for p in D().all("projects", "archived=0", order="updated_at DESC LIMIT 30"):
        try:
            items.extend(project_items(p, user))
        except Exception as e:  # noqa: BLE001 — một dự án lỗi không làm hỏng trang chủ
            items.append(_item(p, "loi", "Không đọc được trạng thái dự án", "bai-hat", detail=str(e)[:120], prio=9))
    items.sort(key=lambda x: x["updated_at"], reverse=True)
    items.sort(key=lambda x: x["priority"])  # ổn định: cùng mức ưu tiên thì dự án sửa gần nhất lên trước
    return {"role": (user or {}).get("role"), "items": items}
