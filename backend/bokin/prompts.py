"""Prompt cho dịch vụ viết kịch bản + bộ dựng prompt ảnh/chuyển động.

Các schema JSON dùng chung cho mọi model ngôn ngữ (Claude, OpenAI-compatible,
LLM cục bộ). Nội dung gợi ý viết bằng tiếng Việt; riêng `image_prompt` viết tiếng
Anh vì đa số model ảnh hiểu tiếng Anh tốt nhất.
"""
from __future__ import annotations

import json


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


S = {"type": "string"}
SA = {"type": "array", "items": {"type": "string"}}

STORY_SCHEMA = _obj({"options": {"type": "array", "items": _obj({
    "title": S, "angle": S, "protagonist": S, "point_of_view": S, "opening": S, "development": S, "ending": S,
    "key_images": SA, "motif": S})}})

BIBLE_SCHEMA = _obj({
    "characters": {"type": "array", "items": _obj({"key": S, "name": S, "role": S, "age": S, "face": S, "hair": S,
                                                  "costume": S, "notes": S})},
    "locations": {"type": "array", "items": _obj({"key": S, "name": S, "description": S, "details": S})},
    "props": {"type": "array", "items": _obj({"key": S, "name": S, "description": S})},
    "era": S, "region": S, "palette": S, "lighting": S, "camera_style": S, "consistency_rules": SA})

SCENE_OPTION = _obj({"title": S, "purpose": S, "characters": S, "location": S, "action": S, "shot_size": S,
                     "link_prev": S, "lyric_link": S, "link_next": S, "mood": S, "image_prompt": S,
                     "motion_subject": S, "motion_environment": S, "motion_camera": S})
# 1.4: diễn biến cảm xúc theo đoạn — chốt TRƯỚC khi gợi ý phương án cảnh
ARC_SCHEMA = _obj({"items": {"type": "array", "items": _obj({"section": S, "cam_xuc": S, "cuong_do": {"type": "integer"},
                                                              "hinh_anh": S})}})


def arc_prompt(brief: dict, story: dict, sections: list[dict]) -> str:
    rows = "\n".join(json.dumps({"section": s["label"], "thoi_gian": f"{s['start']:.0f}s-{s['end']:.0f}s",
                                 "co_loi": s.get("sung"), "loi": (s.get("lyrics") or "")[:220]}, ensure_ascii=False)
                     for s in sections)
    return (
        f"{brief_text(brief)}\n\nCách kể đã chốt:\n{json.dumps(story, ensure_ascii=False)}\n\n"
        f"Các đoạn của bài (theo thứ tự):\n{rows}\n\n"
        "Hãy lập DIỄN BIẾN CẢM XÚC của MV theo từng đoạn, trước khi nghĩ cảnh: cam_xuc (cảm xúc chủ đạo của đoạn, "
        "tối đa 12 từ, cụ thể như 'day dứt khi nhìn chiếc ghế trống'), cuong_do (1 = lắng nhất, 5 = cao trào), "
        "hinh_anh (hình ảnh / ánh sáng / nhịp máy chủ đạo, tối đa 14 từ). Mạch phải có lên xuống rõ, điệp khúc sau "
        "mạnh hơn điệp khúc trước, kết có điểm lắng. Giữ đúng tên đoạn và thứ tự. Trả về JSON {\"items\": [...]}.")
SCENES_SCHEMA = _obj({"scenes": {"type": "array", "items": _obj({"scene_id": S, "options": {"type": "array",
                                                                                            "items": SCENE_OPTION}})}})
PROMPT_SCHEMA = _obj({"image_prompt": S})
# 1.4: dịch trọn chỉ dẫn chuyển động sang tiếng Anh cho công cụ làm clip (lời hát tiếng Việt để trường riêng)
TRANSLATE_SCHEMA = _obj({"items": {"type": "array", "items": _obj({"scene_id": S, "subject": S, "environment": S,
                                                                    "camera": S, "action": S, "keep": S})}})


def translate_prompt(items: list[dict]) -> str:
    rows = "\n".join(json.dumps(i, ensure_ascii=False) for i in items)
    return (
        "Translate these Vietnamese motion instructions for an image-to-video tool into clear, concise ENGLISH. "
        "Translate EVERYTHING into English — no Vietnamese words may remain (proper names may stay, but describe "
        "Vietnamese garments in English, e.g. 'ao ba ba (loose Southern Vietnamese blouse)'). Keep the meaning exactly; "
        "do not add new actions. Fields: subject (what the subject does), environment (wind, smoke, water…), camera "
        "(static, slow push-in…), action (what happens in the shot), keep (details that must not change). "
        "Empty input field -> empty output field. Song lyrics are NOT included and must not be invented.\n"
        "Return JSON {items:[{scene_id, subject, environment, camera, action, keep}]} in the same order.\n"
        f"INPUT (one JSON object per line):\n{rows}")

SYSTEM_VI = (
    "Bạn là đạo diễn MV nhạc Việt giàu kinh nghiệm của BOKIN Media. Bạn viết gợi ý bằng tiếng Việt có dấu, "
    "ngắn gọn, cụ thể, quay được thành hình. Luôn ưu tiên HÀNH ĐỘNG NHÌN THẤY ĐƯỢC thay vì mô tả cảm xúc "
    "trừu tượng. Ví dụ: thay vì 'người mẹ rất nhớ con', hãy viết 'mẹ đặt hai chiếc bát lên bàn, nhìn chiếc ghế "
    "trống rồi cất một chiếc'. Chi tiết Việt Nam (kiến trúc, trang phục, đạo cụ, phương tiện, cây cối, món ăn) "
    "phải đúng vùng miền, thời kỳ và thể loại được chọn, và không được tự đổi giữa các cảnh. Chỉ trả về JSON hợp lệ "
    "đúng cấu trúc được yêu cầu, không thêm lời giải thích."
)


def _mv_type(b: dict) -> str:
    """1.5: app không hát nhép (mặc định) -> dự án cũ "Một ca sĩ hát nhép" gửi cho model là "Một ca sĩ"."""
    t = b.get("mv_type", "Kể chuyện")
    if t == "Một ca sĩ hát nhép":
        from .config import get_settings
        if not get_settings().get("app", "clip_workflow", default=False):
            return "Một ca sĩ"
    return t


def brief_text(brief: dict, lyrics_lines: list[dict] | None = None) -> str:
    b = brief or {}
    parts = [
        f"Tên bài: {b.get('title') or b.get('name') or ''}",
        f"Ý tưởng: {b.get('idea', '')}",
        f"Thể loại nhạc: {b.get('genre', '')}",
        f"Loại MV: {_mv_type(b)}",
        f"Bối cảnh: {b.get('setting', '')}",
        f"Vùng miền: {b.get('region', '')}",
        f"Thời kỳ: {b.get('era', '')}",
        f"Phong cách hình ảnh: {b.get('visual_style', '')}",
    ]
    if b.get("notes"):
        parts.append(f"Ghi chú thêm: {b['notes']}")
    if lyrics_lines:
        parts.append("Lời bài hát:\n" + "\n".join(
            (f"[{l['section']}] " if l.get("section") else "") + l["text"] for l in lyrics_lines))
    return "\n".join(parts)


def story_prompt(brief: dict, lines: list[dict], n: int = 3, feedback: str = "") -> str:
    return (
        f"{brief_text(brief, lines)}\n\n"
        f"Hãy đề xuất {n} CÁCH KỂ thật sự khác nhau cho toàn MV (khác về nhân vật chính hoặc điểm nhìn hoặc cấu trúc "
        "thời gian). Ví dụ với bài về người con xa quê: kể qua người mẹ ở nhà; kể theo hành trình của người con; "
        "xen kẽ hiện tại với ký ức tuổi thơ.\n"
        "Mỗi cách kể gồm: title (tên ngắn), angle (kiểu kể), protagonist (nhân vật chính), point_of_view (điểm nhìn), "
        "opening (mở đầu), development (diễn biến), ending (kết thúc), key_images (3-5 hình ảnh then chốt quay được), "
        "motif (một chi tiết/đạo cụ lặp lại xuyên MV, ví dụ chiếc bát thứ hai được cất đi ở đầu và đặt lại ở cuối). "
        "Mỗi trường tối đa 40 từ."
        + (f"\nYêu cầu thêm của người dựng: {feedback}" if feedback else "")
        + "\nTrả về JSON: {\"options\": [...]}."
    )


def bible_prompt(brief: dict, story: dict, lines: list[dict]) -> str:
    return (
        f"{brief_text(brief, lines)}\n\nCách kể đã chốt:\n{json.dumps(story, ensure_ascii=False, indent=1)}\n\n"
        "Hãy lập HỒ SƠ HÌNH ẢNH CHUNG cho MV để mọi cảnh nhất quán: characters (key ngắn không dấu như 'me', "
        "'con_trai'; name; role; age; face (gương mặt cụ thể); hair; costume (trang phục cụ thể, đúng vùng miền và "
        "thời kỳ, ví dụ áo bà ba nâu, quần đen); notes), locations (key, name, description, details: kiến trúc, vật "
        "liệu, cây cối đúng vùng), props (key, name, description), era, region, palette (bảng màu), lighting, "
        "camera_style, consistency_rules (các quy tắc không được đổi giữa các cảnh). Mỗi trường tối đa 20 từ. Trả về JSON."
    )


def scenes_prompt(brief: dict, story: dict, bible: dict, segments: list[dict], n: int = 3, feedback: str = "",
                  all_segments: list[dict] | None = None) -> str:
    seg_lines = []
    for s in segments:
        seg_lines.append(json.dumps({"scene_id": s["scene_id"], "thoi_gian": f"{s['start']:.1f}s-{s['end']:.1f}s",
                                     "doan_nhac": s.get("label", ""), "loi": s.get("lyrics", ""),
                                     "hien_tai": s.get("current", ""),
                                     **({"section": s["section"]} if brief.get("_mode") == "singer" else {})},
                                    ensure_ascii=False))
    outline = ""
    if all_segments and len(all_segments) > len(segments):
        outline = "Toàn bộ trình tự cảnh của MV (để giữ mạch nối):\n" + "\n".join(
            f"- {s['scene_id']} ({s.get('label', '')}, {s['start']:.0f}s): {s.get('current') or s.get('lyrics', '')}"
            for s in all_segments) + "\n\n"
    singer = ""
    if brief.get("_mode") == "singer" and not brief.get("_lipsync", True):
        # 1.5: không hát nhép -> cảnh hát là cảnh biểu diễn, không buộc thấy rõ miệng / khẩu hình
        singer = (
            f"CHẾ ĐỘ MỘT CA SĨ: nhân vật chính là ca sĩ ({brief.get('_singer', 'ca sĩ')}, mã ca_si), CÙNG MỘT NGƯỜI "
            "ở mọi cảnh theo ảnh tham chiếu đã khóa. Đoạn có 'section': 'hat' là cảnh BIỂU DIỄN: ca sĩ hát, cảm xúc theo "
            "lời; đổi góc máy / cỡ cảnh / bối cảnh giữa các cảnh để không đơn điệu (cận mặt, trung cảnh, toàn cảnh, nhìn "
            "nghiêng, bóng lưng đều được); image_prompt ghi rõ 'the lead singer'. Đoạn 'section': 'dao' (nhạc dạo) là ca "
            "sĩ KHÔNG hát (nhìn xa, bước chậm, chạm tay vào vật) hoặc cảnh minh họa không người.\n\n")
    elif brief.get("_mode") == "singer":
        singer = (
            f"CHẾ ĐỘ MỘT CA SĨ HÁT NHÉP: nhân vật chính là ca sĩ ({brief.get('_singer', 'ca sĩ')}, mã ca_si), CÙNG MỘT NGƯỜI "
            "ở mọi cảnh theo ảnh tham chiếu đã khóa. Đoạn có 'section': 'hat' là cảnh BIỂU DIỄN HÁT: ca sĩ hát nhìn gần "
            "về phía máy, THẤY RÕ MIỆNG (cận cảnh hoặc trung cận, mặt không bị che, không quay lưng, không quá nghiêng), "
            "đổi góc máy / cỡ cảnh / bối cảnh giữa các cảnh để không đơn điệu; image_prompt ghi rõ 'the lead singer, "
            "mouth clearly visible, singing'. Đoạn 'section': 'dao' (nhạc dạo) là ca sĩ KHÔNG hát (nhìn xa, bước chậm, "
            "chạm tay vào vật) hoặc cảnh minh họa không người. motion_subject của cảnh hát: 'ca sĩ hát theo lời, khẩu "
            "hình rõ'; của cảnh dạo: không hát.\n\n")
    return (
        f"{brief_text(brief)}\n\n{singer}Cách kể đã chốt:\n{json.dumps(story, ensure_ascii=False)}\n\n"
        f"Hồ sơ hình ảnh:\n{json.dumps(bible, ensure_ascii=False)}\n\n{outline}"
        f"Các đoạn nhạc cần gợi ý cảnh:\n" + "\n".join(seg_lines) + "\n\n"
        "Nếu cách kể có 'dien_bien_cam_xuc' thì mỗi phương án PHẢI phục vụ đúng cảm xúc + cường độ của đoạn chứa nó.\n"
        f"Với MỖI đoạn, đưa ra {n} phương án cảnh KHÁC NHAU RÕ (khác địa điểm, hoặc cỡ cảnh, hoặc hành động chính; không "
        "lặp góc máy / bối cảnh của cảnh liền trước). Mỗi phương án: title; purpose (mục đích của cảnh trong mạch cảm xúc, "
        "tối đa 14 từ); lyric_link (quan hệ với lời: minh họa trực tiếp / ẩn dụ / đối lập — kèm lý do ngắn); characters (dùng đúng tên trong hồ "
        "sơ); location (đúng địa điểm trong hồ sơ); action (hành động nhìn thấy được trong khung hình, 1-2 câu); "
        "shot_size (một trong: toàn cảnh, trung cảnh, cận cảnh, đặc tả); link_prev (nối với cảnh trước thế nào); "
        "link_next (gợi mở cho cảnh sau); mood; image_prompt (TIẾNG ANH, mô tả MỘT khung hình cụ thể: cỡ cảnh, "
        "nhân vật theo ngoại hình+trang phục trong hồ sơ, hành động, bối cảnh, ánh sáng, bảng màu; không dùng tên "
        "riêng); motion_subject (chủ thể chuyển động gì), motion_environment (môi trường: gió, khói, nước…), "
        "motion_camera (máy quay: cố định, đẩy chậm vào, lia trái…). Đoạn intro/nhạc dạo/outro không lời vẫn cần cảnh "
        "(phong cảnh, chi tiết, chuyển tiếp). Có thể lặp lại motif ở cảnh cuối.\n"
        "VIẾT NGẮN GỌN: action tối đa 30 từ; image_prompt tối đa 55 từ tiếng Anh; các trường khác tối đa 12 từ."
        + (f"\nYêu cầu thêm của người dựng: {feedback}" if feedback else "")
        + "\nTrả về JSON: {\"scenes\": [{\"scene_id\": ..., \"options\": [...]}]}."
    )


def rewrite_image_prompt(bible: dict, desc: dict, brief: dict) -> str:
    return (
        f"Hồ sơ hình ảnh: {json.dumps(bible, ensure_ascii=False)}\nPhong cách: {brief.get('visual_style', '')}\n"
        f"Cảnh (tiếng Việt): {json.dumps(desc, ensure_ascii=False)}\n\n"
        "Viết image_prompt TIẾNG ANH mô tả đúng MỘT khung hình 16:9 cho cảnh trên: cỡ cảnh, nhân vật (ngoại hình, "
        "tuổi, trang phục theo hồ sơ, không dùng tên riêng), hành động, bối cảnh Việt Nam đúng vùng miền/thời kỳ, "
        "ánh sáng, bảng màu, phong cách. Tối đa 90 từ. Trả về JSON {\"image_prompt\": \"...\"}."
    )


# ---------------------------------------------------------------- bộ dựng prompt không cần AI

SHOT_EN = {"toàn cảnh": "wide establishing shot", "trung cảnh": "medium shot", "cận cảnh": "close-up shot",
           "đặc tả": "extreme close-up detail shot"}


def compose_image_prompt(scene_desc: dict, bible: dict, brief: dict) -> str:
    """Ghép prompt ảnh từ mô tả cảnh + hồ sơ (dùng khi không có AI viết prompt).

    Nếu phương án đã có image_prompt tiếng Anh thì giữ nguyên, chỉ nối thêm phần
    nhất quán (trang phục, bảng màu, phong cách) lấy từ hồ sơ chung.
    """
    base = (scene_desc.get("image_prompt") or "").strip()
    shot = SHOT_EN.get((scene_desc.get("shot_size") or "").strip().lower(), "")
    chars = []
    names = (scene_desc.get("characters") or "").lower()
    toks = set(names.replace(",", " ").split())
    for c in (bible or {}).get("characters", []):
        if (c.get("name") and c["name"].lower() in names) or (c.get("key") and c["key"].lower() in toks):
            chars.append(f"{c.get('name')}: {c.get('age', '')}, {c.get('face', '')}, {c.get('hair', '')}, wearing {c.get('costume', '')}")
    loc = ""
    for l in (bible or {}).get("locations", []):
        loc_txt = (scene_desc.get("location") or "").lower()
        if (l.get("name") and l["name"].lower() in loc_txt) or (l.get("key") and l["key"].lower() == loc_txt.strip()):
            loc = f"{l.get('description', '')} {l.get('details', '')}"
    if not base:
        base = ", ".join(x for x in [shot, scene_desc.get("action", ""), scene_desc.get("location", "")] if x)
    tail = [
        ("Characters — " + "; ".join(chars)) if chars else "",
        ("Setting — " + loc) if loc else "",
        ", ".join(x for x in ["Vietnam", (f"{brief['region']} region" if (brief.get('region') or '').strip() else ""),
                              (bible.get('era') or brief.get('era') or '').strip()] if x),
        ("Palette — " + bible.get("palette", "")) if bible.get("palette") else "",
        ("Lighting — " + bible.get("lighting", "")) if bible.get("lighting") else "",
        brief.get("visual_style", ""),
        "cinematic 16:9 film still, natural skin texture, no text, no watermark",
    ]
    return ". ".join(t.strip() for t in [base] + tail if t and t.strip())


NEGATIVE_DEFAULT = ("text, subtitles, watermark, logo, duplicate person, twins, clone, extra fingers, deformed hands, "
                    "distorted face, blurry, "
                    "lowres, chinese architecture, japanese architecture, korean hanbok, kimono, western clothing anachronism")


def compose_motion_prompt(motion: dict, scene_desc: dict | None = None) -> str:
    parts = []
    if motion.get("subject"):
        parts.append(f"Chủ thể: {motion['subject']}")
    if motion.get("environment"):
        parts.append(f"Môi trường: {motion['environment']}")
    if motion.get("camera"):
        parts.append(f"Máy quay: {motion['camera']}")
    if not parts and scene_desc:
        parts.append(scene_desc.get("action", ""))
    return ". ".join(parts)
