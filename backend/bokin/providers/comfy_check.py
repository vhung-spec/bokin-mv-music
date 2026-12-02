"""Kiểm tra workflow ComfyUI (định dạng API) với máy chủ ComfyUI thật.

`validate_workflow()` so workflow với `/object_info` của máy chủ (danh sách node, đầu vào, kiểu và
giá trị cho phép — gồm cả tên file model có trên máy chủ). Kiểm tra chặt hơn chính ComfyUI ở vài
chỗ: ComfyUI bỏ qua đầu vào lạ và không kiểm tra khóa của "dynamic combo" (vd. `SaveVideo.format`).

Placeholder dạng "{{TEN}}" (xem `fill_workflow` trong remote.py) được coi là hợp lệ cho mọi đầu vào:
ứng dụng sẽ điền giá trị thật lúc gửi.

Mỗi vấn đề là một dict: {"level": "error"|"warning", "code", "node", "class_type", "input", "message"}.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import httpx

# Placeholder mà ứng dụng điền (remote.py: ComfyImageProvider / ComfyVideoProvider; AUDIO cho workflow S2V).
KNOWN_PLACEHOLDERS = frozenset({"PROMPT", "NEGATIVE", "SEED", "WIDTH", "HEIGHT", "IMAGE", "IMAGE_1", "IMAGE_2",
                                "IMAGE_3", "FRAMES", "FPS", "AUDIO"})

# Thư mục model tương ứng với đầu vào chọn file của các node nạp model (để gợi ý khi thiếu file).
MODEL_FOLDERS = {
    ("UNETLoader", "unet_name"): "diffusion_models",
    ("CLIPLoader", "clip_name"): "text_encoders",
    ("DualCLIPLoader", "clip_name1"): "text_encoders",
    ("DualCLIPLoader", "clip_name2"): "text_encoders",
    ("VAELoader", "vae_name"): "vae",
    ("AudioEncoderLoader", "audio_encoder_name"): "audio_encoders",
    ("LoraLoaderModelOnly", "lora_name"): "loras",
    ("LoraLoader", "lora_name"): "loras",
    ("CLIPVisionLoader", "clip_name"): "clip_vision",
    ("CheckpointLoaderSimple", "ckpt_name"): "checkpoints",
}

_EXACT_PH = re.compile(r"^\{\{([A-Za-z0-9_]+)\}\}$")  # khớp đúng cách fill_workflow nhận placeholder
_ANY_PH = re.compile(r"\{\{([A-Za-z0-9_]+)\}\}")
_OPTIONAL_IMAGE = re.compile(r"^IMAGE_\d+$")  # fill_workflow xóa node khi thiếu ảnh này

_DYN_COMBO = "COMFY_DYNAMICCOMBO_V3"
_AUTOGROW = "COMFY_AUTOGROW_V3"
_LENIENT_DYNAMIC = ("COMFY_DYNAMICGROUP_V3", "COMFY_DYNAMICSLOT_V3")
_ANY_TYPES = ("*", "COMFY_MATCHTYPE_V3")
_LINK_ONLY_HINT = "cần nối từ node khác"


def _issue(level: str, code: str, message: str, node: str | None = None, class_type: str | None = None,
           input_name: str | None = None) -> dict:
    return {"level": level, "code": code, "node": node, "class_type": class_type, "input": input_name,
            "message": message}


def _where(nid: str, ct: str | None, name: str | None = None) -> str:
    s = f"Node {nid}" + (f" ({ct})" if ct else "")
    return s + (f", đầu vào '{name}'" if name else "")


def _spec_type(spec: Any) -> Any:
    return spec[0] if isinstance(spec, (list, tuple)) and spec else None


def _spec_extra(spec: Any) -> dict:
    return spec[1] if isinstance(spec, (list, tuple)) and len(spec) > 1 and isinstance(spec[1], dict) else {}


def _norm_type(t: Any) -> Any:
    return "COMBO" if isinstance(t, list) else t


def types_compatible(received: Any, expected: Any) -> bool:
    """Giống comfy_execution.validation.validate_node_input (chế độ không chặt)."""
    r, e = _norm_type(received), _norm_type(expected)
    if r == e:
        return True
    if r in _ANY_TYPES or e in _ANY_TYPES:
        return True
    if not isinstance(r, str) or not isinstance(e, str):
        return False
    rs = {t.strip() for t in r.split(",")}
    es = {t.strip() for t in e.split(",")}
    if "*" in rs or "*" in es:
        return True
    return bool(rs & es)


def _expand_inputs(input_def: dict, live: dict, prefix: str = "") -> tuple[dict[str, tuple[bool, Any]], list[str]]:
    """Trả về ({tên đầu vào đầy đủ: (bắt buộc?, spec)}, [tiền tố chấp nhận lỏng]).

    Mở rộng đầu vào động V3 giống comfy_api.latest._io.parse_class_inputs: dynamic combo dùng tên
    lồng nhau "cha.con" theo khóa đã chọn; autogrow sinh "cha.ten_i".
    """
    specs: dict[str, tuple[bool, Any]] = {}
    lenient: list[str] = []
    for cat in ("required", "optional"):
        for name, spec in (input_def.get(cat) or {}).items():
            full = prefix + name
            t = _spec_type(spec)
            extra = _spec_extra(spec)
            if t == _DYN_COMBO:
                specs[full] = (cat == "required", spec)
                key = live.get(full)
                if isinstance(key, str) and _ANY_PH.search(key):
                    lenient.append(full + ".")
                    continue
                for opt in extra.get("options", []):
                    if isinstance(opt, dict) and opt.get("key") == key:
                        sub, sub_len = _expand_inputs(opt.get("inputs") or {}, live, full + ".")
                        specs.update(sub)
                        lenient.extend(sub_len)
                        break
                else:
                    lenient.append(full + ".")  # khóa sai đã báo riêng; không báo dồn các đầu vào con
            elif t == _AUTOGROW:
                tmpl = extra.get("template") or {}
                if "names" in tmpl:
                    names = list(tmpl.get("names") or [])
                else:
                    names = [f"{tmpl.get('prefix', '')}{i}" for i in range(int(tmpl.get("max", 0)))]
                mn = int(tmpl.get("min", 0))
                t_spec, t_required = None, True
                for t_cat, d in (tmpl.get("input") or {}).items():
                    if d:
                        t_spec, t_required = next(iter(d.values())), t_cat == "required"
                        break
                if t_spec is None:
                    lenient.append(full + ".")
                    continue
                for i, nm in enumerate(names):
                    specs[f"{full}.{nm}"] = (i < mn and t_required, t_spec)
            elif t in _LENIENT_DYNAMIC:
                specs[full] = (False, spec)
                lenient.append(full + ".")
            else:
                specs[full] = (cat == "required", spec)
    return specs, lenient


def _fill_known(workflow: dict, values: dict) -> dict:
    """Thay các placeholder đứng riêng có trong `values` (giữ nguyên placeholder ảnh/âm thanh còn thiếu)."""
    wf = copy.deepcopy(workflow)
    for node in wf.values():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            continue
        for k, v in list(node["inputs"].items()):
            if isinstance(v, str):
                m = _EXACT_PH.match(v.strip())
                if m and m.group(1) in values:
                    node["inputs"][k] = values[m.group(1)]
    return wf


def _check_literal(nid: str, ct: str, name: str, val: Any, spec: Any, issues: list[dict]) -> None:
    t = _spec_type(spec)
    extra = _spec_extra(spec)
    where = _where(nid, ct, name)
    if isinstance(val, dict) and "__value__" in val:
        val = val["__value__"]

    if isinstance(t, list) or t == "COMBO":
        options = t if isinstance(t, list) else extra.get("options", [])
        vals = val if (extra.get("multiselect") and isinstance(val, list)) else [val]
        bad = [v for v in vals if v not in options]
        if bad:
            folder = MODEL_FOLDERS.get((ct, name))
            if folder:
                hint = (f" Máy chủ chưa có file model này trong models/{folder}/ "
                        f"(đang có: {', '.join(map(str, options)) or 'không có file nào'}).")
            elif extra.get("image_upload") or extra.get("audio_upload") or extra.get("video_upload"):
                hint = " File chưa có trong thư mục input của ComfyUI (cần tải lên trước, hoặc dùng placeholder)."
            elif len(options) <= 12:
                hint = f" Giá trị cho phép: {', '.join(map(repr, options))}."
            else:
                hint = f" Danh sách cho phép có {len(options)} giá trị (xem trong giao diện ComfyUI)."
            issues.append(_issue("error", "value_not_in_list",
                                 f"{where}: giá trị {', '.join(map(repr, bad))} không có trong danh sách cho phép.{hint}",
                                 nid, ct, name))
        return

    if t == _DYN_COMBO:
        keys = [o.get("key") for o in extra.get("options", []) if isinstance(o, dict)]
        if val not in keys:
            issues.append(_issue("error", "value_not_in_list",
                                 f"{where}: giá trị {val!r} không hợp lệ. Giá trị cho phép: {', '.join(map(repr, keys))}.",
                                 nid, ct, name))
        return

    if t in ("INT", "FLOAT"):
        if isinstance(val, bool) or not isinstance(val, (int, float, str)):
            ok = False
        else:
            try:
                num = int(val) if t == "INT" else float(val)
                ok = True
            except (TypeError, ValueError):
                ok = False
        if not ok:
            issues.append(_issue("error", "invalid_value_type",
                                 f"{where}: {val!r} không đổi được sang kiểu {t}.", nid, ct, name))
            return
        lo, hi = extra.get("min"), extra.get("max")
        if lo is not None and num < lo:
            issues.append(_issue("error", "value_out_of_range", f"{where}: {num} nhỏ hơn mức tối thiểu {lo}.",
                                 nid, ct, name))
        elif hi is not None and num > hi:
            issues.append(_issue("error", "value_out_of_range", f"{where}: {num} lớn hơn mức tối đa {hi}.",
                                 nid, ct, name))
        step = extra.get("step")
        if t == "INT" and isinstance(step, int) and step > 1 and (num - (lo or 0)) % step:
            issues.append(_issue("warning", "value_not_on_step",
                                 f"{where}: {num} không theo bước {step}"
                                 + (f" (tính từ {lo})" if lo else "") + " — model có thể cắt/lệch khung hình.",
                                 nid, ct, name))
        return

    if t in ("STRING", "BOOLEAN"):
        return

    # Kiểu dữ liệu nối (MODEL, IMAGE, LATENT, ...) mà lại nhận giá trị cố định
    issues.append(_issue("error", "link_required",
                         f"{where}: kiểu {t} {_LINK_ONLY_HINT}, không nhận giá trị cố định {val!r}.", nid, ct, name))


def validate_workflow(workflow: dict, object_info: dict, values: dict | None = None,
                      placeholders: frozenset[str] | set[str] = KNOWN_PLACEHOLDERS) -> list[dict]:
    """Kiểm tra một workflow (định dạng API) với /object_info. Trả về danh sách vấn đề (rỗng = hợp lệ).

    `values`: nếu có, điền trước các placeholder số/chữ (vd. WIDTH/HEIGHT/FPS từ config) để kiểm tra cả
    giới hạn min/max/bước của giá trị thật. Placeholder ảnh/âm thanh vẫn được coi là hợp lệ.
    """
    issues: list[dict] = []
    if not isinstance(workflow, dict):
        return [_issue("error", "invalid_workflow", "Workflow phải là một object JSON.")]
    if "nodes" in workflow and "links" in workflow:
        return [_issue("error", "ui_format",
                       "Đây là workflow định dạng giao diện (UI). Trong ComfyUI hãy dùng Workflow → Export (API).")]
    if values:
        workflow = _fill_known(workflow, values)

    nodes: dict[str, dict] = {}
    for nid, node in workflow.items():
        if nid == "_comment":
            continue
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str):
            issues.append(_issue("error", "invalid_node", f"Node {nid}: thiếu 'class_type' hoặc không phải object node.",
                                 str(nid)))
            continue
        nodes[str(nid)] = node
    if not nodes:
        issues.append(_issue("error", "invalid_workflow", "Workflow không có node nào."))
        return issues

    removable = set()  # node bị fill_workflow xóa khi thiếu ảnh tham chiếu tùy chọn
    for nid, node in nodes.items():
        for v in (node.get("inputs") or {}).values():
            if isinstance(v, str):
                m = _EXACT_PH.match(v.strip())
                if m and _OPTIONAL_IMAGE.match(m.group(1)):
                    removable.add(nid)

    has_output = False
    for nid, node in nodes.items():
        ct = node["class_type"]
        info = object_info.get(ct)
        if info is None:
            issues.append(_issue("error", "unknown_class",
                                 f"Node {nid}: máy chủ ComfyUI không có loại node '{ct}' "
                                 "(ComfyUI quá cũ hoặc thiếu custom node).", nid, ct))
            continue
        if info.get("output_node"):
            has_output = True
        if info.get("deprecated"):
            issues.append(_issue("warning", "deprecated_node", f"Node {nid}: loại node '{ct}' đã bị đánh dấu lỗi thời.",
                                 nid, ct))
        inputs = node.get("inputs", {})
        if not isinstance(inputs, dict):
            issues.append(_issue("error", "invalid_node", f"Node {nid} ({ct}): 'inputs' phải là object.", nid, ct))
            continue
        input_def = info.get("input") or {}
        specs, lenient = _expand_inputs(input_def, inputs)
        hidden = set((input_def.get("hidden") or {}).keys())

        for name, (required, spec) in specs.items():
            if not required or name in inputs:
                continue
            if _spec_type(spec) == _DYN_COMBO and "." in name:
                # ComfyUI không tự kiểm tra dynamic combo lồng nhau; node thường tự lấy mặc định
                issues.append(_issue("warning", "missing_nested_input",
                                     f"{_where(nid, ct)}: thiếu đầu vào con '{name}' (ComfyUI sẽ dùng mặc định của node, "
                                     "nên khai báo rõ).", nid, ct, name))
            else:
                issues.append(_issue("error", "missing_input", f"{_where(nid, ct)}: thiếu đầu vào bắt buộc '{name}'.",
                                     nid, ct, name))

        for name, val in inputs.items():
            spec_entry = specs.get(name)
            if spec_entry is None:
                if name in hidden or any(name.startswith(p) for p in lenient):
                    continue
                issues.append(_issue("error", "unknown_input",
                                     f"{_where(nid, ct)}: không có đầu vào tên '{name}' (ComfyUI sẽ bỏ qua — sai tên "
                                     "hoặc phiên bản ComfyUI khác).", nid, ct, name))
                continue
            spec = spec_entry[1]
            t = _spec_type(spec)
            extra = _spec_extra(spec)
            where = _where(nid, ct, name)
            if extra.get("hidden") or extra.get("deprecated"):
                issues.append(_issue("warning", "deprecated_input",
                                     f"{where}: đầu vào cũ/ẩn, chỉ còn để tương thích ngược.", nid, ct, name))

            if isinstance(val, list):
                if len(val) != 2:
                    issues.append(_issue("error", "bad_link",
                                         f"{where}: liên kết phải có dạng [\"id_node\", số_thứ_tự_đầu_ra].", nid, ct, name))
                    continue
                src, slot = val
                if not isinstance(src, str) or src not in nodes:
                    issues.append(_issue("error", "link_missing_node",
                                         f"{where}: nối tới node {src!r} không tồn tại trong workflow.", nid, ct, name))
                    continue
                src_ct = nodes[src]["class_type"]
                src_info = object_info.get(src_ct)
                if src_info is None:
                    continue  # đã báo unknown_class
                outs = src_info.get("output") or []
                if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot < len(outs):
                    issues.append(_issue("error", "link_bad_output",
                                         f"{where}: node {src} ({src_ct}) không có đầu ra số {slot!r} "
                                         f"(chỉ có {len(outs)} đầu ra).", nid, ct, name))
                    continue
                if not types_compatible(outs[slot], t):
                    issues.append(_issue("error", "type_mismatch",
                                         f"{where}: cần kiểu {_norm_type(t)} nhưng nhận {_norm_type(outs[slot])} "
                                         f"từ node {src} ({src_ct}).", nid, ct, name))
                    continue
                if src in removable and spec_entry[0]:
                    issues.append(_issue("warning", "optional_image_required_link",
                                         f"{where}: là đầu vào bắt buộc nhưng nối từ node ảnh tùy chọn {src} — khi thiếu "
                                         "ảnh đó, ứng dụng xóa node và workflow sẽ hỏng.", nid, ct, name))
                continue

            if isinstance(val, str) and "{{" in val:
                found = _ANY_PH.findall(val)
                unknown = [p for p in found if p not in placeholders]
                if unknown:
                    issues.append(_issue("error", "unknown_placeholder",
                                         f"{where}: placeholder {', '.join('{{' + p + '}}' for p in unknown)} "
                                         "không được ứng dụng điền.", nid, ct, name))
                if not _EXACT_PH.match(val.strip()) and t != "STRING":
                    issues.append(_issue("error", "placeholder_not_alone",
                                         f"{where}: kiểu {_norm_type(t)} chỉ nhận placeholder đứng riêng "
                                         "(vd. \"{{WIDTH}}\").", nid, ct, name))
                if not found:
                    issues.append(_issue("warning" if t == "STRING" else "error", "bad_placeholder",
                                         f"{where}: chuỗi {val!r} có '{{{{' nhưng không phải placeholder hợp lệ.",
                                         nid, ct, name))
                continue

            _check_literal(nid, ct, name, val, spec, issues)

    # Wan2.2 S2V: WanSoundImageToVideo khớp âm thanh theo 16 khung/giây (comfy_extras/nodes_wan.py, fps=16)
    if any(n["class_type"] == "WanSoundImageToVideo" for n in nodes.values()):
        for nid, node in nodes.items():
            fps = (node.get("inputs") or {}).get("fps")
            if node["class_type"] == "CreateVideo" and isinstance(fps, (int, float)) and float(fps) != 16.0:
                issues.append(_issue("warning", "s2v_fps",
                                     f"{_where(nid, 'CreateVideo', 'fps')}: Wan2.2 S2V khớp âm thanh theo 16 khung/giây, "
                                     f"fps = {fps} sẽ làm lệch khẩu hình (dùng 16).", nid, "CreateVideo", "fps"))

    if not has_output and not any(i["code"] == "unknown_class" for i in issues):
        issues.append(_issue("error", "no_output_node",
                             "Workflow không có node xuất kết quả (SaveImage / SaveVideo ...), ComfyUI sẽ từ chối."))

    # vòng lặp phụ thuộc
    state: dict[str, int] = {}

    def visit(n: str, stack: list[str]) -> list[str] | None:
        state[n] = 1
        for v in (nodes[n].get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] in nodes:
                if state.get(v[0]) == 1:
                    return stack + [n, v[0]]
                if v[0] not in state:
                    cyc = visit(v[0], stack + [n])
                    if cyc:
                        return cyc
        state[n] = 2
        return None

    for n in nodes:
        if n not in state:
            cyc = visit(n, [])
            if cyc:
                issues.append(_issue("error", "dependency_cycle",
                                     f"Vòng lặp phụ thuộc giữa các node: {' -> '.join(cyc)}.", cyc[-1]))
                break
    return issues


def has_errors(issues: list[dict]) -> bool:
    return any(i.get("level") == "error" for i in issues)


def validate_files(object_info: dict, workflows: dict[str, Path], values: dict[str, dict] | None = None) -> dict:
    """Kiểm tra nhiều file workflow với một object_info. Trả về {tên: {"path", "ok", "issues"}}."""
    out: dict[str, dict] = {}
    for name, path in workflows.items():
        path = Path(path)
        entry: dict[str, Any] = {"path": str(path), "ok": False, "issues": []}
        if not path.exists():
            entry["issues"].append(_issue("error", "file_missing", f"Không thấy file workflow {path}."))
        else:
            try:
                wf = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                entry["issues"].append(_issue("error", "invalid_json", f"File {path.name} không phải JSON hợp lệ: {e}"))
            else:
                entry["issues"] = validate_workflow(wf, object_info, values=(values or {}).get(name))
        entry["ok"] = not has_errors(entry["issues"])
        out[name] = entry
    return out


def check_server(url: str, workflows: dict[str, Path], timeout: float = 20.0,
                 values: dict[str, dict] | None = None) -> dict:
    """Kết nối máy chủ ComfyUI, lấy /object_info và kiểm tra từng workflow.

    Trả về {"url", "ok", "connected", "error", "comfyui_version", "device", "node_count", "workflows": {...}}.
    """
    url = url.rstrip("/")
    res: dict[str, Any] = {"url": url, "ok": False, "connected": False, "error": None, "comfyui_version": None,
                           "device": None, "node_count": 0, "workflows": {}}
    try:
        with httpx.Client(timeout=timeout) as c:
            try:
                st = c.get(f"{url}/system_stats").json()
                res["comfyui_version"] = (st.get("system") or {}).get("comfyui_version")
                dev = (st.get("devices") or [{}])[0]
                res["device"] = dev.get("name")
            except (httpx.HTTPError, ValueError):
                pass
            r = c.get(f"{url}/object_info")
            if r.status_code != 200:
                res["error"] = f"ComfyUI ở {url} trả lỗi {r.status_code} khi lấy /object_info."
                return res
            object_info = r.json()
    except httpx.HTTPError as e:
        res["error"] = f"Không kết nối được ComfyUI ở {url} ({type(e).__name__}: {e})."
        return res
    except ValueError:
        res["error"] = f"{url}/object_info không trả JSON — địa chỉ này có phải ComfyUI không?"
        return res
    res["connected"] = True
    res["node_count"] = len(object_info)
    res["workflows"] = validate_files(object_info, workflows, values)
    res["ok"] = all(w["ok"] for w in res["workflows"].values())
    return res


def workflows_from_config(cfg: dict, root: Path) -> dict[str, dict]:
    """Lấy các workflow ComfyUI khai báo trong config (dict đã gộp mặc định).

    Trả về {"image.workflow": {"url", "path", "values"}, ...}; `values` là giá trị thật từ config dùng để
    kiểm tra min/max (WIDTH, HEIGHT, FPS, FRAMES=max_frames). Workflow phụ `workflow_<ten>` (vd. workflow_lipsync)
    dùng `<ten>_width`, `<ten>_height`, `<ten>_fps`, `<ten>_max_frames` nếu có, nếu không thì dùng giá trị chung.
    """
    out: dict[str, dict] = {}
    params = (("width", "WIDTH"), ("height", "HEIGHT"), ("fps", "FPS"), ("max_frames", "FRAMES"))
    for service in ("image", "video"):
        sec = ((cfg.get(service) or {}).get("comfyui")) or {}
        for key, rel in sec.items():
            if not (key.startswith("workflow") and isinstance(rel, str) and rel):
                continue
            suffix = key[len("workflow_"):] if key.startswith("workflow_") else ""
            vals: dict[str, Any] = {"SEED": 0}
            for name, ph in params:
                if service == "image" and ph in ("FPS", "FRAMES"):
                    continue
                v = sec.get(f"{suffix}_{name}") if suffix else None
                v = v if isinstance(v, (int, float)) else sec.get(name)
                if isinstance(v, (int, float)):
                    vals[ph] = int(v)
            p = Path(rel)
            out[f"{service}.{key}"] = {"url": sec.get("url", "http://127.0.0.1:8188"),
                                       "path": p if p.is_absolute() else root / p, "values": vals}
    return out
