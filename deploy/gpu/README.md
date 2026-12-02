# Máy chủ GPU cho BOKIN MV Studio (ComfyUI)

BOKIN chạy trên máy chủ thường (CPU). Phần tạo ảnh/video bằng AI chạy trên một máy **Linux có GPU NVIDIA** cài
ComfyUI. BOKIN gửi workflow trong `workflows/comfyui/` tới ComfyUI qua HTTP (`/upload/image`, `/prompt`, `/history`,
`/view`) rồi tải kết quả về.

| Workflow | Dùng cho | Model (thư mục `ComfyUI/models/…`) | Dung lượng tải |
|---|---|---|---|
| `qwen_image_t2i.json` | Ảnh cảnh, không ảnh tham chiếu | `diffusion_models/qwen_image_fp8_e4m3fn.safetensors`, `text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors`, `vae/qwen_image_vae.safetensors` | 30,1 GB |
| `qwen_image_edit_2509_refs.json` | Ảnh cảnh có 1–3 ảnh tham chiếu | `diffusion_models/qwen_image_edit_2509_fp8_e4m3fn.safetensors` + text encoder và VAE như trên | +20,4 GB |
| `wan22_ti2v_5b_i2v.json` | Ảnh đã duyệt → clip 24 fps, tối đa 121 khung (~5 s) | `diffusion_models/wan2.2_ti2v_5B_fp16.safetensors`, `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors`, `vae/wan2.2_vae.safetensors` | 18,1 GB |
| `wan22_s2v_lipsync.json` | Ảnh + đoạn nhạc → clip hát nhép (16 fps) | `diffusion_models/wan2.2_s2v_14B_fp8_scaled.safetensors`, `audio_encoders/wav2vec2_large_english_fp16.safetensors`, `vae/wan_2.1_vae.safetensors`, `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` | 17,3 GB (+6,7 GB nếu chưa có umt5) |

Nguồn model trên Hugging Face (repo công khai, không cần đồng ý điều khoản; tên và dung lượng đã đối chiếu bằng HF API):

- `Comfy-Org/Qwen-Image` (tên cũ `Comfy-Org/Qwen-Image_ComfyUI`) — `split_files/{diffusion_models,text_encoders,vae}/…`
- `Comfy-Org/Qwen-Image-Edit` (tên cũ `Comfy-Org/Qwen-Image-Edit_ComfyUI`) — `split_files/diffusion_models/qwen_image_edit_2509_fp8_e4m3fn.safetensors`
- `Comfy-Org/Wan-2.2` (tên cũ `Comfy-Org/Wan_2.2_ComfyUI_Repackaged`) — mọi file Wan, kể cả `umt5_xxl_fp8_e4m3fn_scaled` và `wan_2.1_vae`

Ví dụ link tải trực tiếp: `https://huggingface.co/Comfy-Org/Wan-2.2/resolve/main/split_files/vae/wan2.2_vae.safetensors`.
Tên repo cũ vẫn tự chuyển hướng sang tên mới.

## 1. Cần máy thế nào

Số liệu VRAM dưới đây là **ước tính** theo kích thước model và hướng dẫn của ComfyUI, **chưa đo trên GPU thật**
(bộ workflow mới được kiểm tra trên ComfyUI chạy CPU với file model rỗng — xem mục 7).

| Việc | VRAM tối thiểu | Nên dùng | Ghi chú |
|---|---|---|---|
| Qwen-Image / Qwen-Image-Edit-2509 (fp8, 1664×928) | 24 GB (RTX 4090, L4, A5000) | 48 GB (L40S, RTX 6000 Ada, A6000) | Model 20,4 GB + text encoder 9,4 GB; ComfyUI tự đẩy bớt sang RAM khi thiếu VRAM (chậm hơn) |
| Wan2.2 TI2V-5B (1280×704, 121 khung) | 16 GB | 24 GB | Model 10 GB |
| Wan2.2 S2V-14B (832×480, 77 khung) | 24 GB | 48 GB; 80 GB (A100/H100) cho 1280×720 | Model fp8 16,4 GB |

- **RAM hệ thống**: ≥ 64 GB (khi chuyển giữa ảnh và video, ComfyUI giữ model trong RAM); dùng cả bốn workflow: 96–128 GB.
- **Ổ đĩa**: ảnh + video ≈ 69 GB model + ~12 GB ComfyUI/PyTorch → để **≥ 100 GB**; thêm lip-sync → **≥ 120 GB**.
- **Driver NVIDIA**: ComfyUI khuyên PyTorch bản CUDA 13.0 (`cu130`, cần driver ≥ 580; `nvidia-smi` hiện “CUDA Version: 13.x”).
  Driver cũ hơn thì script tự dùng bản `cu128` (driver ≥ 570).
- Python 3.10+ (khuyên 3.12), `git`.

## 2. Cài đặt

Chép thư mục `deploy/gpu/` (hoặc cả repo) lên máy GPU rồi chạy:

```bash
export HF_TOKEN=hf_xxx        # không bắt buộc (repo công khai) nhưng tránh bị giới hạn tốc độ tải
bash setup_comfyui.sh                                # ảnh + video, cài vào ~/ComfyUI, chạy ở 0.0.0.0:8188
bash setup_comfyui.sh --models all                   # thêm Wan2.2 S2V (lip-sync)
bash setup_comfyui.sh --dir /workspace/ComfyUI --listen 127.0.0.1   # RunPod/vast.ai, nối qua SSH
bash setup_comfyui.sh --dry-run --models all         # xem trước sẽ cài/tải gì, không thay đổi gì
```

Script làm: lấy ComfyUI đúng phiên bản đã kiểm tra (commit `501d2bcd`, ComfyUI 0.47.0; đổi bằng `--ref master`),
tạo venv `ComfyUI/.venv`, cài PyTorch CUDA + `requirements.txt` + `huggingface_hub`, dùng `hf download` tải **chỉ** các
file model cần (bỏ qua file đã có đủ dung lượng, kiểm tra dung lượng sau khi tải), tạo `ComfyUI/run_bokin_comfyui.sh`
rồi chạy ComfyUI. Chạy lại script bất cứ lúc nào để bổ sung model còn thiếu.

Khởi động lại sau này: `~/ComfyUI/run_bokin_comfyui.sh` (chạy nền: `nohup ~/ComfyUI/run_bokin_comfyui.sh > ~/comfyui.log 2>&1 &`
hoặc trong `tmux`).

## 3. Bảo mật: không mở cổng 8188 ra Internet

ComfyUI **không có đăng nhập**: ai vào được cổng 8188 là chạy được workflow, tải file lên, xem mọi ảnh/video đã tạo.
Chỉ dùng một trong hai cách:

**a) Đường hầm SSH (khuyên dùng, bắt buộc với RunPod/vast.ai)** — ComfyUI chỉ nghe nội bộ (`--listen 127.0.0.1`),
máy BOKIN mở đường hầm:

```bash
# trên máy chủ BOKIN
ssh -N -L 127.0.0.1:8188:127.0.0.1:8188 -p <CỔNG_SSH> root@<IP_MÁY_GPU>
# giữ đường hầm luôn sống (sudo apt install autossh):
autossh -M 0 -N -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes \
        -L 127.0.0.1:8188:127.0.0.1:8188 -p <CỔNG_SSH> root@<IP_MÁY_GPU>
```
Khi đó trong BOKIN dùng `url = "http://127.0.0.1:8188"`.

**b) Mạng LAN nội bộ** — máy GPU trong văn phòng, ComfyUI nghe `0.0.0.0`, tường lửa chỉ cho máy BOKIN:

```bash
sudo ufw default deny incoming
sudo ufw allow OpenSSH
sudo ufw allow from <IP_MÁY_BOKIN> to any port 8188 proto tcp
sudo ufw enable
```
Khi đó dùng `url = "http://<IP_LAN_MÁY_GPU>:8188"`.

## 4. RunPod và vast.ai

**RunPod**
- Tạo Pod GPU ≥ 24 GB (RTX 4090 / L40S / A6000; 48 GB nếu chạy cả ảnh lẫn video thường xuyên), template PyTorch/Ubuntu.
- Cho **volume ≥ 120 GB gắn ở `/workspace`** (hoặc Network Volume) và cài vào đó: `--dir /workspace/ComfyUI`.
  Ổ container bị xóa khi dừng Pod; `/workspace` thì còn, nên không phải tải lại ~70–90 GB model.
- Bật SSH (thêm SSH public key trong tài khoản, Pod có “SSH over exposed TCP”), lấy IP + cổng SSH rồi mở đường hầm như mục 3a.
- **Không** thêm 8188 vào “Expose HTTP Ports”: RunPod sẽ đưa cổng ra một URL proxy công khai.
- Pod không có systemd: chạy ComfyUI bằng `tmux` hoặc `nohup` như mục 2.

**vast.ai**
- Chọn máy GPU ≥ 24 GB, lọc theo CUDA tối đa ≥ 13.0 nếu có thể; **dung lượng đĩa chọn ngay lúc tạo (≥ 120 GB)**.
- Chế độ chạy SSH; dùng lệnh SSH vast.ai cung cấp (`ssh -p <CỔNG> root@<IP>`) để mở đường hầm như mục 3a.
- Không ánh xạ cổng 8188 ra ngoài (cổng mở ra sẽ thành `IP:cổng` công khai).
- Khi tắt máy (stop) dữ liệu vẫn còn nhưng vẫn tính phí lưu trữ; hủy (destroy) là mất model.

Với cả hai: ComfyUI lần đầu nạp model từ đĩa mất vài chục giây đến vài phút, các lần sau nhanh hơn.

## 5. Trỏ BOKIN vào máy GPU

Sửa `config.toml` trên máy chủ BOKIN:

```toml
[image]
provider = "comfyui"

[image.comfyui]
url = "http://127.0.0.1:8188"      # qua đường hầm SSH; hoặc http://<IP_LAN_MÁY_GPU>:8188
workflow = "workflows/comfyui/qwen_image_t2i.json"
workflow_with_refs = "workflows/comfyui/qwen_image_edit_2509_refs.json"
width = 1664                        # bội số của 16
height = 928

[video]
provider = "comfyui"

[video.comfyui]
url = "http://127.0.0.1:8188"
workflow = "workflows/comfyui/wan22_ti2v_5b_i2v.json"
width = 1280                        # bội số của 32 với Wan2.2 TI2V-5B
height = 704
fps = 24
max_frames = 121                    # dạng 4n+1
```

Kiểm tra trước khi dùng (không tốn GPU, chỉ đọc `/object_info` và soát workflow — node, đầu vào, kiểu nối, tên file
model có trên máy chủ, giá trị width/height/fps trong config):

```bash
backend/.venv/bin/python tools/check_comfyui.py                 # dùng url trong config.toml
backend/.venv/bin/python tools/check_comfyui.py --url http://127.0.0.1:8188 --all   # thêm mọi workflow trong thư mục
```
Kết quả phải là `ĐẠT`. Mã thoát khác 0 khi có lỗi hoặc không kết nối được (thêm `--strict` để coi cảnh báo là lỗi).
Sau đó trang **Cài đặt dịch vụ** trong app hiện “ComfyUI sẵn sàng (cuda:0 …)”.

## 6. Lip-sync (Wan2.2 S2V)

`workflows/comfyui/wan22_s2v_lipsync.json` dùng node gốc của ComfyUI (`LoadAudio` → `AudioEncoderLoader/Encode`
(wav2vec2) → `WanSoundImageToVideo` → `KSampler` → `CreateVideo` + `SaveVideo`), theo template chính thức
`video_wan2_2_14B_s2v` (20 bước, cfg 6, shift 8). Placeholder: `{{IMAGE}} {{AUDIO}} {{PROMPT}} {{NEGATIVE}} {{SEED}}
{{WIDTH}} {{HEIGHT}} {{FRAMES}} {{FPS}}`. Cài model bằng `setup_comfyui.sh --models all` (hoặc `image,video,lipsync`).

Bật trong `config.toml`:
```toml
[video.comfyui]
workflow_lipsync = "workflows/comfyui/wan22_s2v_lipsync.json"
```
Khi cảnh bật hát nhép, app tải đoạn nhạc của cảnh lên ComfyUI và điền `{{AUDIO}}`.

- **FPS phải là 16**: node khớp âm thanh theo 16 khung/giây. Hiện app dùng chung `fps`/`width`/`height`/`max_frames`
  của `[video.comfyui]` (24 fps, 1280×704, 121 khung) cho cả workflow này → khẩu hình sẽ lệch;
  `tools/check_comfyui.py` báo cảnh báo `s2v_fps`. Giá trị nên dùng cho S2V: 16 fps, tối đa 77 khung (4,8 s mỗi lần
  tạo; cảnh dài hơn nên tách), 832×480 (bội số của 16; 1280×720 cần GPU 80 GB). Bộ kiểm tra đọc sẵn các khóa
  `lipsync_fps`, `lipsync_max_frames`, `lipsync_width`, `lipsync_height` nếu app hỗ trợ.
- **Âm thanh**: tải lên bằng chính `POST /upload/image` (trường form `image`, `type=input`) — ComfyUI không có endpoint
  riêng cho âm thanh và không kiểm tra loại file ở đây (giao diện ComfyUI cũng tải âm thanh qua endpoint này).
  `LoadAudio` liệt kê mọi file âm thanh/video trong thư mục `input/` theo đuôi file (.wav, .mp3, .flac, .m4a, .ogg,
  .aac, .opus, .mp4, .webm). Tên file trả về (`name`, kèm `subfolder/` nếu có) chính là giá trị `{{AUDIO}}`.
- Node chỉ dùng phần âm thanh **từ đầu file** cho đủ số khung, nên phải **cắt sẵn đoạn nhạc đúng thời điểm cảnh**
  (FFmpeg) trước khi tải lên; giọng hát đã tách nhạc nền cho khẩu hình tốt hơn. ComfyUI gắn đoạn âm thanh vào MP4 và
  cắt theo độ dài video (khi xuất MV, app vẫn bỏ âm thanh của clip).

## 7. Đã kiểm chứng gì

- Cả 4 workflow được soát bằng `/object_info` thật của ComfyUI 0.47.0 (commit `501d2bcd`, chạy `--cpu`, file model
  rỗng đúng tên) và gửi `POST /prompt` sau khi điền placeholder như app: ComfyUI trả `node_errors` rỗng. Khi chạy thì
  dừng ở node nạp model đầu tiên (“header too small”) — đúng như dự kiến vì file model rỗng.
- Phần không cần model đã chạy thật: tải ảnh/âm thanh `.wav` qua `/upload/image`, `LoadAudio`, `CreateVideo`,
  `SaveVideo` (`format=mp4`, `format.codec=h264`) ra MP4 H.264 + AAC, app tải về được qua `/history` + `/view`.
- Tên, đường dẫn, dung lượng file model: HF API + `hf download --dry-run`.
- **Chưa** chạy với model thật trên GPU: chất lượng, thời gian, VRAM thực tế, bản PyTorch CUDA trên máy đích.

## 8. Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| `check_comfyui.py`: “Máy chủ chưa có file model này trong models/…” | Chạy lại `setup_comfyui.sh` với nhóm model tương ứng; kiểm tra đúng thư mục |
| App báo “ComfyUI lỗi: … header too small / deserializing” | File model hỏng hoặc tải dở: xóa file đó, chạy lại script |
| App báo “Workflow lỗi: …” (node_errors) | Chạy `tools/check_comfyui.py` để xem node/đầu vào sai |
| Hết VRAM (out of memory) | Giảm `width/height/max_frames` trong config, tránh chạy ảnh và video cùng lúc, hoặc dùng GPU 48 GB |
| Cập nhật ComfyUI (`--ref master`) | Chạy lại `tools/check_comfyui.py --all`; node có thể đổi tên/đầu vào giữa các phiên bản |
