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

from . import refs as R
from . import segment, storage
from . import thumbnails as T
from .config import get_settings
from .db import get_db, new_id, now
from .errors import BadRequest, NotFound, ProviderError, ProviderNotConfigured

log = logging.getLogger("anhbia.ai")

TEMPLATES = ("mv", "mv-credit", "album")
THEMES = ("tim", "xanh", "vang", "kim", "hong", "bac", "do", "trang", "vangdam")
SERIF_FONTS = ("playfair", "playfair-bold", "prata", "noto-display", "cormorant", "eb-garamond", "old-standard", "lora",
               "yeseva", "philosopher", "montserrat", "josefin", "playfair-sc", "spectral-sc", "fraunces", "noto-serif",
               "oswald", "anton", "lobster")
SCRIPT_FONTS = ("great-vibes", "pinyon", "alex-brush", "imperial", "allura", "corinthia", "ms-madi", "meow", "lavishly",
                "mea-culpa", "italianno", "ephesis", "moon-dance", "send-flowers", "birthstone", "hurricane", "dancing", "charm",
                "playball", "bonheur", "pacifico", "pattaya", "water-brush", "comforter-brush")
CAPS_FONTS = ("cormorant-sc", "playfair", "cormorant", "eb-garamond", "noto-display", "lora", "montserrat", "josefin",
              "philosopher", "playfair-sc", "spectral-sc", "oswald")
ORNAMENTS = ("none", "star", "flower", "snow")
# nền có sẵn để ghép ca sĩ (frontend engine/scenes.ts) — "" = giữ ảnh gốc
SCENES = ("", "tim-san-khau", "tim-xanh", "phong-tra", "hoa-tim", "tim-bokeh", "xanh-dem", "vang-champagne", "san-khau",
          "khoi-tim", "hoa-roi", "dem-trang", "mua-dem", "tet-do", "hoa-dao", "hoa-mai", "noel", "thanh-duong", "blur")
REVIEW_W = 640              # ảnh vẽ thử gửi Claude xem lại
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
hợp nền đỏ Tết / hoa đào), "bac" (bạc lạnh như crôm, hợp sân khấu xanh / tím, đêm đông, nền xám), "do" (đỏ son ánh \
vàng — vàng trên, đỏ dưới; hợp Tết, áp phích phòng trà, nền tối đen / nâu, KHÔNG dùng trên nền đỏ), "trang" (trắng tinh \
phát sáng dịu, mộc mạc — nhạc Trịnh, nền tối trầm, ảnh đen trắng), "vangdam" (vàng rực đậm như áp phích — nền tối xanh \
lá / xanh dương / đen; sáng nhất, nổi nhất khi xem nhỏ). Chọn tông hợp màu nền phía đặt chữ.
- Logo kênh nhỏ ở góc trên cùng phía với chữ; YouTube che góc dưới phải bằng thời lượng video.

Ba mẫu:
- "mv": dòng nhỏ trên cùng (thường "MV OFFICIAL"; hoặc dưới tên ca sĩ khi kicker_below), tên bài, nét lượn, họa tiết, tên ca sĩ.
- "mv-credit": tên bài, dòng "Sáng tác:" + tên nhạc sĩ, dòng nhỏ dưới cùng. Dùng khi biết nhạc sĩ và muốn nêu tác giả.
- "album": chữ viết tay nhỏ "Album" (hoặc "Liên khúc"), tiêu đề 1–2 dòng (vd. TÌNH CA + Xưa viết tay ở cuối), dòng phụ \
in hoa (vd. "PHỐI MỚI AI TUYỆT ĐỈNH"), rồi danh sách bài do nhân viên nhập. Chỉ dùng khi là album / liên khúc.

Quy tắc bố cục (đọc kỹ — ảnh bìa phải LOGIC và ĐẸP khi xem nhỏ trên điện thoại):
- "side" là phía đặt CHỮ, phải ngược phía mặt ca sĩ chính (khung mặt cho kèm, tọa độ 0–1 theo ảnh) và rơi vào vùng \
trống, ít chi tiết. Không bao giờ để chữ đè mặt, micro hay tay cầm micro.
- Giữ đúng từng chữ và dấu tiếng Việt của tên bài / ca sĩ / nhạc sĩ, không dịch, không thêm bớt chữ. Có trong danh mục \
thì viết đúng như danh mục. Viết chữ thường có hoa đầu từ (công cụ tự in hoa chữ "serif").

Chia dòng tên bài THEO NGHĨA (quan trọng nhất):
- Mỗi dòng là một cụm có nghĩa, đọc từ trên xuống thành câu tự nhiên. Tách ĐÚNG (dấu | là xuống dòng): \
"Một Cõi | Đi Về", "Nắng | Thủy Tinh", "Ngày Xuân | Tái Ngộ", "Xuân Này Con | Không Về", "Chiều | Xuân | Xa Nhà", \
"Để Nhớ | Một Thời | Ta Đã Yêu". Tên chỉ 2 từ thì tách mỗi từ một dòng là đúng kiểu kênh: "Mưa | Chiều", "Hạ | Trắng". \
KHÔNG tách đôi từ ghép / cụm cố định khi tên dài hơn 2 từ: "Thủy Tinh", "Đi Về", "Tái Ngộ", "Cát Bụi", "Thương Nhớ", \
"Tha Hương", "Xa Nhà", "Giáng Sinh", "Tình Ca". Hư từ (của, và, cho, một, những, trong, ta, em, anh) đi cùng dòng với \
từ nó bổ nghĩa, không đứng một mình nếu tránh được.
- Từ khóa cảm xúc / hình ảnh chính (Mưa, Xuân, NOEL, Nhớ, Hương, Mắt…) cho kiểu "serif" IN HOA để to và nổi; từ mềm, \
từ nối cho kiểu "script" viết tay. Xen kẽ script / serif giữa các dòng; dòng đầu thường là script.
- Cân đối: dòng IN HOA tối đa ~10 ký tự, dòng viết tay tối đa ~14 ký tự; tránh một dòng quá dài cạnh dòng một chữ. Tên \
1–2 từ: 1–2 dòng; 3–4 từ: 2–3 dòng; dài hơn: gom 2–3 từ một dòng, tối đa 4 dòng (càng ít dòng càng to, dễ đọc).
- Một dòng có thể trộn hai kiểu (vd. "Xuân Này" script + "CON" serif) nhưng chỉ khi đẹp hơn rõ; bình thường mỗi dòng \
một kiểu.

Phong cách (đã học từ các kênh bolero / nhạc xưa nhiều người xem):
- Chữ ánh kim phát sáng; tiêu đề to nhất, tên ca sĩ vừa, dòng nhỏ (MV OFFICIAL) nhỏ nhất — thứ bậc rõ.
- Tông màu chọn theo màu nền PHÍA ĐẶT CHỮ để chữ tách khỏi nền: nền tím → "tim" hoặc "kim"; nền xanh đêm → "xanh" \
hoặc "kim"; nền vàng / đèn ấm / phòng trà → "vang"; nền đỏ Tết, hoa đào hồng → "hong" (hoặc "kim" nếu nền rất hồng). \
"kim" (bạc trắng ánh vàng kim) là tông sang trọng, dễ đọc nhất trên nền tối.
- Họa tiết (ornament) giữa nét lượn và tên ca sĩ: "star" ✦ (mặc định đẹp, hợp mọi bài), "flower" ❀ (xuân, hoa, tình \
ca nữ tính), "snow" ❄ (Noel, mùa đông, Giáng sinh), "none" (tối giản). kicker_below = true đặt "MV OFFICIAL" nhỏ dưới \
tên ca sĩ (gọn, sang, kiểu sân khấu xuân); false đặt trên cùng (kiểu kênh truyền thống).
- Bài có chữ Xuân / Tết → tông "hong" hoặc "kim", họa tiết "flower"; Noel / Giáng Sinh / Đông → "kim" hoặc "xanh", \
"snow"; Thu / Chiều / Mưa → "tim" hoặc "xanh"; Phòng trà / Đêm / Rượu → "vang".
- line_gap 0,6–1,6 (giãn dòng; 1 chuẩn; tên nhiều dòng có dấu chồng như Ễ, Ỗ, Ấ thì ≥ 1). caps_font là font dòng nhỏ / \
tên ca sĩ: "cormorant-sc" (mặc định), "eb-garamond" / "cormorant" / "noto-display" / "playfair" (có chân, hợp nhạc xưa), \
"lora" (đậm), "montserrat" / "josefin" / "philosopher" (không chân, hiện đại).
- Font tiêu đề: chữ in hoa "playfair" (mặc định, đậm, sang), "playfair-bold" (đậm hơn), "prata" (thanh hơn, dấu thanh đặt \
cạnh dấu mũ nên gọn với tên nhiều chữ Ề, Ấ, Ổ, Ỗ), "noto-display" (sang, tương phản cao), "cormorant" / "eb-garamond" / \
"old-standard" (cổ điển, thanh mảnh), "lora" / "yeseva" (đậm), "philosopher" / "montserrat" / "josefin" (không chân, hiện \
đại — ít dùng cho nhạc xưa), "lobster" (vui, nghiêng), "playfair-sc" (didone hoa nhỏ, rất sang), "spectral-sc" (chữ \
khắc La Mã kiểu Trajan — đúng kiểu "vàng kim chữ khắc trên nền phòng trà" phổ biến nhất ở các kênh), "fraunces" / \
"noto-serif" (có chân rất đậm, rõ khi nhỏ), "oswald" (không chân cao hẹp), "anton" (áp phích rất đậm — chỉ cho hướng \
khác hẳn, nên kèm outline). Viết tay "great-vibes" (mặc định), "pinyon", "alex-brush", \
"imperial", "allura", "corinthia", "ms-madi", "meow", "lavishly" / "mea-culpa" (rất bay bướm, chỉ cho chữ ngắn), \
"italianno" / "ephesis" / "moon-dance" / "send-flowers" / "birthstone" / "hurricane" (thanh mảnh), "dancing" / "charm" (dễ \
đọc ở cỡ nhỏ), "playball" (nét vừa, rất dễ đọc), "bonheur" (hoa mỹ cổ điển), nét cọ đậm "pacifico" / "pattaya" / \
"water-brush" / "comforter-brush" (kiểu bút lông, rất nổi khi nhỏ — gặp nhiều ở bìa nhiều view; hợp tông "do", \
"vangdam", "trang"). Cặp đẹp đã thử: playfair + great-vibes; noto-display + allura; cormorant + pinyon; prata + imperial; \
eb-garamond + ms-madi; spectral-sc + bonheur (chữ khắc La Mã); playfair-sc + playball; fraunces + pacifico; oswald + \
pattaya (áp phích). Font viết tay quá mảnh khó đọc khi nhỏ: chỉ dùng cho từ ngắn. caps_font thêm "playfair-sc", \
"spectral-sc" (có chân, sang), "oswald" (không chân hẹp).
- Nếu có "nguoi_tach_nen" (ca sĩ đã được tách khỏi nền): "khung" là khung người (0–1 theo ảnh), "luoi_16x9" là 9 hàng \
(trên xuống), mỗi hàng 16 chữ số 0–9 = mức người che ô đó (9 = kín). Dùng nó để biết chính xác tóc, vai, tay, micro nằm \
đâu và đặt chữ vào vùng trống. Khi có, được dùng thêm: background_dim 0–0,6 = làm tối riêng nền, ca sĩ giữ nguyên độ sáng \
(tăng khi nền rối / sáng, ca sĩ cần nổi bật); rim_light 0–1 = viền sáng màu chữ quanh ca sĩ (0,3–0,6 khi ca sĩ chìm vào \
nền tối; 0 khi ca sĩ đã nổi rõ); person_behind = true để chữ nằm SAU ca sĩ (tóc / vai che nhẹ mép chữ, kiểu bìa tạp chí) \
— chỉ khi khối chữ thật sự chạm mép người và người che không quá 1/4 chữ; background_scene = thay hẳn nền phía sau ca sĩ \
bằng nền sân khấu vẽ sẵn, CHỈ khi nền gốc xấu / rối / sáng chói / không hợp bài (để "" nếu nền gốc đã đẹp): \
"tim-san-khau" (sân khấu tím, piano), "tim-xanh" (hòa nhạc tím xanh, trống), "phong-tra" (phòng trà nến vàng), "hoa-tim" \
(hoa tím hai góc), "tim-bokeh", "xanh-dem", "vang-champagne", "san-khau" (đèn rọi tối), "khoi-tim", "hoa-roi" (cánh hoa \
hồng), "dem-trang" (trăng sao), "mua-dem" (mưa phố đêm), "tet-do" (Tết đỏ, đèn lồng, hoa đào mai), "hoa-dao" (sân khấu \
xanh tím có cành đào), "hoa-mai" (xuân vàng hoa mai), "noel" (cây thông, tuyết), "thanh-duong" (nhà thờ, nến, kính màu), \
"blur" (ảnh gốc làm mờ). Không có "nguoi_tach_nen" thì person_behind = false, rim_light = 0, background_dim = 0, \
background_scene = "".
- Dời / phóng / lật ca sĩ (chỉ khi có "nguoi_tach_nen" VÀ background_scene khác "" — ca sĩ được cắt ra ghép lên nền mới; \
giữ ảnh gốc thì person_x = 0, person_y = 0, person_scale = 1, person_flip = false): person_x / person_y = dời ca sĩ theo \
tỉ lệ khung (dương = sang phải / xuống dưới), person_scale = phóng quanh chân (giữa mép dưới khung người), person_flip = \
lật ngang tại chỗ. Dùng để: đẩy ca sĩ ra gần mép phía KHÔNG có chữ cho khối chữ rộng rãi (mặt ca sĩ ở khoảng 1/4 – 1/3 \
bề ngang tính từ mép đó, người chiếm ~40–50 % bề ngang); phóng 1,1–1,35 khi ca sĩ nhỏ / xa (ti_le_dien_tich < 0,2), \
thu 0,8–0,9 khi ca sĩ quá to lấn chỗ chữ; lật khi ca sĩ đang nhìn / quay ra ngoài khung thay vì về phía chữ. Muốn chuyển ca \
sĩ sang hẳn bên kia: person_flip + person_x lớn, và nhớ đổi "side" của chữ. Không để lộ đường cắt thẳng của ảnh gốc \
("khung" chạm mép ảnh = người bị cắt ở mép đó): chạm mép dưới (y + h ≈ 1) thì KHÔNG dời lên (person_y ≥ 0; phóng / thu \
quanh chân nên đáy người vẫn ở mép dưới); chạm mép trên (y ≈ 0: tóc / đầu bị cắt) thì không thu nhỏ và phần dời xuống \
không vượt phần phóng to: person_y ≤ (person_scale − 1) × h; chạm mép trái / phải thì \
không dời rời khỏi mép đó (chạm trái: person_x ≤ 0; chạm phải: person_x ≥ 0; lật ngang thì đổi bên). Dời vừa phải: \
|person_x| thường ≤ 0,25. Công cụ tự kiểm tra và tự kéo ca sĩ che đường cắt nếu bạn tính lệch.
- Điều đã kiểm chứng khi vẽ thử: (1) nền "dem-trang" có mặt trăng sáng ở khoảng x 0,72, y 0,26 — chữ bên phải sẽ đè \
trăng, khi đó chọn nền khác hoặc giữ nền gốc; (2) tên bài một dòng bị giới hạn theo bề ngang khối chữ nên tăng text_scale \
gần như không to thêm — muốn chữ to hãy tách thành 2 tầng (vd. "Đêm | Đông"); (3) font viết tay mảnh (pinyon, imperial, \
allura, italianno…) làm dấu chồng (Ề, Ồ, Ấ, Ỗ) bay xa khỏi chữ và khó đọc khi nhỏ — từ có dấu chồng dùng "great-vibes" \
hoặc "alex-brush", giãn dòng ≥ 1,1; (4) chữ hồng trên nền tím dễ chìm — nền tím / hoa đào nên dùng tông "kim".
- text_scale 0,85–1,15 (1 là chuẩn); glow 0,6–1,3 (độ sáng chữ); shade 0–0,6 (làm tối nền sau chữ: tăng khi nền phía \
chữ sáng hoặc rối); sparkle = ngôi sao lấp lánh; swash = nét lượn dưới tên bài.
- Hiệu ứng chữ mới: drop_shadow 0–1 (bóng tối lệch xuống dưới, chữ nổi khối — 0,3–0,6 là đẹp; 0 = không); outline 0–1 \
(viền tối quanh nét — 0,3–0,6 khi nền phía chữ sáng / rối / nhiều màu, hoặc với font đậm "anton", "oswald", nét cọ; \
0 với font viết tay mảnh vì viền làm nét mảnh bẩn). accent_line = số thứ tự (từ 0) của MỘT dòng tên bài tô bằng tông \
accent_theme khác tông chung (vd. tông chung "kim", dòng viết tay cuối "do"; chung "vangdam", dòng giữa "trang"; chung \
"kim", dòng IN HOA cuối "bac"); -1 = không nhấn, accent_theme khi đó = theme. Dòng nhấn nên là từ cảm xúc chính hoặc \
dòng viết tay, tông nhấn phải tương phản rõ với tông chung. tagline = khẩu hiệu nhỏ in hoa giãn chữ giữa hai gạch, ngay \
dưới tên bài (mẫu mv / mv-credit), 2–5 từ, vd. "BOLERO XƯA", "TÌNH CA BẤT HỦ", "PHỐI MỚI", "NHẠC TRỊNH"; "" = không có \
(mặc định nên "" — chỉ dùng khi bìa còn thoáng, không có kicker trùng ý).
- "mau_tham_khao" (nếu có): mô tả chữ của vài ảnh bìa NHIỀU LƯỢT XEM nhất thuộc các kênh bolero / nhạc xưa phối AI tương \
tự, đã chọn sẵn cho hợp bài này (cùng mùa / hình ảnh / độ dài tên). Học ở đó cách chia dòng, chữ nào viết tay chữ nào in \
hoa, từ nào được làm to nhất, màu chữ hợp nền nào, khối chữ đặt bên nào so với người, dòng nhỏ / họa tiết — rồi áp vào \
bộ tham số của công cụ. KHÔNG chép chữ, câu câu view ("NỔI DA GÀ", "CỰC PHIÊU", "AI COVER") hay tên kênh khác; không \
đổi cả 3 phương án sang chữ không chân đậm kiểu áp phích (kênh mình giữ chữ ánh kim thanh lịch; áp phích chỉ cho phương \
án 3 khi hợp). Trong mẫu: "hieu_ung" là hiệu ứng chữ (bóng đổ → drop_shadow, viền tối → outline, phát sáng → glow), \
"nhan_mau" là dòng / từ nhấn màu (→ accent_line + accent_theme), kiểu font sau dấu / ở "chu_tieu_de" (chữ khắc La Mã → \
"spectral-sc", didone → "playfair" / "playfair-sc" / "noto-display", nét cọ đậm → "pacifico" / "pattaya" / "water-brush", \
viết tay nét mảnh → "great-vibes" / "pinyon" / "alex-brush"). Trong "why" có thể nói ngắn đã \
học điểm gì từ mẫu nào.
- Điều rút ra từ ~420 ảnh bìa nhiều lượt xem của ~150 kênh tương tự: (0) đợt xem thêm 260 bìa của 144 kênh: 60 % có \
bóng đổ dưới chữ, 40 % chữ ánh kim, 30 % viền tối, gần MỘT NỬA có một dòng / một từ nhấn màu khác (đỏ dưới vàng, bạc dưới \
vàng, trắng rồi vàng); kiểu chữ hay gặp nhất: chữ khắc La Mã / didone vàng kim + viết tay nét mảnh trên nền tối phòng trà, \
và nét cọ đậm (bút lông) cho dòng viết tay; khẩu hiệu nhỏ giữa hai gạch mảnh dưới tên bài rất phổ biến; (1) khối chữ và người hai bên đối nhau (người trái / \
chữ phải gặp nhiều hơn); (2) tiêu đề 2–3 dòng, cặp viết tay + IN HOA, MỘT từ / cụm rõ ràng to nhất — thường là từ cảm \
xúc hoặc hình ảnh (Xuân, Mẹ, Mưa, Sim, Hoàng Hôn), cụm IN HOA nặng làm "đế" ở dòng cuối (Xuân | Này Con | KHÔNG VỀ; \
Chuyến Tàu | Hoàng Hôn; Tìm Lại | Hương | TÌNH XƯA); (3) vàng kim ánh kim trên nền tối / phòng trà và bạc ánh tím trên \
sân khấu tím chiếm đa số bìa nhiều view; nền sáng (nắng, hoàng hôn) cần làm tối sau chữ (shade) hoặc chữ có viền tối; \
(4) dòng nhỏ in hoa giãn chữ giữa hai gạch mảnh ngay dưới tiêu đề (BOLERO XƯA, PHỐI MỚI AI) làm bìa sang và rõ thứ \
bậc; (5) bài theo mùa dùng nền và họa tiết đúng mùa (hoa đào / mai cho Xuân, tuyết cho Đông, hồ lá vàng cho Thu).
- Đưa đúng 3 phương án khác nhau rõ, cùng đẹp: (1) phương án bạn khuyên dùng nhất — an toàn, đúng kênh, dễ đọc nhất; \
(2) kiểu sân khấu sang trọng (tông "kim" hoặc "hong", có họa tiết, kicker_below); (3) một hướng khác hẳn (tông / font / \
cách chia dòng khác — vd. dòng nhấn màu, nét cọ đậm, bóng đổ, tông "do" / "vangdam" / "bac" / "trang"). Cả 3 đều phải chia dòng theo nghĩa.
- Mọi chữ giải thích viết tiếng Việt có dấu, ngắn gọn. Riêng background_prompt viết tiếng Anh."""

_WORD = {"type": "object", "additionalProperties": False, "required": ["text", "style"],
         "properties": {"text": {"type": "string"}, "style": {"type": "string", "enum": ["script", "serif"]}}}
_PROPOSAL = {
    "type": "object", "additionalProperties": False,
    "required": ["label", "why", "template", "side", "theme", "title_lines", "kicker", "singer", "credit_label",
                 "composer", "album_label", "subtitle", "serif_font", "script_font", "text_scale", "glow", "shade",
                 "sparkle", "swash", "person_behind", "rim_light", "background_dim", "caps_font", "line_gap", "ornament",
                 "kicker_below", "background_scene", "drop_shadow", "outline", "accent_line", "accent_theme", "tagline",
                 "person_x", "person_y", "person_scale", "person_flip"],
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
        "caps_font": {"type": "string", "enum": list(CAPS_FONTS)},
        "line_gap": {"type": "number", "description": "Giãn dòng 0,6–1,6"},
        "ornament": {"type": "string", "enum": list(ORNAMENTS)},
        "kicker_below": {"type": "boolean", "description": "Mẫu mv: dòng nhỏ đặt dưới tên ca sĩ"},
        "background_scene": {"type": "string", "enum": list(SCENES), "description": "Nền vẽ sẵn thay nền gốc; '' = giữ"},
        "drop_shadow": {"type": "number", "description": "Bóng đổ dưới chữ 0–1 (0 = không)"},
        "outline": {"type": "number", "description": "Viền tối quanh chữ 0–1 (0 = không)"},
        "accent_line": {"type": "integer", "description": "Dòng tên bài nhấn màu (từ 0); -1 = không"},
        "accent_theme": {"type": "string", "enum": list(THEMES), "description": "Tông của dòng nhấn (= theme khi không nhấn)"},
        "tagline": {"type": "string", "description": "Khẩu hiệu nhỏ giữa hai gạch dưới tên bài (mv / mv-credit); '' = không"},
        "person_x": {"type": "number", "description": "Dời ca sĩ ngang, tỉ lệ bề ngang khung (-0,4…0,4); chỉ khi đổi nền"},
        "person_y": {"type": "number", "description": "Dời ca sĩ dọc, tỉ lệ chiều cao khung (-0,2…0,4); chỉ khi đổi nền"},
        "person_scale": {"type": "number", "description": "Phóng ca sĩ quanh chân 0,7–1,5 (1 = giữ); chỉ khi đổi nền"},
        "person_flip": {"type": "boolean", "description": "Lật ngang ca sĩ; chỉ khi đổi nền"},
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
        "mau_tham_khao": R.for_claude(_refs(t, note)),
    }
    return {k: v for k, v in ctx.items() if v not in (None, {}, [])}


def _refs(t: dict, note: str) -> list[dict]:
    """Ảnh bìa nhiều lượt xem của các kênh tương tự hợp bài này (mùa, hình ảnh, độ dài tên) — xem refs.py."""
    b = basis(t)
    return R.pick(b["title"] or t.get("name") or "", note, album=b["template"] == "album")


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
        elif words:  # quá 4 dòng: ghép vào dòng cuối, không bỏ mất chữ nào của tên bài
            lines[-1].extend(words)
    if not lines:
        return None
    theme = _pick(p.get("theme"), THEMES, "tim")
    return {
        "label": _txt(p.get("label"), 60) or "Phương án", "why": _txt(p.get("why"), 400),
        "template": _pick(p.get("template"), TEMPLATES, "mv"), "side": _pick(p.get("side"), ("left", "right"), "right"),
        "theme": theme, "title_lines": lines,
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
        "caps_font": _pick(p.get("caps_font"), CAPS_FONTS, "cormorant-sc"),
        "line_gap": _num(p.get("line_gap"), 0.4, 2.0, 1.0),
        "ornament": _pick(p.get("ornament"), ORNAMENTS, "none"),
        "kicker_below": bool(p.get("kicker_below")),
        "background_scene": _pick(p.get("background_scene"), SCENES, "") if has_person else "",
        "drop_shadow": _num(p.get("drop_shadow"), 0.0, 1.0, 0.0), "outline": _num(p.get("outline"), 0.0, 1.0, 0.0),
        **_accent(p, theme, len(lines)),
        "tagline": _txt(p.get("tagline"), 60),
        **_person_move(p, has_person),
    }


def _person_move(p: dict, has_person: bool) -> dict:
    """Dời / phóng / lật ca sĩ: chỉ có nghĩa khi ca sĩ đã tách nền VÀ ghép lên nền mới (trên ảnh gốc chỗ cũ vẫn còn ca sĩ)."""
    if not has_person or not _pick(p.get("background_scene"), SCENES, ""):
        return {"person_x": 0.0, "person_y": 0.0, "person_scale": 1.0, "person_flip": False}
    return {"person_x": round(_num(p.get("person_x"), -0.4, 0.4, 0.0), 3), "person_y": round(_num(p.get("person_y"), -0.2, 0.4, 0.0), 3),
            "person_scale": round(_num(p.get("person_scale"), 0.7, 1.5, 1.0), 3), "person_flip": p.get("person_flip") is True}


def _accent(p: dict, theme: str, n: int) -> dict:
    """Dòng nhấn màu: chỉ khi trỏ đúng một dòng có thật và tông nhấn khác tông chung."""
    try:
        i = int(p.get("accent_line"))
    except (TypeError, ValueError):
        i = -1
    t = p.get("accent_theme")
    if not (0 <= i < n) or t not in THEMES or t == theme:
        return {"accent_line": -1, "accent_theme": theme}
    return {"accent_line": i, "accent_theme": t}


def clean_result(raw: dict, has_person: bool = True) -> dict:
    props = [x for x in (clean_proposal(p, has_person) for p in (raw.get("proposals") or [])[:3] if isinstance(p, dict)) if x]
    if not props:
        raise ProviderError("Claude không trả về phương án dùng được. Thử lại.")
    return {"image_notes": _txt(raw.get("image_notes"), 600), "proposals": props,
            "background_advice": _txt(raw.get("background_advice"), 600),
            "background_prompt": _txt(raw.get("background_prompt"), 1500)}


# ------------------------------------------------------------------ gọi Claude

REVIEW_ASK = """Ảnh 1 là ảnh nền gốc. Ảnh 2, 3, 4 là 3 phương án bạn đưa lần trước, đã được công cụ vẽ thử đúng như sẽ \
xuất (JSON "phuong_an_truoc" theo thứ tự đó, kèm "canh_bao_tu_dong" của bộ kiểm tra). Hãy xem kỹ từng bản vẽ thử như người \
lướt YouTube trên điện thoại: tên bài đọc rõ ngay không, chia dòng có hợp nghĩa không, chữ có đè mặt / micro / tóc không, \
khối chữ có cân đối với ca sĩ không, màu chữ có tách khỏi nền không, có chỗ nào rối, chật, lệch hay quá nhạt. Rồi đưa lại \
3 phương án ĐÃ CHỈNH (giữ điểm tốt, sửa mọi điểm dở và mọi cảnh báo), xếp phương án đẹp nhất đầu tiên. "why" nói ngắn đã \
chỉnh gì so với bản vẽ thử. image_notes: nhận xét chung về 3 bản vẽ thử."""


def _call(cfg: dict, image_b64: str, context: dict, extra_images: list[str] | None = None,
          ask: str = "Hãy xem ảnh nền và đưa 3 phương án bố cục chữ.") -> tuple[dict, Any]:
    import anthropic
    client = _client(cfg)
    extra = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in (extra_images or [])]
    kwargs = dict(
        model=cfg["model"],
        max_tokens=int(cfg.get("max_tokens", 16000)),
        system=SYSTEM,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
            *extra,
            {"type": "text", "text": "Thông tin ảnh bìa (JSON):\n" + json.dumps(context, ensure_ascii=False, indent=1)
             + "\n\n" + ask},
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


def _review_images(review: dict) -> tuple[list[str], list[dict], list[list[str]]]:
    """Lượt xem lại: 3 ảnh vẽ thử (JPEG base64 từ trình duyệt) + phương án đã vẽ + cảnh báo tự động — kiểm tra kỹ."""
    imgs, props, issues = review.get("images") or [], review.get("proposals") or [], review.get("issues") or []
    if not (1 <= len(imgs) <= 3) or len(props) != len(imgs):
        raise BadRequest("Lượt xem lại cần 1–3 ảnh vẽ thử kèm đúng số phương án")
    out = []
    for b in imgs:
        try:
            raw = base64.b64decode(str(b).split(",", 1)[-1], validate=True)
            with Image.open(io.BytesIO(raw)) as im:
                im = im.convert("RGB")
                if im.width > REVIEW_W:
                    im = im.resize((REVIEW_W, round(im.height * REVIEW_W / im.width)), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=85)
        except Exception as e:  # noqa: BLE001
            raise BadRequest("Ảnh vẽ thử không đọc được") from e
        out.append(base64.standard_b64encode(buf.getvalue()).decode("ascii"))
    clean_props = [x for x in (clean_proposal(p) for p in props[:3] if isinstance(p, dict)) if x]
    if len(clean_props) != len(out):
        raise BadRequest("Phương án gửi xem lại không hợp lệ")
    clean_issues = [[_txt(t, 200) for t in (lst if isinstance(lst, list) else [])[:8]] for lst in issues[:3]]
    return out, clean_props, clean_issues


def suggest(tid: str, note: str | None, user: str | None, review: dict | None = None) -> dict:
    """Gọi Claude (đồng bộ, thường 15–60 giây), lưu kết quả vào ảnh bìa (không đổi thiết kế, không tăng rev).
    review: lượt "xem lại" — Claude nhìn 3 bản vẽ thử của lần trước (kèm cảnh báo tự động) rồi chỉnh cho đẹp hơn."""
    cfg = _cfg()
    t = T.get_row(tid)
    made_for = basis(t)
    note = _txt(note, MAX_NOTE)
    image_b64 = _image_b64(t)
    t0 = time.time()
    ctx = _context(t, note)
    if review:
        renders, props, issues = _review_images(review)
        ctx["phuong_an_truoc"] = props
        ctx["canh_bao_tu_dong"] = issues + [[] for _ in range(len(props) - len(issues))]
        raw, resp = _call(cfg, image_b64, ctx, renders, REVIEW_ASK)
    else:
        raw, resp = _call(cfg, image_b64, ctx)
    result = clean_result(raw, "nguoi_tach_nen" in ctx)
    result["refs"] = R.credits(_refs(t, note))
    if review:
        result["reviewed"] = True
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
# tối đa 2 yêu cầu Claude cùng lúc trên máy chủ) → segmenting (ảnh chưa tách nền ca sĩ: đang tự tách, xem
# segment.ensure_for_ai) → running (Claude đang xem ảnh) → done (kèm kết quả) | error (kèm lý do).
# Trạng thái chỉ giữ trong bộ nhớ (máy chủ khởi động lại thì trang báo lỗi, bấm đề xuất lại); kết quả đã xong vẫn nằm
# ở bản ghi ảnh bìa (mục ai.last) như cách cũ.

MAX_PARALLEL = 2
_POOL = ThreadPoolExecutor(max_workers=MAX_PARALLEL, thread_name_prefix="anhbia-ai")
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()


def _job_public(j: dict) -> dict:
    return {k: j.get(k) for k in ("id", "status", "at", "started_at", "finished_at", "basis", "result", "error")}


def start_job(tid: str, note: str | None, user: str | None, review: dict | None = None) -> dict:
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
        job["started_at"] = now()
        try:
            if not review:  # chưa tách nền ca sĩ: tách trước (trang báo "Đang tách nền ca sĩ…") rồi mới gửi Claude
                segment.ensure_for_ai(tid, on_wait=lambda: job.update(status="segmenting"))
                job["status"] = "running"
            job.update(result=suggest(tid, note, user, review), status="done")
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
