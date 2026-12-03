"""Bộ dựng Premiere mở ở máy Windows khác: script nối lại media (ASCII, CRLF) + quy tắc viết lại <pathurl>.

PowerShell không chạy được ở máy kiểm thử Linux: ở đây kiểm tra cùng biểu thức chính quy (.NET và Python giống nhau
cho mẫu này) trên một bộ dựng thật; chạy thật NOI_LAI_MEDIA.bat trên Windows là bước nghiệm thu còn chờ.
"""
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote

from PIL import Image

from bokin import render

PAT = r"<pathurl>[^<]*/([^/<]+)</pathurl>"


def test_kit_relink(tmp_path):
    img = tmp_path / "anh cảnh.png"
    Image.new("RGB", (1920, 1080), (90, 60, 40)).save(img)
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=24:d=2", "-pix_fmt", "yuv420p",
                    str(clip)], check=True)
    audio = tmp_path / "nhac.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=4", str(audio)], check=True)
    rows = [{"index": 1, "scene_id": "sc_a", "label": "Dạo", "kind": "image", "path": str(img), "source_in": 0, "source_out": 2,
             "tl_in": 0, "tl_out": 2, "fit": "", "lyrics": ""},
            {"index": 2, "scene_id": "sc_b", "label": "Câu 1", "kind": "clip", "path": str(clip), "source_in": 0, "source_out": 2,
             "tl_in": 2, "tl_out": 4, "fit": "", "lyrics": "Chiều nay mẹ đứng", "pre_pad": 2, "lipsync_offset": 2}]
    out = tmp_path / "kit thử"
    z = render.premiere_package(rows, audio, out, 24, "MV thử")
    names = zipfile.ZipFile(z).namelist()
    assert any(n.endswith("NOI_LAI_MEDIA.bat") for n in names) and any(n.endswith("noi_lai_media_windows.ps1") for n in names)
    for f in ("noi_lai_media_windows.ps1", "NOI_LAI_MEDIA.bat"):
        b = (out / f).read_bytes()
        assert all(c < 128 for c in b) and b"\r\n" in b and b"\n" not in b.replace(b"\r\n", b"")
    ps1 = (out / "noi_lai_media_windows.ps1").read_text()
    assert PAT in ps1  # script dùng đúng mẫu được kiểm tra dưới đây

    xml = (out / "timeline_premiere.xml").read_text(encoding="utf-8")
    ET.fromstring(xml)
    win_dir = r"D:\Dự án\MV thử\kit thử"
    base = "file://localhost/" + "/".join(quote(p, safe="") for p in win_dir.replace("\\", "/").split("/"))
    new, n = re.subn(PAT, lambda m: f"<pathurl>{base}/{m.group(1)}</pathurl>", xml)
    assert n == 3  # nhạc gốc + ảnh + clip
    root = ET.fromstring(new)
    paths = [e.text for e in root.iter("pathurl")]
    assert all(p.startswith("file://localhost/D%3A/D%E1%BB%B1%20%C3%A1n/") for p in paths)
    for p in paths:
        assert (out / unquote(p.rsplit("/", 1)[1])).exists(), p
    # cảnh hát nhép dịch +2 khung: clip vào muộn 2 khung, tốc độ giữ nguyên (out - in == end - start)
    ci = root.findall(".//video//clipitem")[1]
    st, en, i, o = (int(ci.find(k).text) for k in ("start", "end", "in", "out"))
    assert st == 2 * 24 + 2 and en == 4 * 24 and o - i == en - st
