"""Mẫu tham khảo cho Claude đề xuất: chọn vài ảnh bìa nhiều lượt xem của các kênh bolero / nhạc xưa tương tự hợp với bài
đang làm (cùng mùa / Tết / Noel, cùng hình ảnh mưa / đêm / chiều…, tên bài dài gần bằng), gửi kèm bối cảnh để Claude học
cách chia dòng, phối chữ viết tay / in hoa, tông màu, bố cục của bìa thật — không chép chữ.

Dữ liệu ở style_refs.py chỉ là chữ mô tả (không lưu ảnh của kênh khác), lập từ ảnh bìa công khai trên YouTube.
"""
from __future__ import annotations

import math
import re
import unicodedata

from .style_refs import REFS

# từ khóa → nhãn mùa / hình ảnh (so trên chữ thường đã chuẩn hóa NFC)
SEASONS = {
    "tet": ("tết", "giao thừa", "năm mới", "mai vàng", "hoa đào", "hoa mai", "đón xuân", "chúc xuân"),
    "xuan": ("xuân",),
    "noel": ("noel", "giáng sinh", "đêm thánh", "chúa", "thánh ca", "nhà thờ"),
    "dong": ("đông", "tuyết", "giá lạnh", "gió lạnh", "lạnh"),
    "thu": ("thu", "lá vàng", "lá rơi"),
    "he": ("hạ", "phượng", "ve sầu", "mùa hè"),
}
MOTIFS = {
    "mua": ("mưa",), "dem": ("đêm", "khuya", "trăng", "sao"), "chieu": ("chiều", "hoàng hôn", "tà dương"),
    "que": ("quê", "đồng", "làng", "sông", "đò", "bến"), "me": ("mẹ", "cha", "cha mẹ"), "pho": ("phố", "thành phố", "hà nội", "sài gòn"),
    "hoa": ("hoa", "sim", "tím", "phượng"), "tinh": ("tình", "yêu", "nhớ", "thương", "người tình", "cố nhân"),
    "buon": ("buồn", "sầu", "lệ", "giọt", "khóc", "chia ly", "xa"), "ruou": ("rượu", "say", "phòng trà", "quán"),
    "linh": ("lính", "biên cương", "hành quân", "chiến trường"),
}


def _norm(s: str) -> str:
    return " " + " ".join(unicodedata.normalize("NFC", s or "").lower().split()) + " "


def _has(text: str, kw: str) -> bool:
    return re.search(r"(?<![\wÀ-ỹ])" + re.escape(kw) + r"(?![\wÀ-ỹ])", text) is not None


def tags(text: str) -> tuple[set[str], set[str]]:
    t = _norm(text)
    season = {k for k, kws in SEASONS.items() if any(_has(t, w) for w in kws)}
    if "tet" in season:
        season.add("xuan")
    motif = {k for k, kws in MOTIFS.items() if any(_has(t, w) for w in kws)}
    return season, motif


def _ref_text(r: dict) -> str:
    return " ".join([r.get("title", ""), " ".join(x["text"] for x in r.get("lines", [])), r.get("background", "")])


def pick(title: str, note: str = "", album: bool = False, k: int = 6, per_channel: int = 2) -> list[dict]:
    """Chọn k mẫu hợp bài nhất: trùng mùa nặng nhất, rồi trùng hình ảnh, ưu tiên bìa một bài (không phải tuyển tập), số
    chữ tên bài gần bằng, nhiều lượt xem; không quá per_channel mẫu một kênh để Claude thấy nhiều phong cách.
    album: ảnh bìa mẫu "album" (liên khúc / danh sách bài) → ưu tiên bìa tuyển tập thay vì bìa một bài."""
    s_song, m_song = tags(f"{title} {note}")
    n_words = len((title or "").split())
    scored = []
    for r in REFS:
        s_ref, m_ref = r["_season"], r["_motif"]
        score = math.log10(max(r.get("views", 0), 1000)) / 2          # 1,5 (1 nghìn) … 3,5 (10 triệu)
        if s_song:
            score += 4 * len(s_song & s_ref) - (1.5 if s_ref and not s_song & s_ref else 0)
        elif s_ref - {"thu"}:
            score -= 2                                                  # bài không mùa: tránh mẫu Tết / Noel
        score += 1.2 * min(len(m_song & m_ref), 2)
        styles = {x["style"] for x in r["lines"]}
        score += 0.8 if {"script", "serif"} <= styles else (-1.5 if styles == {"sans"} else 0)  # kênh mình: viết tay + IN HOA
        score += 0.4 if r.get("effects") or r.get("accent") else 0       # mô tả đủ hơn: có hiệu ứng / dòng nhấn màu để học
        if album:
            score += 1.5 if r.get("kind") != "single" else 0
        elif r.get("kind") == "single":
            score += 1.5
            if n_words:
                score += max(0.0, 1 - abs(r["_words"] - n_words) / 3)
        scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    out, per = [], {}
    for _, r in scored:
        if per.get(r["ch"], 0) >= per_channel:
            continue
        per[r["ch"]] = per.get(r["ch"], 0) + 1
        out.append(r)
        if len(out) >= k:
            break
    return out


def _views(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " triệu"
    return f"{round(n / 1000)} nghìn"


# tên kiểu chữ / hiệu ứng trong thư viện → cách gọi gần với app (để Claude chọn font / thanh trượt tương ứng)
FONT_KIND = {"didone": "didone tương phản cao", "roman-caps": "chữ khắc La Mã", "oldstyle-serif": "serif cổ điển",
             "slab": "chân vuông", "condensed-serif": "serif hẹp", "copperplate-script": "viết tay nét mảnh",
             "brush-script": "nét cọ đậm", "casual-script": "viết tay tự do", "bold-sans": "không chân đậm",
             "condensed-sans": "không chân hẹp", "other": "khác"}
EFFECT = {"glow": "phát sáng", "drop-shadow": "bóng đổ", "outline": "viền tối", "metal-gradient": "ánh kim",
          "bevel-3d": "nổi khối", "texture": "vân cũ"}


def for_claude(refs: list[dict]) -> list[dict]:
    """Dạng gọn gửi Claude (~80 token một mẫu)."""
    out = []
    for r in refs:
        d = {"kenh": r["ch"], "luot_xem": _views(r.get("views", 0)),
             "loai": "một bài" if r.get("kind") == "single" else "tuyển tập / liên khúc",
             "chu_tieu_de": " | ".join(f"{x['text']} ({x['style']}{'/' + FONT_KIND.get(x['font_kind'], x['font_kind']) if x.get('font_kind') else ''}, "
                                       f"{x['color']}, cỡ {x['size']})" for x in r["lines"]),
             "dong_nho_tren": r.get("kicker") or None, "dong_nho_duoi": r.get("kicker_below") or None,
             "ca_si": (f"{r['singer']} — {r['singer_style']}" if r.get("singer_style") else r.get("singer")) or None,
             "khoi_chu": r.get("text_side"), "nguoi": r.get("person"), "nen": r.get("background"), "mau": r.get("palette"),
             "tong_gan_nhat": r.get("theme"), "hoa_tiet": [o for o in r.get("ornaments", []) if o != "none"] or None,
             "hieu_ung": [EFFECT.get(e, e) for e in r.get("effects") or []] or None, "nhan_mau": r.get("accent") or None,
             "nhan_xet": r.get("notes")}
        out.append({k: v for k, v in d.items() if v})
    return out


def credits(refs: list[dict]) -> list[dict]:
    """Ghi ở kết quả để nhân viên biết Claude đã tham khảo bìa nào (mở được video gốc)."""
    return [{"channel": r["ch"], "title": r.get("title", "")[:100], "views": r.get("views", 0), "video": r.get("id", "")}
            for r in refs]


for _r in REFS:
    _r["_season"], _r["_motif"] = tags(_ref_text(_r))
    if _r.get("season"):
        _r["_season"].add(_r["season"])
        if _r["season"] == "tet":
            _r["_season"].add("xuan")
    _r["_words"] = len(" ".join(x["text"] for x in _r.get("lines", [])).split())
