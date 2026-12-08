# -*- mode: python ; coding: utf-8 -*-
# Đóng gói app Ảnh bìa thành AnhBia.exe (thư mục dist/AnhBia/) bằng PyInstaller. Chạy trong anh-bia/:
#   pip install -r backend/requirements.txt pyinstaller
#   python desktop/make_icon.py                      # tạo desktop/anhbia.ico từ logo
#   pyinstaller --noconfirm desktop/anhbia.spec
# Bản Windows được build tự động trên GitHub Actions: .github/workflows/anh-bia-windows.yml
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

DESK = Path(SPECPATH)            # anh-bia/desktop
ROOT = DESK.parent               # anh-bia
ICON = DESK / "anhbia.ico"

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),                       # giao diện đã build
    (str(ROOT / "backend" / "anhbia" / "defaults"), "anhbia/defaults"),       # danh mục tên bài mặc định
    (str(ROOT / "config.example.toml"), "."),
]
if ICON.is_file():
    datas.append((str(ICON), "."))
datas += collect_data_files("cv2", includes=["data/*.xml"])  # bộ tìm mặt Haar của OpenCV

hiddenimports = (collect_submodules("anhbia") + collect_submodules("uvicorn")
                 + ["onnxruntime", "anthropic", "multipart", "python_multipart"])

a = Analysis(
    [str(DESK / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    binaries=collect_dynamic_libs("onnxruntime"),
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "pytest", "IPython", "pandas", "scipy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AnhBia",
    console=False,               # không hiện cửa sổ dòng lệnh; nhật ký ở %LOCALAPPDATA%\AnhBia\anhbia.log
    icon=str(ICON) if ICON.is_file() else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="AnhBia")
