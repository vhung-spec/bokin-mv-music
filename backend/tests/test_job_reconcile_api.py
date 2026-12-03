"""API cho việc 'Chờ đối soát': không tự tạo lượt mới; gắn mã tìm được; đóng việc; tạo lượt mới phải xác nhận."""
import uuid

from bokin.db import get_db
from bokin.jobs import get_manager, status_label


def _unknown_job(client, pid):
    job, _ = get_manager().create(kind="video", idempotency_key=uuid.uuid4().hex, project_id=pid,
                                  provider="google", paid=True, request={"x": 1}, cost_estimate=1.5)
    return get_db().update("jobs", job["id"], {"status": "unknown", "message": "Chờ đối soát"})


def test_unknown_job_actions(client):
    pid = client.post("/api/projects", json={"name": "Đối soát", "brief": {"idea": "x"}}).json()["project"]["id"]
    j = _unknown_job(client, pid)
    assert client.get(f"/api/jobs/{j['id']}").json()["label"] == "Chờ đối soát"
    # tạo lượt mới khi chưa xác nhận -> bị chặn, việc cũ giữ nguyên
    r = client.post(f"/api/jobs/{j['id']}/retry", json={"idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 409 and "Chờ đối soát" in r.json()["detail"]
    assert get_db().get("jobs", j["id"])["status"] == "unknown"
    # xác nhận -> lượt mới, việc cũ đóng có lý do
    r = client.post(f"/api/jobs/{j['id']}/retry", json={"idempotency_key": uuid.uuid4().hex, "confirm": True})
    assert r.status_code == 200 and r.json()["id"] != j["id"]
    old = get_db().get("jobs", j["id"])
    assert old["status"] == "failed" and old["error"] == "replaced_by_new_attempt"
    get_manager().cancel(r.json()["id"])

    # gắn mã tìm được -> theo dõi tiếp (không gửi lại); mã trống / việc không chờ đối soát -> từ chối
    j2 = _unknown_job(client, pid)
    assert client.post(f"/api/jobs/{j2['id']}/attach", json={"provider_job_id": "  "}).status_code in (400, 409)
    r = client.post(f"/api/jobs/{j2['id']}/attach", json={"provider_job_id": "operations/abc123"})
    assert r.status_code == 200 and r.json()["provider_job_id"] == "operations/abc123" and r.json()["status"] == "queued"
    assert status_label(r.json()) == "Đã gửi, chờ theo dõi tiếp"
    j3 = _unknown_job(client, pid)
    assert client.post(f"/api/jobs/{j3['id']}/attach", json={"provider_job_id": "operations/abc123"}).status_code == 409  # mã đã gắn việc khác
    get_manager().cancel(j2["id"])

    # đóng việc: dịch vụ không có kết quả
    r = client.post(f"/api/jobs/{j3['id']}/resolve", json={"note": "Không thấy trên dịch vụ"})
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert client.post(f"/api/jobs/{j3['id']}/resolve", json={}).status_code == 409
