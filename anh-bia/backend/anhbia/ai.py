"""Claude đề xuất ảnh bìa: xem ảnh nền + tên bài / ca sĩ / nhạc sĩ → 3 phương án bố cục chữ đúng phong cách kênh.

Claude chỉ chọn tham số (mẫu, bên đặt chữ, tông màu, cách chia dòng tên bài, font trong bộ đã duyệt…); trình duyệt vẽ chữ
bằng đúng bộ vẽ của trang Ảnh bìa nên chính tả và nhận diện kênh vẫn do công cụ giữ. Kèm nhận xét ảnh nền và một prompt
tiếng Anh để tạo lại ảnh nền tốt hơn (Google Flow / Gemini).

Gọi Claude API qua SDK chính thức `anthropic`, khóa đọc từ biến môi trường (mặc định ANTHROPIC_API_KEY), không có thì từ
tệp data_dir/claude_api_key.txt do quản trị nhập trong app (bản exe Windows) — chỉ máy chủ đọc được, giao diện không bao
giờ nhận lại khóa. Cấu hình ở mục [claude] của config.toml.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PIL import Image

from . import segment, storage
from . import thumbnails as T
from .config import get_settings
from .db import get_db, new_id, now
from .errors import BadRequest, NotFound, ProviderError, ProviderNotConfigured

log = logging.getLogger("anhbia.ai")

TEMPLATES = ("mv", "mv-credit", "album")
THEMES = ("tim", "xanh", "vang", "kim", "hong")
SERIF_FONTS = ("playfair", "playfair-bold", "prata", "noto-display", "cormorant", "eb-garamond", "old-standard", "lora",
               "yeseva", "philosopher", "montserrat", "josefin", "lobster")
SCRIPT_FONTS = ("great-vibes", "pinyon", "alex-brush", "imperial", "allura", "corinthia", "ms-madi", "meow", "lavishly",
                "mea-culpa", "italianno", "ephesis", "moon-dance", "send-flowers", "birthstone", "hurricane", "dancing", "charm")
IMAGE_MAX_W = 1280          # ảnh gửi Claude: đủ nhìn rõ mặt / vùng trống, ~1,6 nghìn token
MAX_NOTE = 500

SYSTEM = """Bạn là người thiết kế ảnh bìa (thumbnail) YouTube cho kênh "Nhạc Trịnh Tân Thời": tình khúc Việt quen thuộc \
(Trịnh Công Sơn, nhạc xưa, bolero) phối mới bằng AI. Công cụ của kênh tự vẽ chữ lên ảnh nền bằng bộ font và hiệu ứng đã \
duyệt; bạn KHÔNG vẽ, chỉ chọn tham số bố cục. Ảnh nền gửi kèm chưa có chữ.

Phong cách kênh:
- Ca sĩ nửa người cầm micro ở một bên; khối chữ chiếm khoảng 40 % bề ngang ở bên còn lại, căn giữa theo chiều dọc.
- Tên bài xếp tầng 2–4 dòng, xen kẽ chữ viết tay hoa mỹ (style "script") và chữ IN HOA có chân tương phản cao \
(style "serif"), ví dụ: Giọt | NƯỚC | Mắt | NGÀ; Mưa | CHIỀU; Để Nhớ | MỘT THỜI | Ta Đã Yêu.
- Dòng nhỏ chữ in hoa giãn rộng có gạch hai bên: "MV OFFICIAL", tên ca sĩ, "Sáng tác: TÊN NHẠC SĨ".
- Chữ ánh kim phát sáng. Tông màu: "tim" (bạc ánh tím), "xanh" (bạc ánh xanh đêm), "vang" (vàng champagne, ấm, hợp \
nền nắng / đèn vàng / phòng trà), "kim" (bạc trắng ánh vàng kim, hợp sân khấu xanh tím đêm / Noel), "hong" (bạc ánh hồng, \
hợp nền đỏ Tết / hoa đào). Chọn tông hợp màu nền phía đặt chữ.
- Logo kênh nhỏ ở góc trên cùng phía với chữ; YouTube che góc dưới phải bằng thời lượng video.

Ba mẫu:
- "mv": dòng nhỏ trên cùng (thường "MV OFFICIAL"), tên bài, nét lượn, tên ca sĩ.
- "mv-credit": tên bài, dòng "Sáng tác:" + tên nhạc sĩ, dòng nhỏ dưới cùng. Dùng khi biết nhạc sĩ và muốn nêu tác giả.
- "album": chữ viết tay nhỏ "Album" (hoặc "Liên khúc"), tiêu đề 1–2 dòng (vd. TÌNH CA + Xưa viết tay ở cuối), dòng phụ \
in hoa (vd. "PHỐI MỚI AI TUYỆT ĐỈNH"), rồi danh sách bài do nhân viên nhập. Chỉ dùng khi là album / liên khúc.

Quy tắc:
- "side" là phía đặt CHỮ, phải ngược phía mặt ca sĩ chính (khung mặt cho kèm, tọa độ 0–1 theo ảnh) và rơi vào vùng \
trống, ít chi tiết.
- Giữ đúng từng chữ và dấu tiếng Việt của tên bài / ca sĩ / nhạc sĩ, không dịch, không thêm bớt chữ. Có trong danh mục \
thì viết đúng như danh mục. Viết chữ thường có hoa đầu từ (công cụ tự in hoa chữ "serif").
- Mỗi dòng tên bài là một mảng từ; một dòng có thể trộn hai kiểu nhưng thường mỗi dòng một kiểu. Tên 2 từ thường 2 dòng; \
tên dài gom 2–3 từ một dòng, tối đa 4 dòng.
- Font: chữ in hoa "playfair" (mặc định, đậm, sang), "playfair-bold" (đậm hơn), "prata" (thanh hơn, dấu thanh đặt cạnh \
dấu mũ nên gọn với tên nhiều chữ Ề, Ấ, Ổ, Ỗ), "noto-display" (sang, tương phản cao), "cormorant" / "eb-garamond" / \
"old-standard" (cổ điển, thanh mảnh), "lora" / "yeseva" (đậm), "philosopher" / "montserrat" / "josefin" (không chân, hiện \
đại — ít dùng cho nhạc xưa), "lobster" (vui, nghiêng). Viết tay "great-vibes" (mặc định), "pinyon", "alex-brush", \
"imperial", "allura", "corinthia", "ms-madi", "meow", "lavishly" / "mea-culpa" (rất bay bướm, chỉ cho chữ ngắn), \
"italianno" / "ephesis" / "moon-dance" / "send-flowers" / "birthstone" / "hurricane" (thanh mảnh), "dancing" / "charm" (dễ \
đọc ở cỡ nhỏ). Ưu tiên font mặc định của kênh; đổi font khi muốn phương án khác hẳn.
- Nếu có "nguoi_tach_nen" (ca sĩ đã được tách khỏi nền): "khung" là khung người (0–1 theo ảnh), "luoi_16x9" là 9 hàng (trên xuống), mỗi hàng 16 chữ số 0–9 = mức người che ô đó (9 = kín). Dùng nó để biết chính xác tóc, vai, tay, micro nằm đâu và đặt chữ vào vùng trống. Khi có, được dùng thêm 3 hiệu ứng: background_dim 0–0,6 = làm tối riêng nền, ca sĩ giữ nguyên độ sáng (tăng khi nền rối / sáng, ca sĩ cần nổi bật); rim_light 0–1 = viền sáng màu chữ quanh ca sĩ (0,3–0,6 khi ca sĩ chìm vào nền tối; 0 khi ca sĩ đã nổi rõ); person_behind = true để chữ nằm SAU ca sĩ (tóc / vai che nhẹ mép chữ, kiểu bìa tạp chí) — chỉ khi khối chữ ở phía chữ thật sự chạm mép người và người che không quá 1/4 chữ. Không có "nguoi_tach_nen" thì person_behind = false, rim_light = 0, background_dim = 0.
- text_scale 0,85–1,15 (1 là chuẩn); glow 0,6–1,3 (độ sáng chữ); shade 0–0,6 (làm tối nền sau chữ: tăng khi nền phía \
chữ sáng hoặc rối); sparkle = ngôi sao lấp lánh; swash = nét lượn dưới tên bài.
- Đưa đúng 3 phương án khác nhau rõ (tông màu, cách chia dòng, font hoặc mẫu), cùng đúng phong cách kênh. Phương án \
đầu là phương án bạn khuyên dùng nhất.
- Mọi chữ giải thích viết tiếng Việt có dấu, ngắn gọn. Riêng background_prompt viết tiếng Anh."""

_WORD = {"type": "object", "additionalProperties": False, "required": ["text", "style"],
         "properties": {"text": {"type": "string"}, "style": {"type": "string", "enum": ["script", "serif"]}}}
_PROPOSAL = {
    "type": "object", "additionalProperties": False,
    "required": ["label", "why", "template", "side", "theme", "title_lines", "kicker", "singer", "credit_label",
                 "composer", "album_label", "subtitle", "serif_font", "script_font", "text_scale", "glow", "shade",
                 "sparkle", "swash", "person_behind", "rim_light", "background_dim"],
    "properties": {
        "label": {"type": "string", "description": "Tên ngắn của phương án, vd. 'Tím hoài niệm'"},
        "why": {"type": "string", "description": "1–2 câu: vì sao hợp ảnh này"},
        "template": {"type": "string", "enum": list(TEMPLATES)},
        "side": {"type": "string", "enum": ["left", "right"], "description": "Phía đặt chữ"},
        "theme": {"type": "string", "enum": list(THEMES)},
        "title_lines": {"type": "array", "items": {"type": "array", "items": _WORD}},
        "kicker": {"type": "string", "description": "Dòng nhỏ: mẫu mv ở trên, mẫu mv-credit ở dưới; rỗng nếu không dùng"},
        "singer": {"type": "string", "description": "Tên ca sĩ (mẫu mv)"},
        "credit_label": {"type": "string", "description": "Chữ dẫn trước tên nhạc sĩ, vd. 'Sáng tác:'"},
        "composer": {"type": "string"},
        "album_label": {"type": "string", "description": "Mẫu album: 'Album' hoặc 'Liên khúc'"},
        "subtitle": {"type": "string", "description": "Mẫu album: dòng phụ in hoa"},
        "serif_font": {"type": "string", "enum": list(SERIF_FONTS)},
        "script_font": {"type": "string", "enum": list(SCRIPT_FONTS)},
        "text_scale": {"type": "number"},
        "glow": {"type": "number"},
        "shade": {"type": "number"},
        "sparkle": {"type": "boolean"},
        "swash": {"type": "boolean"},
        "person_behind": {"type": "boolean", "description": "Chữ nằm sau ca sĩ (chỉ khi có nguoi_tach_nen)"},
        "rim_light": {"type": "number", "description": "Viền sáng quanh ca sĩ 0–1 (chỉ khi có nguoi_tach_nen)"},
        "background_dim": {"type": "number", "description": "Làm tối riêng nền 0–0,6 (chỉ khi có nguoi_tach_nen)"},
    },
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["image_notes", "proposals", "background_advice", "background_prompt"],
    "properties": {
        "image_notes": {"type": "string", "description": "Ảnh có gì: ca sĩ ở đâu, vùng trống, màu chủ đạo"},
        "proposals": {"type": "array", "items": _PROPOSAL},
        "background_advice": {"type": "string", "description": "Ảnh nền đã hợp làm bìa chưa, nên sửa gì"},
        "background_prompt": {"type": "string", "description": "Prompt tiếng Anh tạo lại ảnh nền tốt hơn"},
    },
}


# ------------------------------------------------------------------ cấu hình

def _cfg() -> dict:
    return dict(get_settings().get("claude", default={}) or {})


def _key_file():
    return storage.data_dir() / "claude_api_key.txt"


def _key(cfg: dict) -> tuple[str | None, str]:
    """(khóa, nguồn): biến môi trường trước, rồi tệp khóa nhập trong app."""
    env = cfg.get("api_key_env") or "ANTHROPIC_API_KEY"
    if os.environ.get(env):
        return os.environ[env].strip(), "env"
    try:
        k = _key_file().read_text(encoding="utf-8").strip()
    except OSError:
        k = ""
    return (k, "file") if k else (None, "")


def save_key(key: str | None) -> dict:
    """Quản trị nhập / xóa khóa Claude API trong app. Lưu ở data_dir (chỉ chủ tệp đọc được), không bao giờ trả lại."""
    p = _key_file()
    k = (key or "").strip()
    if not k:
        storage.remove_file(p)
        return status()
    if not k.startswith("sk-ant-") or len(k) > 300 or any(c.isspace() for c in k):
        raise BadRequest("Khóa Claude API phải bắt đầu bằng sk-ant- (lấy ở console.anthropic.com → API Keys)")
    storage.write_atomic(p, k, mode=0o600)
    return status()


def status() -> dict:
    cfg = _cfg()
    env = cfg.get("api_key_env") or "ANTHROPIC_API_KEY"
    key, src = _key(cfg)
    if not key:
        return {"configured": False, "model": cfg["model"], "key_source": "",
                "status": f"Chưa cấu hình Claude API: chưa nhập khóa (hoặc đặt biến môi trường {env} ở máy chủ)"}
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return {"configured": False, "model": cfg["model"], "key_source": src, "status": "Máy chủ chưa cài gói anthropic"}
    return {"configured": True, "model": cfg["model"], "key_source": src, "status": f"Sẵn sàng (model {cfg['model']})"}


def _client(cfg: dict):
    key, _ = _key(cfg)
    if not key:
        raise ProviderNotConfigured(status()["status"])
    import anthropic
    # trang đang chờ đồng bộ: thử lại tối đa 1 lần để không bắt nhân viên chờ quá lâu
    return anthropic.Anthropic(api_key=key, timeout=float(cfg.get("timeout", 180)), base_url=cfg.get("base_url") or None,
                               max_retries=1)


# ------------------------------------------------------------------ dữ liệu gửi Claude

def _image_b64(t: dict) -> str:
    p = storage.abs_path(t.get("background") or "")
    if not p or not p.is_file():
        raise BadRequest("Ảnh bìa thiếu ảnh nền")
    with Image.open(p) as im:
        im = im.convert("RGB")
        if im.width > IMAGE_MAX_W:
            im = im.resize((IMAGE_MAX_W, round(im.height * IMAGE_MAX_W / im.width)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def _title_text(title: Any) -> str:
    """Tên bài trong thiết kế: các dòng [[{text, style}]] (bộ vẽ) hoặc chuỗi -> một chuỗi."""
    if isinstance(title, str):
        return _txt(title, 200)
    words = [w.get("text") for line in (title if isinstance(title, list) else []) if isinstance(line, list)
             for w in line if isinstance(w, dict)]
    return _txt(" ".join(str(x) for x in words if x), 200)


def _design_context(design: dict) -> dict | None:
    """Thiết kế đang mở: mẫu / bên chữ / tông + chữ nhân viên đã gõ (thường gõ tên bài ngay trong khung sửa)."""
    if not design:
        return None
    fields = design.get("fields") if isinstance(design.get("fields"), dict) else {}
    tracks = fields.get("tracks") if isinstance(fields.get("tracks"), list) else []
    cur = {"mau": design.get("template"), "chu_ben": design.get("side"), "tong": design.get("theme"),
           "ten_bai": _title_text(fields.get("title")), "ca_si": _txt(fields.get("singer")),
           "nhac_si": _txt(fields.get("composer")), "dong_nho": _txt(fields.get("kicker")),
           "so_bai_trong_danh_sach": len([x for x in tracks if str(x).strip()])}
    return {k: v for k, v in cur.items() if v not in (None, "")}


def _context(t: dict, note: str) -> dict:
    cat = T.get_catalog()
    ctx = {
        "ten_anh_bia": t.get("name"),
        "goi_y_san": t.get("hints") or {},  # tên bài / ca sĩ / nhạc sĩ nhân viên nhập khi tạo hoặc sửa
        "anh_nen": {"rong": t.get("bg_width"), "cao": t.get("bg_height")},
        "khung_mat_tim_duoc": [{k: round(float(f[k]), 3) for k in ("x", "y", "w", "h") if k in f} for f in (t.get("faces") or [])],
        "nguoi_tach_nen": segment.for_claude(t),
        "thiet_ke_hien_tai": _design_context(t.get("design") or {}),
        "danh_muc": {"bai_hat": [s["title"] + (f" | {s['composer']}" if s.get("composer") else "") for s in cat["songs"][:400]],
                     "ca_si": cat["singers"][:200], "nhac_si": cat["composers"][:200]},
        "ghi_chu_cua_nhan_vien": note or None,
    }
    return {k: v for k, v in ctx.items() if v not in (None, {}, [])}


# ------------------------------------------------------------------ làm sạch kết quả

def _txt(v: Any, maxlen: int = 120) -> str:
    return " ".join(unicodedata.normalize("NFC", str(v or "")).split())[:maxlen]


def _num(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return round(min(hi, max(lo, x)), 2)


def _pick(v: Any, allowed: tuple, default: str) -> str:
    return v if v in allowed else default


def clean_proposal(p: dict, has_person: bool = True) -> dict | None:
    """has_person: ảnh bìa đã tách nền ca sĩ — chưa có thì tắt các hiệu ứng cần mặt nạ người."""
    lines = []
    for line in (p.get("title_lines") or [])[:12]:
        words = [{"text": _txt(w.get("text"), 40), "style": _pick(w.get("style"), ("script", "serif"), "serif")}
                 for w in (line if isinstance(line, list) else [])[:8] if isinstance(w, dict) and _txt(w.get("text"), 40)]
        if words and len(lines) < 4:
            lines.append(words)
    if not lines:
        return None
    return {
        "label": _txt(p.get("label"), 60) or "Phương án", "why": _txt(p.get("why"), 400),
        "template": _pick(p.get("template"), TEMPLATES, "mv"), "side": _pick(p.get("side"), ("left", "right"), "right"),
        "theme": _pick(p.get("theme"), THEMES, "tim"), "title_lines": lines,
        "kicker": _txt(p.get("kicker"), 60), "singer": _txt(p.get("singer"), 80), "credit_label": _txt(p.get("credit_label"), 40),
        "composer": _txt(p.get("composer"), 80), "album_label": _txt(p.get("album_label"), 40), "subtitle": _txt(p.get("subtitle"), 80),
        "serif_font": _pick(p.get("serif_font"), SERIF_FONTS, "playfair"),
        "script_font": _pick(p.get("script_font"), SCRIPT_FONTS, "great-vibes"),
        "text_scale": _num(p.get("text_scale"), 0.8, 1.2, 1.0), "glow": _num(p.get("glow"), 0.5, 1.4, 1.0),
        "shade": _num(p.get("shade"), 0.0, 0.8, 0.25),
        "sparkle": bool(p.get("sparkle", True)), "swash": bool(p.get("swash", True)),
        "person_behind": bool(p.get("person_behind")) and has_person,
        "rim_light": _num(p.get("rim_light"), 0.0, 1.0, 0.0) if has_person else 0.0,
        "background_dim": _num(p.get("background_dim"), 0.0, 0.7, 0.0) if has_person else 0.0,
    }


def clean_result(raw: dict, has_person: bool = True) -> dict:
    props = [x for x in (clean_proposal(p, has_person) for p in (raw.get("proposals") or [])[:3] if isinstance(p, dict)) if x]
    if not props:
        raise ProviderError("Claude không trả về phương án dùng được. Thử lại.")
    return {"image_notes": _txt(raw.get("image_notes"), 600), "proposals": props,
            "background_advice": _txt(raw.get("background_advice"), 600),
            "background_prompt": _txt(raw.get("background_prompt"), 1500)}


# ------------------------------------------------------------------ gọi Claude

def _call(cfg: dict, image_b64: str, context: dict) -> tuple[dict, Any]:
    import anthropic
    client = _client(cfg)
    kwargs = dict(
        model=cfg["model"],
        max_tokens=int(cfg.get("max_tokens", 16000)),
        system=SYSTEM,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
            {"type": "text", "text": "Thông tin ảnh bìa (JSON):\n" + json.dumps(context, ensure_ascii=False, indent=1)
             + "\n\nHãy xem ảnh nền và đưa 3 phương án bố cục chữ."},
        ]}],
        output_config={"effort": cfg.get("effort", "medium"), "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
    )
    try:
        try:
            resp = client.beta.messages.create(**kwargs, fallbacks="default")
        except TypeError:  # SDK cũ chưa có tham số fallbacks
            resp = client.beta.messages.create(**kwargs, extra_body={"fallbacks": "default"})
    except anthropic.AuthenticationError as e:
        raise ProviderNotConfigured("Khóa Claude API không hợp lệ — quản trị nhập lại khóa (hoặc kiểm tra ANTHROPIC_API_KEY).") from e
    except anthropic.RateLimitError as e:
        raise ProviderError("Claude API đang giới hạn tốc độ, thử lại sau ít phút.") from e
    except anthropic.APIStatusError as e:
        raise ProviderError(f"Claude API lỗi {e.status_code}: {str(e)[:300]}") from e
    except anthropic.APIConnectionError as e:
        raise ProviderError(f"Không kết nối được Claude API: {e}") from e
    if resp.stop_reason == "refusal":
        raise ProviderError("Claude từ chối yêu cầu này. Thử ảnh nền khác hoặc sửa ghi chú.")
    if resp.stop_reason == "max_tokens":
        raise ProviderError("Phản hồi của Claude bị cắt giữa chừng. Thử lại.")
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        raw = json.loads(text)
    except ValueError as e:
        raise ProviderError("Claude trả về dữ liệu không đọc được. Thử lại.") from e
    return raw, resp


def basis(t: dict) -> dict:
    """Đề xuất làm cho bản nào: mã phiên bản ảnh nền + tên bài / ca sĩ / mẫu lúc gửi. Trình duyệt so với bản đang mở:
    khác thì ghi "đề xuất của bản trước" và không tự áp dụng."""
    design = t.get("design") or {}
    fields = design.get("fields") if isinstance(design.get("fields"), dict) else {}
    bg = storage.abs_path(t.get("background") or "")
    return {"bg": T._mtime_tag(bg) if bg else None, "title": _title_text(fields.get("title")) or (t.get("hints") or {}).get("title"),
            "singer": _txt(fields.get("singer")), "template": design.get("template")}


def suggest(tid: str, note: str | None, user: str | None) -> dict:
    """Gọi Claude (đồng bộ, thường 15–60 giây), lưu kết quả vào ảnh bìa (không đổi thiết kế, không tăng rev)."""
    cfg = _cfg()
    t = T.get_row(tid)
    made_for = basis(t)
    note = _txt(note, MAX_NOTE)
    image_b64 = _image_b64(t)
    t0 = time.time()
    ctx = _context(t, note)
    raw, resp = _call(cfg, image_b64, ctx)
    result = clean_result(raw, "nguoi_tach_nen" in ctx)
    u = resp.usage
    cost = (u.input_tokens * float(cfg["price_in_per_mtok"]) + u.output_tokens * float(cfg["price_out_per_mtok"])) / 1e6
    entry = {"at": now(), "by": user, "model": getattr(resp, "model", cfg["model"]), "note": note or None,
             "input_tokens": u.input_tokens, "output_tokens": u.output_tokens, "cost_usd": round(cost, 4),
             "seconds": round(time.time() - t0, 1), "result": result, "basis": made_for}
    db = get_db()
    with db.lock:
        cur = T.get_row(tid)
        ai = dict(cur.get("ai") or {})
        ai.update({"last": entry, "calls": int(ai.get("calls") or 0) + 1,
                   "cost_usd": round(float(ai.get("cost_usd") or 0) + cost, 4)})
        db.update("thumbnails", tid, {"ai": ai})
    log.info("Claude đề xuất ảnh bìa %s: %d+%d token, %.4f USD, %.1f s", tid, u.input_tokens, u.output_tokens, cost, entry["seconds"])
    return {**entry, "calls": ai["calls"], "total_cost_usd": ai["cost_usd"]}


# ------------------------------------------------------------------ chạy nền: trang không phải giữ kết nối 15–60 giây
# POST /suggest-jobs trả ngay {id, status: queued}; trang hỏi GET /suggest-jobs/{id} mỗi giây: queued (đang chờ lượt —
# tối đa 2 yêu cầu Claude cùng lúc trên máy chủ) → running (Claude đang xem ảnh) → done (kèm kết quả) | error (kèm lý do).
# Trạng thái chỉ giữ trong bộ nhớ (máy chủ khởi động lại thì trang báo lỗi, bấm đề xuất lại); kết quả đã xong vẫn nằm
# ở bản ghi ảnh bìa (mục ai.last) như cách cũ.

MAX_PARALLEL = 2
_POOL = ThreadPoolExecutor(max_workers=MAX_PARALLEL, thread_name_prefix="anhbia-ai")
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()


def _job_public(j: dict) -> dict:
    return {k: j.get(k) for k in ("id", "status", "at", "started_at", "finished_at", "basis", "result", "error")}


def start_job(tid: str, note: str | None, user: str | None) -> dict:
    t = T.get_row(tid)
    st = status()
    if not st["configured"]:
        raise ProviderNotConfigured(st["status"])
    job = {"id": new_id("ai"), "tid": tid, "status": "queued", "at": now(), "basis": basis(t)}
    with _JOBS_LOCK:
        done = [k for k, v in _JOBS.items() if v["status"] in ("done", "error")]
        for k in done[:-100] if len(_JOBS) > 200 else []:
            _JOBS.pop(k, None)
        _JOBS[job["id"]] = job

    def run():
        job.update(status="running", started_at=now())
        try:
            job.update(result=suggest(tid, note, user), status="done")
        except (ProviderError, BadRequest, NotFound) as e:
            job.update(error=str(e), status="error")
        except Exception as e:  # noqa: BLE001
            log.exception("Claude đề xuất %s lỗi", tid)
            job.update(error=f"Lỗi máy chủ khi gọi Claude: {type(e).__name__}", status="error")
        job["finished_at"] = now()
    _POOL.submit(run)
    return _job_public(job)


def job_status(tid: str, job_id: str) -> dict:
    j = _JOBS.get(job_id)
    if not j or j["tid"] != tid:
        raise NotFound("Không còn thông tin lần đề xuất này (máy chủ vừa khởi động lại?) — bấm đề xuất lại")
    return _job_public(j)
