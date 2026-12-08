"""Tạo desktop/anhbia.ico (biểu tượng AnhBia.exe) từ logo mặc định của kênh: nền tròn tối, logo ở giữa."""
from pathlib import Path

from PIL import Image, ImageDraw

DESK = Path(__file__).resolve().parent
LOGO = DESK.parent / "frontend" / "public" / "brand" / "logo-mac-dinh.png"

S = 256
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(im).ellipse((4, 4, S - 4, S - 4), fill=(28, 20, 58, 255))
logo = Image.open(LOGO).convert("RGBA")
logo.thumbnail((int(S * 0.72), int(S * 0.72)), Image.LANCZOS)
im.alpha_composite(logo, ((S - logo.width) // 2, (S - logo.height) // 2))
im.save(DESK / "anhbia.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("Đã tạo", DESK / "anhbia.ico")
