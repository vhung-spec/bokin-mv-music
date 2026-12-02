"""Kiểm thử đơn vị: lời, chia cảnh, kế hoạch khung, vùng cắt, workflow ComfyUI, chuyển động máy quay."""
from bokin import lyrics, render, segmentation
from bokin.providers.remote import fill_workflow
from bokin.providers.video_local import parse_camera


def test_lrc_keeps_vietnamese_and_sections():
    raw = "[ti:Thử]\n[offset:+100]\n[Phiên khúc]\n[00:06.88]Chiều quê mẹ đứng bên hiên vắng\n" \
          "ĐK:\n[00:20.21][00:40.00]Mẹ ơi con về đây rồi\n"
    p = lyrics.parse(raw)
    assert p["format"] == "lrc"
    texts = [l["text"] for l in p["lines"]]
    assert texts == ["Chiều quê mẹ đứng bên hiên vắng", "Mẹ ơi con về đây rồi", "Mẹ ơi con về đây rồi"]
    assert p["lines"][0]["start"] == 6.78  # trừ offset 100 ms
    assert p["lines"][1]["section"] == "Điệp khúc" and not p["lines"][1]["draft"]


def test_txt_draft_timing_monotonic():
    raw = "[Phiên khúc]\nCâu một\nCâu hai dài hơn một chút\n\n[Điệp khúc]\nCâu ba\nCâu bốn"
    p = lyrics.parse(raw)
    assert p["format"] == "txt" and all(l["draft"] for l in p["lines"])
    lyrics.draft_timing(p["lines"], 60.0, {"beats": [i * 0.5 for i in range(120)]}, vocal_start=5.0)
    starts = [l["start"] for l in p["lines"]]
    assert starts == sorted(starts) and starts[0] == 5.0 and starts[-1] < 60


def test_segmentation_contiguous_and_section_aware():
    lines = [{"id": f"l{i}", "text": "x x x x", "start": 6.88 + 3.333 * i, "end": 6.88 + 3.333 * i + 3,
              "section": "Phiên khúc" if i < 4 else "Điệp khúc"} for i in range(8)]
    segs = segmentation.suggest_boundaries(40.0, lines, {"beats": [i * 0.8333 for i in range(48)]}, count=5)
    assert len(segs) == 5 and segs[0]["start"] == 0 and segs[-1]["end"] == 40.0
    assert all(a["end"] == b["start"] for a, b in zip(segs, segs[1:]))
    assert segs[0]["label"] == "Intro"
    assert any(abs(s["start"] - 20.0) < 0.6 for s in segs)  # cắt ở chỗ vào điệp khúc


def test_frame_plan_exact_total():
    fr = render.frame_plan([(0, 6.664), (6.664, 11.656), (11.656, 57.867)], 57.867, 24)
    assert fr[0][0] == 0 and fr[-1][1] == round(57.867 * 24)
    assert all(a[1] == b[0] for a, b in zip(fr, fr[1:]))


def test_crop_filter_keeps_aspect():
    f = render.crop_scale_filter(1440, 1080, 1920, 1080, None)  # 4:3 -> cắt giữa
    assert f.startswith("crop=1440:810:0:135")
    f = render.crop_scale_filter(1440, 1080, 1920, 1080, {"x": 0, "y": 0, "w": 1.0})
    assert f.startswith("crop=1440:810:0:0")


def test_fill_workflow_removes_missing_refs():
    wf = {"11": {"class_type": "LoadImage", "inputs": {"image": "{{IMAGE_1}}"}},
          "12": {"class_type": "LoadImage", "inputs": {"image": "{{IMAGE_2}}"}},
          "14": {"class_type": "Enc", "inputs": {"prompt": "{{PROMPT}}", "image1": ["11", 0], "image2": ["12", 0]}},
          "8": {"class_type": "KSampler", "inputs": {"seed": "{{SEED}}"}}}
    out = fill_workflow(wf, {"PROMPT": "mẹ", "SEED": 5, "IMAGE_1": "a.png"})
    assert "12" not in out and "image2" not in out["14"]["inputs"]
    assert out["8"]["inputs"]["seed"] == 5 and out["11"]["inputs"]["image"] == "a.png"


def test_camera_parsing():
    assert parse_camera("máy cố định, gió nhẹ")["sway"] == 1.0
    assert parse_camera("đẩy chậm vào")["zoom"] == 1.0
    assert parse_camera("lia trái")["pan_x"] == -1.0
