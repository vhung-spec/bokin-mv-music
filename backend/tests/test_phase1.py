"""Giai đoạn 1: số liệu thí điểm, Claude API (giả lập HTTP đúng định dạng SDK)."""
import json
import uuid

import httpx

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def test_metrics(client):
    st = client.post("/api/projects", json={"name": "KPI", "brief": {"idea": "thử số liệu"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": 3}).json()
    sid = st["scenes"][0]["id"]
    for _ in range(2):
        client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    v2 = next(i for i in s["images"] if i["version"] == 2)
    client.post(f"/api/projects/{pid}/scenes/{sid}/images/{v2['id']}/approve")
    client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 1, "idempotency_key": key()})
    wait_jobs(client, pid)
    m = client.get(f"/api/projects/{pid}/metrics").json()
    assert m["so_anh_da_tao"] == 2 and m["luot_tao_lai_anh"] == 1 and m["ty_le_duyet_anh_dau"] == 0.0
    assert m["so_clip_da_tao"] == 1 and m["giay_video_da_tao"] > 0
    assert m["chi_phi_uoc_tinh"] > 0 and m["chi_phi_moi_phut_mv"] > 0   # đơn giá elevenlabs 0.15 USD/s trong cấu hình test
    el = next(d for d in m["theo_dich_vu"] if d["provider"] == "elevenlabs")
    assert el["so_lan"] == 1 and el["thanh_cong"] == 1
    allm = client.get("/api/metrics").json()
    assert any(r["project_id"] == pid for r in allm["du_an"])
    csv = client.get("/api/metrics.csv").text
    assert "chi_phi_moi_phut_mv" in csv and "KPI" in csv


def test_anthropic_request_shape(monkeypatch):
    """Không có khóa thật: kiểm tra yêu cầu gửi tới Claude API đúng định dạng và phân tích được phản hồi."""
    import anthropic
    import httpx2  # SDK anthropic 1.x dùng httpx2
    from bokin.providers.script_llm import AnthropicScriptProvider
    from bokin import prompts
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["headers"] = dict(req.headers)
        seen["body"] = json.loads(req.content)
        story = {"options": [{"title": "Qua đôi mắt mẹ", "angle": "người ở lại", "protagonist": "Mẹ", "point_of_view": "mẹ",
                              "opening": "a", "development": "b", "ending": "c", "key_images": ["bát"], "motif": "bát"}]}
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                                         "content": [{"type": "text", "text": json.dumps(story, ensure_ascii=False)}],
                                         "stop_reason": "end_turn", "stop_sequence": None,
                                         "usage": {"input_tokens": 100, "output_tokens": 50}})

    p = AnthropicScriptProvider({"model": "claude-opus-5-5", "effort": "medium", "max_tokens": 16000})
    monkeypatch.setattr(p, "_client", lambda: anthropic.Anthropic(api_key="sk-test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    opts = p.story_options({"idea": "người con về thăm mẹ"}, [], 1)
    assert opts[0]["title"] == "Qua đôi mắt mẹ"
    b = seen["body"]
    assert b["model"] == "claude-opus-5-5" and b["max_tokens"] == 16000
    assert b["output_config"]["format"]["type"] == "json_schema"
    assert b["output_config"]["format"]["schema"] == prompts.STORY_SCHEMA and b["output_config"]["effort"] == "medium"
    assert b["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen["headers"].get("anthropic-beta", "")
    assert "temperature" not in b and "thinking" not in b
    assert seen["url"].endswith("/v1/messages?beta=true") or seen["url"].endswith("/v1/messages")


def test_check_comfyui_endpoint(client):
    # máy chủ giả lập không có /object_info đầy đủ -> báo lỗi rõ ràng, không làm sập
    r = client.post("/api/settings/check-comfyui").json()
    assert "servers" in r and r["servers"] and r["ok"] is False
    assert all(s["error"] or not s["ok"] for s in r["servers"])
