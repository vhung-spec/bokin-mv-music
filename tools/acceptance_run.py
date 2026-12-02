"""Chạy kịch bản nghiệm thu trên app đang chạy (qua HTTP API) và ghi báo cáo JSON.

Ví dụ:
  python tools/acceptance_run.py --base http://127.0.0.1:8000 --script openai_compat --image local_sd \
      --video local_motion --out docs/nghiem_thu/ket_qua_mau.json

Các bước: tạo dự án "Mẹ Ơi Con Về" -> nhạc + lời LRC -> 3 cách kể (AI) -> chọn -> hồ sơ hình ảnh (AI)
-> chia cảnh theo nhạc -> gợi ý 2–3 phương án/cảnh (AI) -> chọn, sửa 1 cảnh bằng tiếng Việt -> ảnh tham chiếu nhân vật
-> tạo & duyệt ảnh mọi cảnh -> xuất nháp -> chuyển động (cảnh 05 hai bản, chọn bản 2) -> xuất MV + Premiere
-> "giữ nguyên ảnh cảnh 05, đổi chuyển động thành gió nhẹ" -> xuất lại -> thay riêng cảnh 04 -> xuất lại.
"""
from __future__ import annotations

import argparse
import base64
import json
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REPORT: dict = {"steps": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
B = ""


def key() -> str:
    return uuid.uuid4().hex


def api(method: str, path: str, **kw):
    r = httpx.request(method, B + path, timeout=600, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:400]}")
    return r.json()


def step(name: str, t0: float, **extra):
    d = {"buoc": name, "giay": round(time.time() - t0, 1), **extra}
    REPORT["steps"].append(d)
    print(f"[{d['giay']:7.1f}s] {name} {json.dumps(extra, ensure_ascii=False)[:300]}", flush=True)


def wait(job_ids: list[str], timeout: float = 7200) -> list[dict]:
    end = time.time() + timeout
    while time.time() < end:
        jobs = [api("GET", f"/api/jobs/{j}") for j in job_ids]
        if all(j["status"] in ("succeeded", "failed", "cancelled", "unknown") for j in jobs):
            bad = [j for j in jobs if j["status"] != "succeeded"]
            if bad:
                print("  ! lỗi:", [(b["kind"], b["status"], b.get("error")) for b in bad], flush=True)
            return jobs
        time.sleep(2)
    raise TimeoutError(job_ids)


def state(pid):
    return api("GET", f"/api/projects/{pid}")


def scene_by_index(st, i):
    return st["scenes"][i - 1]


def main():
    global B
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--script", default="template")
    ap.add_argument("--image", default="sketch")
    ap.add_argument("--video", default="local_motion")
    ap.add_argument("--options", type=int, default=3)
    ap.add_argument("--ref-server", default="http://127.0.0.1:8082", help="máy chủ ảnh cục bộ để tạo ảnh tham chiếu nhân vật")
    ap.add_argument("--out", default=str(ROOT / "docs" / "nghiem_thu" / "ket_qua.json"))
    ap.add_argument("--name", default="Mẹ Ơi Con Về")
    ap.add_argument("--phase", choices=["all", "script", "scenes", "media"], default="all",
                    help="script: chỉ chạy các bước viết kịch bản; media: tiếp tục dự án --project từ bước ảnh")
    ap.add_argument("--project", default=None)
    a = ap.parse_args()
    B = a.base.rstrip("/")
    REPORT["providers"] = {"script": a.script, "image": a.image, "video": a.video}
    T = time.time()
    out = Path(a.out)
    if a.phase == "scenes":  # chạy lại từ bước gợi ý cảnh trên dự án có sẵn
        REPORT.update(json.loads(out.read_text(encoding="utf-8")))
        scenes_phase(a, a.project or REPORT["project_id"])
        REPORT["giay_pha_kich_ban"] = round(sum(s["giay"] for s in REPORT["steps"]), 1)
        out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
        print("PROJECT", a.project or REPORT["project_id"])
        return
    if a.phase == "media":
        REPORT.update(json.loads(out.read_text(encoding="utf-8")))
        pid = a.project or REPORT["project_id"]
        bible = state(pid)["project"]["bible"]
        REPORT["providers"] = {**REPORT.get("providers", {}), "image": a.image, "video": a.video}
        return media_phase(a, pid, bible, T, out)

    st = api("POST", "/api/projects", json={"name": a.name, "brief": {
        "title": a.name, "idea": "MV bolero kể về người con xa quê trở về thăm mẹ", "genre": "Bolero",
        "mv_type": "Kể chuyện", "setting": "Làng quê ven kênh, mùa lúa chín", "region": "Nam Bộ (miền Tây)",
        "era": "Hiện đại (2020s)", "visual_style": "Điện ảnh chân thực, màu phim ấm"}})
    pid = st["project"]["id"]
    REPORT["project_id"] = pid
    with open(ROOT / "samples" / "me_oi_con_ve_57s.mp3", "rb") as f:
        st = api("POST", f"/api/projects/{pid}/audio", files={"file": ("me_oi_con_ve_57s.mp3", f, "audio/mpeg")})
    api("PUT", f"/api/projects/{pid}/lyrics", json={"raw": (ROOT / "samples" / "me_oi_con_ve_57s.lrc").read_text(encoding="utf-8")})
    step("Tạo dự án + nhập nhạc + lời LRC", T, duration=st["project"]["audio"]["duration"])

    t = time.time()
    j = api("POST", f"/api/projects/{pid}/script/story", json={"provider": a.script, "idempotency_key": key(), "n": 3})
    wait([j["id"]])
    st = state(pid)
    opts = st["project"]["story"]["options"]
    pick = next((o for o in opts if "mẹ" in (o.get("protagonist", "") + o.get("title", "")).lower()), opts[0])
    api("POST", f"/api/projects/{pid}/story/choose", json={"option_id": pick["id"]})
    step("Gợi ý 3 cách kể + chọn", t, so_cach_ke=len(opts), chon=pick["title"])

    t = time.time()
    j = api("POST", f"/api/projects/{pid}/script/bible", json={"provider": a.script, "idempotency_key": key()})
    wait([j["id"]])
    st = state(pid)
    bible = st["project"]["bible"]
    step("Hồ sơ hình ảnh", t, nhan_vat=[c.get("name") for c in bible.get("characters", [])])

    t = time.time()
    st = api("POST", f"/api/projects/{pid}/scenes/segment", json={})
    segs = [(s["number"], s["start"], s["end"], s["label"]) for s in st["scenes"]]
    step("Chia cảnh theo nhạc", t, so_canh=len(segs), canh=segs)
    scenes_phase(a, pid)
    if a.phase == "script":
        REPORT["giay_pha_kich_ban"] = round(time.time() - T, 1)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
        print("PROJECT", pid)
        return
    media_phase(a, pid, bible, T, out)


def scenes_phase(a, pid):
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/script/scenes", json={"provider": a.script, "idempotency_key": key(), "n": a.options})
    wait([j["id"]], 7200)
    st = state(pid)
    for s in st["scenes"]:
        if s["data"]["options"]:
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/choose", json={"option_id": s["data"]["options"][0]["id"]})
    st = state(pid)
    step("Gợi ý phương án cho từng cảnh + chọn", t, phuong_an_moi_canh=[len(s["data"]["options"]) for s in st["scenes"]])

    # sửa một cảnh bằng tiếng Việt (cảnh 03)
    s3 = scene_by_index(st, 3)
    api("PATCH", f"/api/projects/{pid}/scenes/{s3['id']}", json={"data": {"desc": {
        "action": "Mẹ đặt hai chiếc bát sứ lên mâm, nhìn chiếc ghế tre trống rồi lặng lẽ cất một chiếc vào chạn",
        "shot_size": "trung cảnh"}}})
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/script/image_prompt", json={"provider": a.script, "idempotency_key": key(), "scene_id": s3["id"]})
    wait([j["id"]])
    REPORT["sua_canh_03"] = state(pid)["scenes"][2]["data"]["image_prompt"]
    step("Sửa cảnh 03 bằng tiếng Việt + viết lại prompt", t)


def media_phase(a, pid, bible, T, out):
    # ảnh tham chiếu nhân vật mẹ (thay cho ảnh casting thật)
    mother = next((c for c in bible.get("characters", []) if "mẹ" in c.get("name", "").lower()), (bible.get("characters") or [{}])[0])
    if a.image in ("local_sd",):
        t = time.time()
        r = httpx.post(a.ref_server + "/generate", json={
            "prompt": "portrait photo of an elderly Vietnamese woman about 60, thin face, high cheekbones, kind eyes, "
                      "salt-and-pepper hair in a low bun, wearing a faded brown ao ba ba blouse, plain background, soft light",
            "negative_prompt": "text, watermark, two people", "seed": 7, "width": 512, "height": 512, "steps": 8}, timeout=900)
        ref_path = ROOT / "data" / "ref_me.png"
        ref_path.write_bytes(r.content)
        with open(ref_path, "rb") as f:
            api("POST", f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")},
                data={"entity_type": "character", "entity_key": mother.get("key", "me"), "label": "Ảnh tham chiếu mẹ"})
        step("Tạo + tải ảnh tham chiếu nhân vật", t, nhan_vat=mother.get("name"))

    t = time.time()
    st = state(pid)
    jobs = []
    for s in st["scenes"]:
        jobs += [x["id"] for x in api("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/generate",
                                      json={"provider": a.image, "count": 1, "idempotency_key": key()})["jobs"]]
    res = wait(jobs)
    st = state(pid)
    for s in st["scenes"]:
        if s["images"]:
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    step("Tạo + duyệt ảnh mọi cảnh", t, so_anh=len(jobs), loi=sum(1 for r in res if r["status"] != "succeeded"),
         ref_dung=[len(s["images"][0]["refs"] or []) for s in st["scenes"] if s["images"]])

    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "draft", "idempotency_key": key()})
    wait([j["id"]])
    ex = state(pid)["exports"][0]
    step("Xuất bản nháp ảnh tĩnh", t, file=ex["path"], dat=ex["report"]["ok"])

    # chuyển động: mọi cảnh 1 bản, cảnh 05 hai bản
    t = time.time()
    st = state(pid)
    s5 = scene_by_index(st, 5)
    others = [s["id"] for s in st["scenes"] if s["id"] != s5["id"]]
    jobs = [x["id"] for x in api("POST", f"/api/projects/{pid}/motion/generate", json={
        "scene_ids": others, "provider": a.video, "variants": 1, "idempotency_key": key()})["jobs"]]
    j5 = api("POST", f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s5["id"]], "provider": a.video,
                                                                    "variants": 2, "idempotency_key": key()})["jobs"]
    wait(jobs + [x["id"] for x in j5])
    st = state(pid)
    for s in st["scenes"]:
        if s["id"] == s5["id"]:
            v2 = next(c for c in s["clips"] if c["version"] == 2)
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/clips/approve", json={"clip_id": v2["id"]})
        elif s["clips"]:
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/clips/approve", json={"clip_id": s["clips"][0]["id"]})
    REPORT["canh05_clip_v2"] = v2["id"]
    step("Tạo chuyển động (cảnh 05: 2 bản, chọn bản 2)", t, so_clip=len(jobs) + 2)

    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait([j["id"]])
    ex1 = state(pid)["exports"][0]
    used5 = next(x for x in ex1["snapshot"] if x["scene_id"] == s5["id"])
    step("Xuất MV 1080p lần 1", t, file=ex1["path"], dat=ex1["report"]["ok"], canh05=used5,
         dung_dung_clip_v2=used5["clip_id"] == v2["id"], timing=ex1["report"]["timing"])
    REPORT["export_1"] = ex1

    # "Giữ nguyên ảnh cảnh 05, chỉ đổi chuyển động thành gió nhẹ"
    t = time.time()
    st = state(pid)
    s5 = scene_by_index(st, 5)
    img_before = s5["approved_image_id"]
    api("PATCH", f"/api/projects/{pid}/scenes/{s5['id']}", json={"data": {"motion": {
        "environment": "gió nhẹ", "camera": "máy cố định"}}})
    jj = api("POST", f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s5["id"]], "provider": a.video,
                                                                    "variants": 1, "idempotency_key": key()})["jobs"]
    wait([x["id"] for x in jj])
    st = state(pid)
    s5 = scene_by_index(st, 5)
    newest = max(s5["clips"], key=lambda c: c["version"])
    api("POST", f"/api/projects/{pid}/scenes/{s5['id']}/clips/approve", json={"clip_id": newest["id"]})
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait([j["id"]])
    ex2 = state(pid)["exports"][0]
    same_others = all(a_["clip_id"] == b_["clip_id"] and a_["image_id"] == b_["image_id"]
                      for a_, b_ in zip(ex1["snapshot"], ex2["snapshot"]) if a_["scene_id"] != s5["id"])
    step("Cảnh 05: giữ ảnh, đổi chuyển động 'gió nhẹ', xuất lại", t, anh_giu_nguyen=img_before == s5["approved_image_id"],
         clip_moi=newest["version"], tu_anh=newest["image_version"], canh_khac_giu_nguyen=same_others,
         timing=ex2["report"]["timing"], dat=ex2["report"]["ok"])
    REPORT["export_2"] = ex2

    # Thay riêng cảnh 04 (giữa MV)
    t = time.time()
    st = state(pid)
    s4 = scene_by_index(st, 4)
    jj = api("POST", f"/api/projects/{pid}/scenes/{s4['id']}/images/generate",
             json={"provider": a.image, "count": 1, "idempotency_key": key(), "seed": 4242})["jobs"]
    wait([x["id"] for x in jj])
    st = state(pid)
    s4 = scene_by_index(st, 4)
    newimg = max(s4["images"], key=lambda i: i["version"])
    api("POST", f"/api/projects/{pid}/scenes/{s4['id']}/unlock")
    api("POST", f"/api/projects/{pid}/scenes/{s4['id']}/images/{newimg['id']}/approve")
    jj = api("POST", f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s4["id"]], "provider": a.video,
                                                                    "variants": 1, "idempotency_key": key()})["jobs"]
    wait([x["id"] for x in jj])
    st = state(pid)
    s4 = scene_by_index(st, 4)
    c4 = next(c for c in s4["clips"] if c["image_id"] == newimg["id"])
    api("POST", f"/api/projects/{pid}/scenes/{s4['id']}/clips/approve", json={"clip_id": c4["id"]})
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait([j["id"]])
    ex3 = state(pid)["exports"][0]
    same_others = all(a_["clip_id"] == b_["clip_id"] and a_["image_id"] == b_["image_id"]
                      for a_, b_ in zip(ex2["snapshot"], ex3["snapshot"]) if a_["scene_id"] != s4["id"])
    old_clips_flagged = [c["version"] for c in s4["clips"] if not c["from_current_image"]]
    step("Thay riêng cảnh 04, xuất lại", t, anh_moi=newimg["version"], clip_cu_danh_dau_thuoc_anh_truoc=old_clips_flagged,
         canh_khac_giu_nguyen=same_others, timing=ex3["report"]["timing"], dat=ex3["report"]["ok"])
    REPORT["export_3"] = ex3

    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "premiere", "idempotency_key": key()})
    wait([j["id"]])
    exp = state(pid)["exports"][0]
    step("Xuất bộ dựng Premiere", t, file=exp["path"], files=exp["report"]["files"])

    # tổng kết chi phí / số lượt
    jobs = api("GET", f"/api/projects/{pid}/jobs")
    REPORT["jobs"] = {k: {"tong": sum(1 for x in jobs if x["kind"] == k),
                          "loi": sum(1 for x in jobs if x["kind"] == k and x["status"] != "succeeded"),
                          "chi_phi": round(sum((x.get("cost_estimate") or 0) for x in jobs if x["kind"] == k), 4)}
                      for k in sorted({x["kind"] for x in jobs})}
    REPORT["giay_pha_media"] = round(time.time() - T, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Đã ghi báo cáo", out)


if __name__ == "__main__":
    main()
