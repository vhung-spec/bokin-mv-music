"""Kiểm tra máy chủ ComfyUI (GPU) có chạy được các workflow BOKIN đã cấu hình hay không.

Lấy /object_info của máy chủ rồi soát từng workflow: loại node, đầu vào, kiểu nối, giá trị cho phép,
tên file model có trên máy chủ. Không tạo ảnh/video, không tốn GPU.

Ví dụ:
  python tools/check_comfyui.py --url http://10.0.0.5:8188
  python tools/check_comfyui.py --config config.toml            # dùng url trong [image.comfyui]/[video.comfyui]
  python tools/check_comfyui.py --url http://127.0.0.1:8188 --all   # thêm mọi file trong workflows/comfyui/
  python tools/check_comfyui.py --object-info object_info.json --all  # soát offline với object_info đã lưu

Mã thoát: 0 = không có lỗi; 1 = có lỗi hoặc không kết nối được (cảnh báo chỉ tính là lỗi khi dùng --strict).
"""
from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from bokin.config import DEFAULTS, _merge  # noqa: E402
from bokin.providers.comfy_check import check_server, validate_files, workflows_from_config  # noqa: E402

LEVEL = {"error": "LỖI", "warning": "CẢNH BÁO"}


def load_config(path: Path | None) -> tuple[dict, str]:
    if path is None:
        path = ROOT / "config.toml"
        if not path.exists():
            return _merge(DEFAULTS, {}), "cấu hình mặc định (không thấy config.toml)"
    if not path.exists():
        raise SystemExit(f"Không thấy file cấu hình {path}")
    return _merge(DEFAULTS, tomllib.loads(path.read_text(encoding="utf-8"))), str(path)


def rel(p: str | Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def print_workflows(results: dict, strict: bool) -> tuple[int, int, bool]:
    n_err = n_warn = 0
    for name, w in results.items():
        errs = [i for i in w["issues"] if i["level"] == "error"]
        warns = [i for i in w["issues"] if i["level"] != "error"]
        n_err += len(errs)
        n_warn += len(warns)
        bad = errs or (strict and warns)
        tag = "LỖI " if bad else ("ỔN* " if warns else "ỔN  ")
        extra = f" — {len(errs)} lỗi, {len(warns)} cảnh báo" if w["issues"] else ""
        print(f"  [{tag}] {name}: {rel(w['path'])}{extra}")
        for i in errs + warns:
            print(f"         - {LEVEL.get(i['level'], i['level'])}: {i['message']}")
    return n_err, n_warn, any(not w["ok"] for w in results.values())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Kiểm tra workflow ComfyUI của BOKIN MV Studio với máy chủ ComfyUI thật.")
    ap.add_argument("--url", help="Địa chỉ ComfyUI, vd http://10.0.0.5:8188 (mặc định: url trong config)")
    ap.add_argument("--config", type=Path, help="File config.toml (mặc định: config.toml ở thư mục gốc repo)")
    ap.add_argument("--all", action="store_true", help="Soát thêm mọi file .json trong workflows/comfyui/")
    ap.add_argument("--object-info", type=Path, help="Soát offline với file object_info.json đã lưu (không kết nối)")
    ap.add_argument("--strict", action="store_true", help="Coi cảnh báo là lỗi")
    ap.add_argument("--json", action="store_true", help="In kết quả dạng JSON")
    ap.add_argument("--timeout", type=float, default=20.0)
    args = ap.parse_args(argv)

    cfg, cfg_name = load_config(args.config)
    configured = workflows_from_config(cfg, ROOT)
    if args.all:
        known = {Path(w["path"]).resolve() for w in configured.values()}
        for p in sorted((ROOT / "workflows" / "comfyui").glob("*.json")):
            if p.resolve() not in known:
                configured[f"file:{p.name}"] = {"url": None, "path": p, "values": {}}
    if not configured:
        print("Không có workflow ComfyUI nào trong cấu hình.")
        return 1

    # nhóm theo máy chủ: --url ghi đè mọi url trong config
    groups: dict[str, dict[str, dict]] = {}
    default_url = args.url or next((w["url"] for w in configured.values() if w["url"]), "http://127.0.0.1:8188")
    for name, w in configured.items():
        groups.setdefault((args.url or w["url"] or default_url).rstrip("/"), {})[name] = w

    print(f"Cấu hình: {cfg_name}")
    all_ok = True
    report = []
    total_err = total_warn = 0
    for url, wfs in groups.items():
        paths = {n: w["path"] for n, w in wfs.items()}
        values = {n: w["values"] for n, w in wfs.items()}
        if args.object_info:
            oi = json.loads(args.object_info.read_text(encoding="utf-8"))
            res = {"url": str(args.object_info), "connected": True, "error": None, "comfyui_version": None,
                   "device": None, "node_count": len(oi), "workflows": validate_files(oi, paths, values)}
            res["ok"] = all(w["ok"] for w in res["workflows"].values())
            print(f"\nSoát offline với {args.object_info} ({len(oi)} loại node)")
        else:
            res = check_server(url, paths, timeout=args.timeout, values=values)
            if not res["connected"]:
                print(f"\n[LỖI] {res['error']}")
                print("      Kiểm tra: ComfyUI đã chạy chưa, đúng cổng chưa, đường hầm SSH/mạng LAN có thông không.")
                all_ok = False
                report.append(res)
                continue
            print(f"\nMáy chủ {url}: ComfyUI {res['comfyui_version'] or '?'}, thiết bị {res['device'] or '?'}, "
                  f"{res['node_count']} loại node")
        n_err, n_warn, bad = print_workflows(res["workflows"], args.strict)
        total_err += n_err
        total_warn += n_warn
        all_ok = all_ok and not bad and not (args.strict and n_warn)
        report.append(res)

    if any(i["code"] == "value_not_in_list" and "models/" in i["message"]
           for r in report for w in r.get("workflows", {}).values() for i in w["issues"]):
        print("\nGợi ý: thiếu file model — chạy deploy/gpu/setup_comfyui.sh trên máy GPU (xem deploy/gpu/README.md).")
    print(f"\nKết quả: {'ĐẠT' if all_ok else 'CHƯA ĐẠT'} — {total_err} lỗi, {total_warn} cảnh báo.")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
