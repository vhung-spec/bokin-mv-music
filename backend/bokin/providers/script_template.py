"""Gợi ý kịch bản theo MẪU (không dùng AI, chạy offline).

Dùng khi chưa cấu hình model ngôn ngữ. Sinh 3 cách kể theo ba khuôn khác nhau
(người ở lại / hành trình / hiện tại–ký ức), hồ sơ hình ảnh theo vùng miền +
thời kỳ, và 2–3 phương án cảnh có hành động nhìn thấy được cho từng đoạn nhạc.
Chất lượng thấp hơn AI nhưng đủ để dựng và duyệt luồng làm việc.
"""
from __future__ import annotations

import hashlib
import random
import re

from .base import BaseProvider

REGION = {
    "nam": {"house": "căn nhà gỗ mái tôn cũ bên con kênh, hàng dừa nước", "house_en": "an old wooden house with a corrugated tin roof beside a Mekong delta canal, nipa palms",
            "path": "con đường đất ven kênh", "path_en": "a dirt path along the canal",
            "costume_mother": "áo bà ba nâu bạc màu, quần đen, khăn rằn vắt vai", "costume_mother_en": "a faded brown ao ba ba blouse, black trousers, a checkered khan ran scarf on the shoulder",
            "costume_child": "sơ mi trắng xắn tay, quần tây, ba lô cũ", "costume_child_en": "a white rolled-sleeve shirt, slacks, an old backpack",
            "transport": "chiếc xuồng ba lá", "transport_en": "a small wooden sampan", "tree": "hàng dừa", "tree_en": "coconut palms",
            "region_name": "miền Tây Nam Bộ"},
    "bac": {"house": "ngôi nhà ngói ba gian, sân gạch, lũy tre và giếng nước", "house_en": "a three-room tiled-roof house with a brick courtyard, bamboo hedge and a well",
            "path": "con đường làng lát gạch dưới lũy tre", "path_en": "a brick village lane under bamboo",
            "costume_mother": "áo cánh nâu, quần đen, khăn vấn tóc", "costume_mother_en": "a brown peasant blouse, black trousers, hair wrapped in a dark scarf",
            "costume_child": "áo khoác dạ, sơ mi, túi xách du lịch", "costume_child_en": "a wool coat over a shirt, a travel bag",
            "transport": "chuyến xe khách liên tỉnh", "transport_en": "an intercity coach bus", "tree": "lũy tre", "tree_en": "bamboo groves",
            "region_name": "đồng bằng Bắc Bộ"},
    "trung": {"house": "ngôi nhà rường mái ngói rêu phong, hiên gỗ", "house_en": "a traditional central Vietnamese wooden house with mossy tiles and a wooden veranda",
              "path": "con đường cát trắng giữa hàng dương", "path_en": "a white sand path between casuarina trees",
              "costume_mother": "áo bà ba tím sẫm, nón bài thơ", "costume_mother_en": "a dark purple ao ba ba blouse and a conical poem hat",
              "costume_child": "áo sơ mi xanh, quần kaki, ba lô", "costume_child_en": "a blue shirt, khaki trousers, a backpack",
              "transport": "chuyến tàu Thống Nhất", "transport_en": "the north-south train", "tree": "hàng dương", "tree_en": "casuarina trees",
              "region_name": "miền Trung"},
}


def _region_key(text: str) -> str:
    t = (text or "").lower()
    if any(k in t for k in ["bắc", "hà nội", "thái bình", "nam định", "kinh bắc", "bac"]):
        return "bac"
    if any(k in t for k in ["trung", "huế", "quảng", "nghệ", "hà tĩnh", "bình định", "trung bộ"]):
        return "trung"
    return "nam"


def _people(idea: str) -> tuple[str, str]:
    t = (idea or "").lower()
    waiter = "người mẹ"
    if re.search(r"\b(cha|bố|ba già|người cha)\b", t):
        waiter = "người cha"
    if "bà " in t or t.startswith("bà") or "bà ngoại" in t or "bà nội" in t:
        waiter = "người bà"
    if any(k in t for k in ["người yêu", "em đợi", "chờ anh", "chờ em"]):
        waiter = "cô gái"
    traveler = "người con"
    if waiter == "cô gái":
        traveler = "chàng trai"
    if "con gái" in t:
        traveler = "cô con gái"
    if "con trai" in t:
        traveler = "anh con trai"
    return waiter, traveler


class TemplateScriptProvider(BaseProvider):
    name = "template"
    label = "Mẫu gợi ý (offline, không dùng AI)"
    service = "script"
    is_ai = False
    description = "Sinh gợi ý theo khuôn mẫu có sẵn. Dùng khi chưa có model ngôn ngữ."

    def translate_motion(self, items: list[dict]) -> list[dict]:
        from .base import ProviderError
        raise ProviderError("Dịch vụ viết kịch bản đang là mẫu offline (không có AI) nên không dịch được. "
                            "Sửa bản tiếng Anh bằng tay, hoặc chọn Claude / OpenAI / LLM cục bộ trong Cài đặt rồi bấm Dịch lại.")

    def _rng(self, *parts) -> random.Random:
        h = hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()
        return random.Random(int(h[:8], 16))

    # ------------------------------------------------------------ cách kể
    def story_options(self, brief: dict, lines: list[dict], n: int = 3, feedback: str = "", seed: int = 0) -> list[dict]:
        idea = brief.get("idea", "")
        w, t = _people(idea)
        R = REGION[_region_key(brief.get("region", "") + " " + brief.get("setting", ""))]
        motif = "hai chiếc bát trên mâm cơm" if w in ("người mẹ", "người cha", "người bà") else "chiếc khăn tay thêu tên"
        opts = [
            {"title": f"Qua đôi mắt {w}", "angle": "Kể qua người ở lại",
             "protagonist": w.capitalize(), "point_of_view": f"Ngôi thứ ba bám theo {w}, máy quay ở lại cùng căn nhà",
             "opening": f"Bình minh ở {R['house']}; {w} quét sân, nhìn ra {R['path']}.",
             "development": f"Những bữa cơm một mình, {w} vẫn dọn {motif}, rồi lặng lẽ cất bớt một chiếc. Mùa đổi, lá rụng, tóc bạc thêm.",
             "ending": f"Chiều cuối năm, {t} xuất hiện ở đầu ngõ; {w} đặt lại chiếc bát thứ hai lên mâm.",
             "key_images": [f"{w} cất chiếc bát thứ hai", "chiếc ghế trống bên mâm cơm", f"bóng {t} ở đầu ngõ", "khói bếp chiều"],
             "motif": motif},
            {"title": f"Hành trình của {t}", "angle": "Kể theo hành trình trở về",
             "protagonist": t.capitalize(), "point_of_view": f"Bám theo {t} từ phố thị về quê",
             "opening": f"{t.capitalize()} tan ca giữa phố đông, nhìn tấm ảnh cũ trong ví.",
             "development": f"{t.capitalize()} lên {R['transport']}, qua những cánh đồng, nhớ lại tuổi thơ; mỗi chặng đường gợi một kỷ niệm với {w}.",
             "ending": f"{t.capitalize()} bước vào sân, đặt túi xuống, ngồi vào chiếc ghế trống bên mâm cơm cùng {w}.",
             "key_images": ["phố đông về đêm", R["transport"], R["path"], "mâm cơm hai người"],
             "motif": "tấm ảnh cũ trong ví"},
            {"title": "Hiện tại và ký ức", "angle": "Xen kẽ hiện tại với ký ức tuổi thơ",
             "protagonist": f"{t.capitalize()} và {w}", "point_of_view": "Đan xen hai lớp thời gian, ký ức dùng tông màu ấm hơn",
             "opening": f"Hiện tại: {t} đứng trước cổng nhà cũ. Ký ức: đứa trẻ chạy chân trần trên {R['path']}.",
             "development": f"Mỗi đồ vật trong nhà mở ra một ký ức: chiếc ghế tre, nồi cơm, {motif}.",
             "ending": f"Hai lớp thời gian gặp nhau: {w} của hiện tại ôm {t}, khung hình ký ức mờ dần.",
             "key_images": ["cổng nhà cũ", "đứa trẻ chạy trên đường làng", "chiếc ghế tre", "cái ôm ở hiên nhà"],
             "motif": motif},
        ]
        if feedback:
            for o in opts:
                o["development"] += f" (Theo yêu cầu: {feedback})"
        return opts[:n]

    # ------------------------------------------------------------ hồ sơ hình ảnh
    def visual_bible(self, brief: dict, story: dict, lines: list[dict]) -> dict:
        idea = brief.get("idea", "")
        w, t = _people(idea)
        rk = _region_key(brief.get("region", "") + " " + brief.get("setting", ""))
        R = REGION[rk]
        era = brief.get("era") or "hiện đại"
        return {
            "characters": [
                {"key": "nguoi_o_lai", "name": w.capitalize(), "role": "Người ở lại", "age": "khoảng 60 tuổi",
                 "face": "gương mặt gầy, gò má cao, nếp nhăn khóe mắt, ánh mắt hiền", "hair": "tóc muối tiêu búi thấp",
                 "costume": R["costume_mother"], "notes": "Dáng đi chậm, hay đưa tay che nắng nhìn xa"},
                {"key": "nguoi_di_xa", "name": t.capitalize(), "role": "Người đi xa trở về", "age": "khoảng 28 tuổi",
                 "face": "gương mặt rám nắng, lông mày rậm, nụ cười hiền", "hair": "tóc ngắn gọn gàng",
                 "costume": R["costume_child"], "notes": "Luôn mang theo chiếc túi cũ"},
            ],
            "locations": [
                {"key": "nha", "name": "Ngôi nhà", "description": R["house"], "details": f"hiên nhà, bếp củi, mâm cơm gỗ, {R['tree']}"},
                {"key": "duong_lang", "name": "Đường làng", "description": R["path"], "details": "chiều tà, bụi nắng"},
                {"key": "pho", "name": "Phố thị", "description": "con phố đông xe máy, biển hiệu sáng đèn", "details": "mưa nhẹ, đèn đường vàng"},
            ],
            "props": [
                {"key": "bat", "name": "Hai chiếc bát", "description": "hai chiếc bát sứ men trắng viền xanh đã sứt mẻ"},
                {"key": "ghe", "name": "Ghế tre", "description": "chiếc ghế tre cũ đã lên nước bóng"},
            ],
            "era": era, "region": R["region_name"],
            "palette": "nâu đất, xanh lá non, vàng nắng chiều; ký ức ấm hơn, hiện tại lạnh hơn",
            "lighting": "ánh sáng tự nhiên, nắng xiên chiều, bếp lửa ấm",
            "camera_style": "máy quay chậm, nhiều khung hình tĩnh, cận chi tiết đồ vật",
            "consistency_rules": [f"{w.capitalize()} luôn mặc {R['costume_mother']}", "Không đổi kiến trúc ngôi nhà giữa các cảnh",
                                  "Hai chiếc bát luôn là bát sứ trắng viền xanh"],
            "_en": {"house": R["house_en"], "path": R["path_en"], "costume_mother": R["costume_mother_en"],
                    "costume_child": R["costume_child_en"], "transport": R["transport_en"], "tree": R["tree_en"]},
        }

    # ------------------------------------------------------------ cảnh
    def scene_options(self, brief: dict, story: dict, bible: dict, segments: list[dict], n: int = 3,
                      feedback: str = "", seed: int = 0, all_segments: list[dict] | None = None) -> dict[str, list[dict]]:
        w, t = _people(brief.get("idea", ""))
        en = (bible or {}).get("_en") or self.visual_bible(brief, story, [])["_en"]
        out = {}
        total = len(all_segments or segments)
        if brief.get("_mode") == "singer":
            return self._singer_options(brief, segments, n, feedback, seed)
        for s in segments:
            pos = s.get("index", 0) / max(1, total - 1)
            rng = self._rng(s["scene_id"], seed, feedback)
            pool = self._pool(s, pos, w, t, en, (s.get("lyrics") or "").lower())
            rng.shuffle(pool)
            pool.sort(key=lambda o: -o.pop("_score", 0))
            chosen, sizes = [], set()
            for o in pool:
                if o["shot_size"] in sizes and len(pool) > n:
                    continue
                chosen.append(o)
                sizes.add(o["shot_size"])
                if len(chosen) == n:
                    break
            for o in chosen:
                o.setdefault("link_prev", "Nối tiếp nhịp kể từ cảnh trước")
                o.setdefault("link_next", "Mở ra cảnh sau")
                if feedback:
                    o["action"] += f" ({feedback})"
            out[s["scene_id"]] = chosen
        return out

    SINGER_SETS = [("Hiên nhà gỗ", "on the wooden veranda of a rural Vietnamese house, warm late-afternoon light"),
                   ("Bờ sông", "by a quiet riverbank with water coconut palms, soft golden hour light"),
                   ("Sân khấu nhỏ", "on a small stage with warm tungsten spotlights and dark background, light haze"),
                   ("Đường làng", "on a village path lined with bamboo, dappled sunlight"),
                   ("Căn phòng cũ", "in an old room with a wooden window and lace curtains, soft window light")]
    SINGER_SHOTS = [("cận cảnh", "Close-up", "chính diện", "frontal"), ("trung cận", "Medium close-up", "nghiêng 3/4 trái", "three-quarter left angle"),
                    ("cận cảnh", "Close-up", "nghiêng 3/4 phải", "three-quarter right angle"), ("trung cảnh", "Medium shot", "chính diện, máy thấp", "frontal low angle")]

    def _singer_options(self, brief: dict, segments: list[dict], n: int, feedback: str, seed: int) -> dict[str, list[dict]]:
        """Chế độ một ca sĩ: cảnh hát đổi góc/cỡ/bối cảnh; nhạc dạo: không hát hoặc minh họa.
        Chỉ khi còn hát nhép (brief['_lipsync'], luồng clip bản 1.4) mới buộc thấy rõ miệng / khẩu hình."""
        name = brief.get("_singer") or "Ca sĩ"
        lip = brief.get("_lipsync", True)
        out = {}
        for s in segments:
            rng = self._rng(s["scene_id"], seed, feedback, "singer")
            k = s.get("index", 0)
            opts = []
            for j in range(n):
                loc, loc_en = self.SINGER_SETS[(k + j * 2) % len(self.SINGER_SETS)]
                if s.get("section", "hat") == "hat":
                    size, size_en, ang, ang_en = self.SINGER_SHOTS[(k + j) % len(self.SINGER_SHOTS)]
                    opts.append({"title": f"{name} hát — {size}, {ang}", "characters": "ca_si", "location": loc,
                                 "action": (f"{name} hát câu này nhìn về phía máy, khẩu hình rõ, tay đặt nhẹ trước ngực." if lip
                                            else f"{name} hát câu này đầy cảm xúc, ánh mắt theo lời, tay đặt nhẹ trước ngực."),
                                 "shot_size": size, "mood": "da diết", "link_prev": "Giữ ánh nhìn nối từ cảnh trước",
                                 "link_next": "Chuyển góc ở câu sau",
                                 "image_prompt": (f"{size_en}, {ang_en}, the lead singer singing with mouth clearly visible and slightly open, "
                                                  f"face unobstructed, looking near the camera, {loc_en}, cinematic, shallow depth of field" if lip
                                                  else f"{size_en}, {ang_en}, the lead singer singing with emotion, {loc_en}, "
                                                       "cinematic, shallow depth of field"),
                                 "motion_subject": "ca sĩ hát theo lời, khẩu hình rõ" if lip else "ca sĩ hát theo lời, cảm xúc theo câu",
                                 "motion_environment": "tóc lay nhẹ",
                                 "motion_camera": rng.choice(["máy cố định", "đẩy rất chậm vào", "lia rất chậm"])})
                else:
                    if j % 2 == 0:
                        opts.append({"title": f"{name} không hát — {loc.lower()}", "characters": "ca_si", "location": loc,
                                     "action": f"{name} không hát, nhìn ra xa rồi khẽ mỉm cười, bước chậm vài bước.",
                                     "shot_size": "trung cảnh", "mood": "lắng đọng",
                                     "image_prompt": f"Medium shot, the lead singer not singing, mouth closed, gazing into the distance, {loc_en}, cinematic",
                                     "motion_subject": "không hát, ánh mắt nhìn xa, bước chậm", "motion_environment": "gió nhẹ",
                                     "motion_camera": "lia chậm theo người"})
                    else:
                        opts.append({"title": f"Cảnh minh họa — {loc.lower()}", "characters": "", "location": loc,
                                     "action": f"Cảnh {loc.lower()} không người, chi tiết gợi không khí bài hát.",
                                     "shot_size": "toàn cảnh", "mood": "hoài niệm",
                                     "image_prompt": f"Wide establishing shot, no people, {loc_en}, atmospheric, cinematic",
                                     "motion_subject": "", "motion_environment": "nắng và lá chuyển động nhẹ",
                                     "motion_camera": "đẩy rất chậm vào"})
            if feedback:
                for o in opts:
                    o["action"] += f" ({feedback})"
            out[s["scene_id"]] = opts[:n]
        return out

    def _pool(self, s: dict, pos: float, w: str, t: str, en: dict, lyr: str) -> list[dict]:
        W, T = w.capitalize(), t.capitalize()
        label = (s.get("label") or "").lower()
        opts: list[dict] = []

        def add(title, chars, loc, action, size, mood, img, subj, env, cam, score=0):
            opts.append({"title": title, "characters": chars, "location": loc, "action": action, "shot_size": size,
                         "mood": mood, "image_prompt": img, "motion_subject": subj, "motion_environment": env,
                         "motion_camera": cam, "_score": score})

        old = "an elderly Vietnamese woman about 60, thin face, salt-and-pepper hair in a low bun, wearing " + en["costume_mother"]
        young = "a Vietnamese man about 28, tanned face, short hair, wearing " + en["costume_child"]
        if "intro" in label or pos < 0.1:
            add("Bình minh ở quê", "", "Ngôi nhà", f"Sương sớm phủ {en['tree'] and 'hàng cây'}, ngôi nhà nhỏ hiện dần, khói bếp bốc lên từ mái.",
                "toàn cảnh", "yên bình, chờ đợi", f"Wide establishing shot at dawn, {en['house']}, morning mist, thin kitchen smoke rising from the roof, {en['tree']}, soft golden light",
                "khói bếp bốc lên chậm", "sương trôi, lá cây lay nhẹ", "máy cố định, đẩy rất chậm vào ngôi nhà", 2)
            add(f"{W} quét sân", W, "Ngôi nhà", f"{W} cầm chổi rơm quét lá trên sân, dừng lại nhìn ra cổng.",
                "trung cảnh", "lặng lẽ", f"Medium shot, {old}, sweeping fallen leaves in the yard with a straw broom, pausing to look toward the gate, {en['house']}, early morning light",
                f"{w} quét sân rồi dừng lại nhìn ra cổng", "lá rơi nhẹ", "máy cố định ngang tầm mắt", 1)
            add("Con đường vắng", "", "Đường làng", "Con đường làng vắng tanh, một chiếc xe đạp cũ dựng bên gốc cây.",
                "toàn cảnh", "mong ngóng", f"Wide shot of {en['path']} empty at sunrise, an old bicycle leaning on a tree, long shadows",
                "không có người", "nắng sớm lên dần, bụi bay", "lia chậm từ trái sang phải", 1)
        if "điệp" in label or "chorus" in label:
            add(f"{T} trên đường về", T, "Đường làng", f"{T} xách túi bước nhanh trên {en and 'đường làng'}, nhìn thấy mái nhà từ xa.",
                "trung cảnh", "nôn nao", f"Medium tracking shot, {young}, carrying a travel bag, walking quickly along {en['path']}, seeing the roof of home in the distance, late afternoon light",
                f"{t} bước nhanh, ngẩng lên nhìn", "gió thổi nhẹ áo", "máy lùi theo người, cầm tay nhẹ", 2 if pos > 0.4 else 1)
            add("Cái ôm ở hiên nhà", f"{W}, {T}", "Ngôi nhà", f"{W} buông chiếc rổ, {t} chạy tới ôm mẹ ở hiên nhà.",
                "trung cảnh", "vỡ òa", f"Medium shot on a wooden veranda, {old} dropping a bamboo basket as {young} rushes in to hug her, warm sunset backlight",
                "hai người ôm nhau, vai rung nhẹ", "nắng chiều xuyên qua mái hiên", "máy cố định, đẩy chậm vào", 3 if pos > 0.6 else 0)
            add("Đôi bàn tay", f"{W}, {T}", "Ngôi nhà", f"Cận đôi bàn tay gầy của {w} nắm lấy bàn tay {t}.",
                "đặc tả", "ấm áp", f"Extreme close-up of an elderly woman's wrinkled hands holding a young man's hand, warm light, shallow depth of field",
                "bàn tay siết nhẹ", "", "máy cố định", 1)
        if any(k in lyr for k in ["bát", "cơm", "mâm"]) or pos > 0.85:
            if pos > 0.6:
                add("Đặt lại chiếc bát thứ hai", f"{W}, {T}", "Ngôi nhà", f"{T} lấy chiếc bát thứ hai trong chạn, đặt lại lên mâm; {w} mỉm cười xới cơm.",
                    "trung cảnh", "đoàn tụ", f"Medium shot inside a rustic kitchen, {young} placing a second white porcelain bowl with a blue rim on a wooden tray table while {old} smiles and serves rice, warm firelight",
                    "đặt bát, xới cơm, hơi cơm bốc lên", "hơi nóng từ nồi cơm", "máy cố định", 4)
            else:
                add("Hai chiếc bát", W, "Ngôi nhà", f"{W} đặt hai chiếc bát lên mâm, nhìn chiếc ghế trống rồi cất một chiếc vào chạn.",
                    "trung cảnh", "trống vắng", f"Medium shot, {old} at a low wooden tray table setting two white porcelain bowls with blue rims, looking at an empty bamboo chair, then putting one bowl back into the cupboard, dim evening light",
                    "đặt bát xuống rồi cất một chiếc", "ngọn đèn dầu lay nhẹ", "máy cố định ngang mâm cơm", 4)
            add("Cận chiếc bát", "", "Ngôi nhà", "Cận chiếc bát sứ trắng viền xanh, một hạt cơm, hơi nóng mờ.",
                "đặc tả", "hoài niệm", "Extreme close-up of a chipped white porcelain bowl with a blue rim on a wooden tray, steam rising, warm light",
                "hơi nóng bốc lên", "", "máy đẩy rất chậm vào", 2)
        if any(k in lyr for k in ["ghế", "chờ", "đợi"]):
            add("Chiếc ghế trống", W, "Ngôi nhà", f"Chiếc ghế tre trống bên hiên; {w} ngồi xuống chiếc ghế bên cạnh, nhìn ra ngõ.",
                "trung cảnh", "chờ đợi", f"Medium shot, an empty worn bamboo chair on the veranda, {old} sitting on the next chair looking toward the lane, afternoon shadows",
                f"{w} chậm rãi ngồi xuống, quay đầu nhìn ra ngõ", "rèm cửa lay nhẹ", "máy cố định", 3)
        if any(k in lyr for k in ["tre", "đường", "làng"]):
            add("Lũy tre đầu làng", T, "Đường làng", f"{T} đi dưới vòm tre, đưa tay chạm lên thân tre.",
                "toàn cảnh", "thân thuộc", f"Wide shot, {young} walking under an arch of bamboo along {en['path']}, touching a bamboo stalk, dappled sunlight",
                f"{t} bước chậm, đưa tay chạm thân tre", "tre đung đưa trong gió", "lia theo người", 3)
        if any(k in lyr for k in ["khói", "chiều", "mái"]):
            add("Khói lam chiều", "", "Ngôi nhà", "Khói lam chiều bay lên từ mái nhà, đàn chim bay về tổ.",
                "toàn cảnh", "hoài niệm", f"Wide shot at dusk, blue kitchen smoke rising from {en['house']}, birds flying home, purple sky",
                "đàn chim bay ngang", "khói bay chậm theo gió", "máy cố định", 3)
        if any(k in lyr for k in ["phố", "năm tháng", "xa"]) or (0.15 < pos < 0.55):
            add(f"{T} giữa phố đông", T, "Phố thị", f"{T} đứng giữa dòng xe máy, mở ví nhìn tấm ảnh cũ chụp cùng {w}.",
                "trung cảnh", "cô đơn", f"Medium shot, {young} standing among motorbike traffic on a busy Vietnamese city street at night, looking at an old photo in his wallet, light rain, neon reflections",
                f"{t} lấy ví, nhìn ảnh", "dòng xe chạy mờ phía sau", "máy cố định, nền chuyển động", 2)
            add("Bữa cơm một mình", W, "Ngôi nhà", f"{W} ngồi ăn cơm một mình bên ngọn đèn, gắp miếng cá kho bỏ sang chiếc chén trống.",
                "trung cảnh", "trống vắng", f"Medium shot, {old} eating dinner alone by an oil lamp, placing food into an empty bowl, dim warm light",
                "gắp thức ăn, dừng lại", "ngọn đèn dầu lay nhẹ", "máy cố định", 2)
        if pos > 0.85 or "outro" in label:
            add("Mâm cơm hai người", f"{W}, {T}", "Ngôi nhà", f"Toàn cảnh căn bếp, {w} và {t} ngồi ăn bên mâm cơm, đèn vàng ấm.",
                "toàn cảnh", "bình yên", f"Wide shot of a rustic kitchen at night, {old} and {young} eating together at a low wooden tray table, warm yellow light",
                "hai người gắp thức ăn cho nhau", "khói bếp lan nhẹ", "máy kéo chậm ra xa", 3)
            add("Ngôi nhà trong đêm", "", "Ngôi nhà", "Ngôi nhà sáng đèn giữa đêm quê, tiếng côn trùng.",
                "toàn cảnh", "khép lại", f"Wide shot at night, {en['house']} with warm light in the windows, starry sky, fireflies",
                "đom đóm bay", "lá cây lay nhẹ", "máy kéo chậm ra", 2)
        # luôn có vài phương án chung
        add(f"{W} nhìn ra ngõ", W, "Ngôi nhà", f"{W} đứng ở hiên, đưa tay che nắng nhìn ra đầu ngõ.",
            "cận cảnh", "mong ngóng", f"Close-up, {old} on the veranda shading her eyes with her hand, looking toward the lane, backlit afternoon sun",
            f"{w} đưa tay lên che nắng, mắt nheo lại", "tóc bay nhẹ", "máy cố định", 0)
        add(f"{T} trên {en and 'đường về'}", T, "Đường làng", f"{T} ngồi bên cửa sổ xe, nhìn cánh đồng lướt qua.",
            "cận cảnh", "nhớ nhà", f"Close-up, {young} by the window of {en['transport']}, rice fields passing outside, reflective mood",
            f"{t} chớp mắt, nhìn ra ngoài", "cảnh ngoài cửa sổ trôi qua", "máy cố định trong xe", 0)
        add("Cánh đồng lúa chín", "", "Đường làng", "Cánh đồng lúa chín vàng gợn sóng trong gió chiều.",
            "toàn cảnh", "thời gian trôi", "Wide shot of golden ripe rice fields rippling in the evening wind, Vietnamese countryside",
            "lúa gợn sóng", "gió thổi qua đồng lúa", "lia chậm", 0)
        return opts
