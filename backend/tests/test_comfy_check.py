"""Kiểm tra bộ soát workflow ComfyUI (bokin.providers.comfy_check).

Fixture `fixtures/comfy_object_info.json` được trích từ GET /object_info của ComfyUI 0.47.0 thật (commit 501d2bcd,
chạy `--cpu` với file model rỗng đúng tên thật), chỉ giữ các node mà workflows/comfyui/*.json dùng, bỏ tooltip.
"""
import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bokin.providers.comfy_check import (check_server, has_errors, types_compatible, validate_files,
                                         validate_workflow, workflows_from_config)
from bokin.providers.remote import fill_workflow

ROOT = Path(__file__).resolve().parents[2]
WF_DIR = ROOT / "workflows" / "comfyui"
FIXTURE = Path(__file__).parent / "fixtures" / "comfy_object_info.json"
SHIPPED = ["qwen_image_t2i.json", "qwen_image_edit_2509_refs.json", "wan22_ti2v_5b_i2v.json", "wan22_s2v_lipsync.json"]


@pytest.fixture(scope="module")
def oi() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def load(name: str) -> dict:
    return json.loads((WF_DIR / name).read_text(encoding="utf-8"))


def codes(issues: list[dict]) -> set[str]:
    return {i["code"] for i in issues}


# ------------------------------------------------------------------ workflow đi kèm phải sạch

@pytest.mark.parametrize("name", SHIPPED)
def test_shipped_workflows_validate_clean(oi, name):
    wf = load(name)
    assert isinstance(wf.get("_comment"), str) and "models/" in wf["_comment"]
    assert validate_workflow(wf, oi) == []


@pytest.mark.parametrize("name,values", [
    ("qwen_image_t2i.json", {"PROMPT": "p", "NEGATIVE": " ", "SEED": 7, "WIDTH": 1664, "HEIGHT": 928}),
    ("qwen_image_edit_2509_refs.json", {"PROMPT": "p", "NEGATIVE": " ", "SEED": 7, "WIDTH": 1664, "HEIGHT": 928,
                                        "IMAGE_1": "example.png"}),
    ("wan22_ti2v_5b_i2v.json", {"PROMPT": "p", "NEGATIVE": " ", "SEED": 7, "WIDTH": 1280, "HEIGHT": 704,
                                "FRAMES": 121, "FPS": 24, "IMAGE": "example.png"}),
])
def test_filled_like_the_app_still_valid(oi, name, values):
    """Sau fill_workflow (như ứng dụng gửi đi) workflow vẫn hợp lệ, kể cả khi bỏ bớt ảnh tham chiếu."""
    filled = fill_workflow(load(name), values)
    assert "{{" not in json.dumps(filled)
    assert validate_workflow(filled, oi) == []


def test_s2v_uses_native_sound_nodes(oi):
    wf = load("wan22_s2v_lipsync.json")
    classes = {n["class_type"] for k, n in wf.items() if k != "_comment"}
    assert {"WanSoundImageToVideo", "AudioEncoderLoader", "AudioEncoderEncode", "LoadAudio"} <= classes
    text = json.dumps(wf)
    for ph in ("IMAGE", "AUDIO", "PROMPT", "NEGATIVE", "SEED", "WIDTH", "HEIGHT", "FRAMES", "FPS"):
        assert "{{" + ph + "}}" in text


def test_s2v_requires_16_fps(oi):
    wf = load("wan22_s2v_lipsync.json")
    base = {"WIDTH": 832, "HEIGHT": 480, "FRAMES": 77}
    assert validate_workflow(wf, oi, values={**base, "FPS": 16}) == []
    iss = validate_workflow(wf, oi, values={**base, "FPS": 24})
    assert [(i["code"], i["level"], i["node"]) for i in iss] == [("s2v_fps", "warning", "17")]
    # workflow Wan TI2V thường không bị ràng buộc 16 fps
    assert validate_workflow(load("wan22_ti2v_5b_i2v.json"), oi, values={"FPS": 24}) == []


def test_config_values_checked(oi):
    """Giá trị thật từ config (WIDTH/HEIGHT/FRAMES) được kiểm tra min/max/bước."""
    wf = load("wan22_ti2v_5b_i2v.json")
    assert validate_workflow(wf, oi, values={"WIDTH": 1280, "HEIGHT": 704, "FRAMES": 121, "FPS": 24}) == []
    iss = validate_workflow(wf, oi, values={"WIDTH": 1280, "HEIGHT": 720, "FRAMES": 120, "FPS": 500})
    assert [i["level"] for i in iss if i["code"] == "value_not_on_step"] == ["warning", "warning"]  # 720 % 32, 120 != 4n+1
    assert any(i["code"] == "value_out_of_range" and i["input"] == "fps" for i in iss)


# ------------------------------------------------------------------ workflow hỏng phải bị bắt

def test_unknown_class(oi):
    wf = load("qwen_image_t2i.json")
    wf["4"]["class_type"] = "ModelSamplingAuraFlowXL"
    iss = validate_workflow(wf, oi)
    assert codes(iss) == {"unknown_class"}
    assert iss[0]["node"] == "4" and "ModelSamplingAuraFlowXL" in iss[0]["message"]


def test_missing_and_unknown_inputs(oi):
    wf = load("qwen_image_t2i.json")
    del wf["8"]["inputs"]["scheduler"]
    wf["8"]["inputs"]["cfg_scale"] = 4.0
    iss = validate_workflow(wf, oi)
    assert {(i["code"], i["input"]) for i in iss} == {("missing_input", "scheduler"), ("unknown_input", "cfg_scale")}
    assert all(i["level"] == "error" for i in iss)


def test_model_file_not_on_server(oi):
    wf = load("wan22_ti2v_5b_i2v.json")
    wf["1"]["inputs"]["unet_name"] = "wan2.2_ti2v_5B_fp8.safetensors"
    wf["3"]["inputs"]["vae_name"] = "wan_2.2_vae.safetensors"
    iss = validate_workflow(wf, oi)
    assert [(i["code"], i["node"]) for i in iss] == [("value_not_in_list", "1"), ("value_not_in_list", "3")]
    assert "models/diffusion_models/" in iss[0]["message"] and "models/vae/" in iss[1]["message"]


def test_bad_combo_values(oi):
    wf = load("qwen_image_t2i.json")
    wf["8"]["inputs"]["sampler_name"] = "euler_a"
    wf["2"]["inputs"]["type"] = "qwen"
    assert {i["input"] for i in validate_workflow(wf, oi) if i["code"] == "value_not_in_list"} == {"sampler_name", "type"}


def test_dynamic_combo_savevideo(oi):
    wf = load("wan22_ti2v_5b_i2v.json")
    bad = copy.deepcopy(wf)
    bad["12"]["inputs"]["format"] = "avi"
    assert codes(validate_workflow(bad, oi)) == {"value_not_in_list"}
    bad = copy.deepcopy(wf)
    bad["12"]["inputs"]["format.codec"] = "prores"  # mp4 không cho prores
    assert codes(validate_workflow(bad, oi)) == {"value_not_in_list"}
    # dạng cũ (trước dynamic combo): ComfyUI vẫn chạy nhưng là đầu vào ẩn/cũ -> chỉ cảnh báo
    legacy = copy.deepcopy(wf)
    del legacy["12"]["inputs"]["format.codec"]
    legacy["12"]["inputs"]["codec"] = "h264"
    iss = validate_workflow(legacy, oi)
    assert codes(iss) == {"missing_nested_input", "deprecated_input"}
    assert not has_errors(iss)
    # đầu vào con của lựa chọn đã chọn được chấp nhận
    ok = copy.deepcopy(wf)
    ok["12"]["inputs"]["format.codec.encoding"] = "re-encode"
    ok["12"]["inputs"]["format.codec.encoding.crf"] = 20
    assert validate_workflow(ok, oi) == []


def test_links_missing_node_bad_slot_and_type(oi):
    wf = load("qwen_image_t2i.json")
    wf["9"]["inputs"]["vae"] = ["30", 0]          # node không tồn tại
    wf["5"]["inputs"]["clip"] = ["2", 3]          # CLIPLoader chỉ có 1 đầu ra
    wf["8"]["inputs"]["positive"] = ["7", 0]      # LATENT vào CONDITIONING
    wf["8"]["inputs"]["negative"] = ["6"]         # liên kết sai dạng
    iss = validate_workflow(wf, oi)
    assert {(i["code"], i["node"], i["input"]) for i in iss} == {
        ("link_missing_node", "9", "vae"), ("link_bad_output", "5", "clip"),
        ("type_mismatch", "8", "positive"), ("bad_link", "8", "negative")}


def test_literal_values(oi):
    wf = load("qwen_image_t2i.json")
    wf["8"]["inputs"]["steps"] = "hai mươi"
    wf["8"]["inputs"]["denoise"] = 1.5
    wf["8"]["inputs"]["model"] = "qwen_image_fp8_e4m3fn.safetensors"  # MODEL phải là liên kết
    iss = validate_workflow(wf, oi)
    assert {(i["code"], i["input"]) for i in iss} == {
        ("invalid_value_type", "steps"), ("value_out_of_range", "denoise"), ("link_required", "model")}


def test_placeholders(oi):
    wf = load("qwen_image_t2i.json")
    wf["7"]["inputs"]["width"] = "{{WIDTH}}px"       # kiểu INT cần placeholder đứng riêng
    wf["10"]["inputs"]["filename_prefix"] = "bokin/{{SEED}}"  # STRING: ghép chuỗi được
    wf["5"]["inputs"]["text"] = "{{PROMT}}"           # gõ sai tên
    iss = validate_workflow(wf, oi)
    assert {(i["code"], i["input"]) for i in iss} == {("placeholder_not_alone", "width"), ("unknown_placeholder", "text")}


def test_structure_errors(oi):
    wf = load("qwen_image_t2i.json")
    del wf["10"]
    assert "no_output_node" in codes(validate_workflow(wf, oi))
    wf = load("qwen_image_t2i.json")
    wf["4"]["inputs"]["model"] = ["4", 0]  # node tự nối vào chính nó
    assert "dependency_cycle" in codes(validate_workflow(wf, oi))
    assert codes(validate_workflow({"nodes": [], "links": []}, oi)) == {"ui_format"}
    assert "invalid_node" in codes(validate_workflow({"1": {"inputs": {}}}, oi))


def test_optional_image_feeding_required_input(oi):
    wf = load("qwen_image_edit_2509_refs.json")
    wf["7"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}}
    oi2 = dict(oi, VAEEncode={"input": {"required": {"pixels": ["IMAGE", {}], "vae": ["VAE", {}]}},
                             "output": ["LATENT"], "output_name": ["LATENT"], "output_node": False})
    iss = validate_workflow(wf, oi2)
    assert [(i["code"], i["level"]) for i in iss] == [("optional_image_required_link", "warning")]


def test_types_compatible():
    assert types_compatible("IMAGE", "IMAGE")
    assert types_compatible("IMAGE", "*") and types_compatible("FLOAT", "INT,FLOAT")
    assert types_compatible(["a", "b"], "COMBO")
    assert not types_compatible("LATENT", "CONDITIONING")


def test_validate_files_and_config(tmp_path, oi):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    res = validate_files(oi, {"ok": WF_DIR / SHIPPED[0], "missing": tmp_path / "nope.json", "bad": bad})
    assert res["ok"]["ok"] and not res["missing"]["ok"] and not res["bad"]["ok"]
    assert res["missing"]["issues"][0]["code"] == "file_missing"
    assert res["bad"]["issues"][0]["code"] == "invalid_json"

    cfg = {"image": {"comfyui": {"url": "http://gpu:8188", "workflow": "workflows/comfyui/qwen_image_t2i.json",
                                 "workflow_with_refs": "workflows/comfyui/qwen_image_edit_2509_refs.json",
                                 "width": 1664, "height": 928}},
           "video": {"comfyui": {"url": "http://gpu:8188", "workflow": "workflows/comfyui/wan22_ti2v_5b_i2v.json",
                                 "width": 1280, "height": 704, "fps": 24, "max_frames": 121}}}
    wfs = workflows_from_config(cfg, ROOT)
    assert set(wfs) == {"image.workflow", "image.workflow_with_refs", "video.workflow"}
    assert wfs["video.workflow"]["values"] == {"SEED": 0, "WIDTH": 1280, "HEIGHT": 704, "FPS": 24, "FRAMES": 121}
    assert "FPS" not in wfs["image.workflow"]["values"]
    for w in wfs.values():
        assert validate_workflow(json.loads(w["path"].read_text()), oi, values=w["values"]) == []

    # workflow phụ workflow_lipsync: dùng lipsync_* nếu có, nếu không thì giá trị chung của [video.comfyui]
    cfg["video"]["comfyui"]["workflow_lipsync"] = "workflows/comfyui/wan22_s2v_lipsync.json"
    lip = workflows_from_config(cfg, ROOT)["video.workflow_lipsync"]
    assert lip["values"]["FPS"] == 24
    assert codes(validate_workflow(json.loads(lip["path"].read_text()), oi, values=lip["values"])) == {"s2v_fps"}
    cfg["video"]["comfyui"].update(lipsync_fps=16, lipsync_max_frames=77, lipsync_width=832, lipsync_height=480)
    lip = workflows_from_config(cfg, ROOT)["video.workflow_lipsync"]
    assert lip["values"] == {"SEED": 0, "WIDTH": 832, "HEIGHT": 480, "FPS": 16, "FRAMES": 77}
    assert validate_workflow(json.loads(lip["path"].read_text()), oi, values=lip["values"]) == []


# ------------------------------------------------------------------ check_server với máy chủ giả

def _serve(object_info: dict):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = {"/object_info": object_info,
                    "/system_stats": {"system": {"comfyui_version": "0.47.0"}, "devices": [{"name": "cuda:0 NVIDIA L40S"}]}
                    }.get(self.path)
            data = json.dumps(body).encode()
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_check_server(oi, tmp_path):
    srv = _serve(oi)
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        res = check_server(url, {n: WF_DIR / n for n in SHIPPED})
        assert res["connected"] and res["ok"], res
        assert res["comfyui_version"] == "0.47.0" and res["device"] == "cuda:0 NVIDIA L40S"
        assert res["node_count"] == len(oi)

        broken = load("wan22_s2v_lipsync.json")
        broken["4"]["inputs"]["audio_encoder_name"] = "wav2vec2_large_english.safetensors"
        p = tmp_path / "s2v.json"
        p.write_text(json.dumps(broken), encoding="utf-8")
        res = check_server(url, {"s2v": p})
        assert res["connected"] and not res["ok"]
        assert "models/audio_encoders/" in res["workflows"]["s2v"]["issues"][0]["message"]
    finally:
        srv.shutdown()


def test_check_server_unreachable():
    res = check_server("http://127.0.0.1:9", {"x": WF_DIR / SHIPPED[0]}, timeout=2)
    assert not res["connected"] and not res["ok"] and "Không kết nối được" in res["error"]
