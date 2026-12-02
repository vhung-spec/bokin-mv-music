#!/usr/bin/env bash
# =====================================================================================================
# BOKIN MV Studio — cài ComfyUI + model cho máy chủ GPU (Linux, NVIDIA).
#
#   bash setup_comfyui.sh                          # cài ComfyUI, tải model ảnh + video, chạy ở 0.0.0.0:8188
#   bash setup_comfyui.sh --models all             # thêm Wan2.2 S2V (hát nhép theo âm thanh)
#   bash setup_comfyui.sh --dir /workspace/ComfyUI # RunPod: đặt trên volume bền để không mất model
#   bash setup_comfyui.sh --listen 127.0.0.1       # chỉ nghe nội bộ, BOKIN nối qua đường hầm SSH
#   bash setup_comfyui.sh --dry-run                # chỉ in sẽ làm gì, không cài/tải
#
# Nhóm model (--models, phân cách bằng dấu phẩy):
#   image   : Qwen-Image + Qwen-Image-Edit-2509 (workflows qwen_image_t2i / qwen_image_edit_2509_refs)  ~50.5 GB
#   video   : Wan2.2 TI2V-5B (workflow wan22_ti2v_5b_i2v)                                               ~18.1 GB
#   lipsync : Wan2.2 S2V-14B (workflow wan22_s2v_lipsync)                     ~17.3 GB (+6.7 GB nếu chưa có video)
#   all     : cả ba
# Biến môi trường tương ứng: COMFY_DIR, COMFYUI_REF, MODELS, LISTEN, PORT, TORCH_INDEX, PYTHON, HF_TOKEN.
#
# Chạy lại an toàn: file model đã đủ dung lượng thì bỏ qua; ComfyUI được đưa về đúng phiên bản COMFYUI_REF.
# =====================================================================================================
set -euo pipefail

COMFY_DIR="${COMFY_DIR:-$HOME/ComfyUI}"
# Phiên bản ComfyUI đã dùng để kiểm tra các workflow (ComfyUI 0.47.0). Đặt "master" để lấy bản mới nhất,
# sau đó chạy tools/check_comfyui.py từ máy BOKIN để chắc workflow vẫn hợp lệ.
COMFYUI_REF="${COMFYUI_REF:-501d2bcd01b3fb0ac1720fdf9b9d0a943a97b316}"
COMFYUI_GIT="${COMFYUI_GIT:-https://github.com/Comfy-Org/ComfyUI.git}"
MODELS="${MODELS:-image,video}"
LISTEN="${LISTEN:-0.0.0.0}"
PORT="${PORT:-8188}"
PYTHON="${PYTHON:-python3}"
TORCH_INDEX="${TORCH_INDEX:-}"   # để trống = tự chọn theo driver NVIDIA
START=1
DRY_RUN=0
SKIP_INSTALL=0

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --dir) COMFY_DIR="$2"; shift 2 ;;
    --ref) COMFYUI_REF="$2"; shift 2 ;;
    --models) MODELS="$2"; shift 2 ;;
    --listen) LISTEN="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --torch-index) TORCH_INDEX="$2"; shift 2 ;;
    --no-start) START=0; shift ;;
    --skip-install) SKIP_INSTALL=1; shift ;;
    --dry-run) DRY_RUN=1; START=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Tham số lạ: $1" >&2; usage; exit 2 ;;
  esac
done

log()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[cảnh báo]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[lỗi]\033[0m %s\n' "$*" >&2; exit 1; }
run()  { if [ "$DRY_RUN" = 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }

# ------------------------------------------------------------------ danh sách model (đã đối chiếu HF API)
# repo|đường dẫn trong repo|dung lượng (byte). Repo cũ Comfy-Org/Qwen-Image_ComfyUI, Comfy-Org/Qwen-Image-Edit_ComfyUI,
# Comfy-Org/Wan_2.2_ComfyUI_Repackaged đã đổi tên thành các repo dưới đây (tên cũ vẫn chuyển hướng).
MODELS_IMAGE=(
  "Comfy-Org/Qwen-Image|split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors|20430635136"
  "Comfy-Org/Qwen-Image|split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors|9384670680"
  "Comfy-Org/Qwen-Image|split_files/vae/qwen_image_vae.safetensors|253806246"
  "Comfy-Org/Qwen-Image-Edit|split_files/diffusion_models/qwen_image_edit_2509_fp8_e4m3fn.safetensors|20430698424"
)
MODELS_VIDEO=(
  "Comfy-Org/Wan-2.2|split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors|9999658848"
  "Comfy-Org/Wan-2.2|split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors|6735906897"
  "Comfy-Org/Wan-2.2|split_files/vae/wan2.2_vae.safetensors|1409400960"
)
MODELS_LIPSYNC=(
  "Comfy-Org/Wan-2.2|split_files/diffusion_models/wan2.2_s2v_14B_fp8_scaled.safetensors|16394832474"
  "Comfy-Org/Wan-2.2|split_files/audio_encoders/wav2vec2_large_english_fp16.safetensors|630997322"
  "Comfy-Org/Wan-2.2|split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors|6735906897"
  "Comfy-Org/Wan-2.2|split_files/vae/wan_2.1_vae.safetensors|253815318"
)

declare -A SEEN=()
WANT=()
add_group() {
  local e
  for e in "$@"; do
    [ -n "${SEEN[$e]:-}" ] && continue
    SEEN[$e]=1
    WANT+=("$e")
  done
}
IFS=',' read -ra GROUPS_ARR <<< "$MODELS"
for g in "${GROUPS_ARR[@]}"; do
  case "$g" in
    image) add_group "${MODELS_IMAGE[@]}" ;;
    video) add_group "${MODELS_VIDEO[@]}" ;;
    lipsync) add_group "${MODELS_LIPSYNC[@]}" ;;
    all) add_group "${MODELS_IMAGE[@]}" "${MODELS_VIDEO[@]}" "${MODELS_LIPSYNC[@]}" ;;
    none|"") ;;
    *) die "Nhóm model lạ: $g (dùng image, video, lipsync, all, none)" ;;
  esac
done

# ------------------------------------------------------------------ kiểm tra máy
log "Kiểm tra máy"
command -v git >/dev/null || die "Thiếu git (Ubuntu: sudo apt install -y git)"
if command -v nvidia-smi >/dev/null; then
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || true
  DRIVER_MAJOR="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1 | cut -d. -f1)"
else
  warn "Không thấy nvidia-smi — máy này có GPU NVIDIA và driver chưa?"
  DRIVER_MAJOR=0
fi
if [ -z "$TORCH_INDEX" ]; then
  # ComfyUI khuyên PyTorch cu130 (cần driver >= 580). Driver cũ hơn: dùng bản cu128 (driver >= 570).
  if [ "${DRIVER_MAJOR:-0}" -ge 580 ] 2>/dev/null; then
    TORCH_INDEX="https://download.pytorch.org/whl/cu130"
  else
    TORCH_INDEX="https://download.pytorch.org/whl/cu128"
    warn "Driver NVIDIA ${DRIVER_MAJOR} < 580: dùng PyTorch cu128. Nên nâng driver (hoặc chọn máy RunPod/vast.ai có CUDA 13)."
  fi
fi

NEED=0
for e in "${WANT[@]}"; do NEED=$((NEED + ${e##*|})); done
if [ "$SKIP_INSTALL" = 0 ]; then NEED=$((NEED + 12000000000)); fi  # ComfyUI + venv + PyTorch CUDA ~12 GB
[ "$DRY_RUN" = 1 ] || mkdir -p "$COMFY_DIR"
PROBE="$COMFY_DIR"; while [ ! -d "$PROBE" ]; do PROBE="$(dirname "$PROBE")"; done
AVAIL="$(df -B1 --output=avail "$PROBE" 2>/dev/null | tail -1 | tr -d ' ' || echo 0)"
printf 'Thư mục: %s | cần khoảng %s GB | còn trống %s GB\n' "$COMFY_DIR" "$((NEED / 1000000000))" "$((AVAIL / 1000000000))"
if [ "${AVAIL:-0}" -lt "$NEED" ]; then
  warn "Có thể không đủ dung lượng (file đã tải trước đó không cần tải lại)."
fi

# ------------------------------------------------------------------ ComfyUI + venv
VENV="$COMFY_DIR/.venv"
if [ "$SKIP_INSTALL" = 0 ]; then
  log "Lấy ComfyUI ($COMFYUI_REF)"
  if [ ! -d "$COMFY_DIR/.git" ]; then
    run git -C "$COMFY_DIR" init -q
    run git -C "$COMFY_DIR" remote add origin "$COMFYUI_GIT"
  fi
  run git -C "$COMFY_DIR" fetch --depth 1 origin "$COMFYUI_REF"
  run git -C "$COMFY_DIR" checkout -q FETCH_HEAD

  log "Tạo môi trường Python và cài PyTorch ($TORCH_INDEX)"
  "$PYTHON" -c 'import sys; assert sys.version_info >= (3, 10), sys.version' \
    || die "Cần Python 3.10+ (khuyên 3.12). Đặt PYTHON=/đường/dẫn/python3.12"
  if [ ! -x "$VENV/bin/python" ]; then
    run "$PYTHON" -m venv "$VENV" || die "Không tạo được venv (Ubuntu: sudo apt install -y python3-venv)"
  fi
  run "$VENV/bin/python" -m pip install -q --upgrade pip
  run "$VENV/bin/python" -m pip install torch torchvision torchaudio --index-url "$TORCH_INDEX"
  run "$VENV/bin/python" -m pip install -r "$COMFY_DIR/requirements.txt"
  run "$VENV/bin/python" -m pip install -q "huggingface_hub>=0.34"
  if [ "$DRY_RUN" = 0 ]; then
    "$VENV/bin/python" -c 'import torch; ok = torch.cuda.is_available(); print("PyTorch", torch.__version__, "CUDA:", ok, torch.cuda.get_device_name(0) if ok else ""); raise SystemExit(0 if ok else 1)' \
      || warn "PyTorch không thấy GPU — kiểm tra driver / TORCH_INDEX."
  fi
fi

# ------------------------------------------------------------------ tải model
HF="$VENV/bin/hf"
[ -x "$HF" ] || HF="$(command -v hf || true)"
[ -n "$HF" ] || { [ "$DRY_RUN" = 1 ] && HF="hf"; } || die "Không thấy lệnh hf (pip install 'huggingface_hub>=0.34')"
STAGE="$COMFY_DIR/models/.hf_download"
[ -z "${HF_TOKEN:-}" ] && warn "Chưa đặt HF_TOKEN: vẫn tải được (repo công khai) nhưng dễ bị giới hạn tốc độ."

log "Tải ${#WANT[@]} file model vào $COMFY_DIR/models/"
for e in "${WANT[@]}"; do
  IFS='|' read -r repo sub size <<< "$e"
  folder="$(echo "$sub" | cut -d/ -f2)"
  file="$(basename "$sub")"
  dest="$COMFY_DIR/models/$folder/$file"
  if [ -f "$dest" ] && [ "$(stat -c %s "$dest")" = "$size" ]; then
    echo "  đã có  models/$folder/$file"
    continue
  fi
  echo "  tải    models/$folder/$file  ($((size / 1000000)) MB)  từ $repo"
  if [ "$DRY_RUN" = 1 ]; then
    "$HF" download "$repo" "$sub" --local-dir "$STAGE" --dry-run | tail -n +2 || warn "hf --dry-run lỗi cho $repo/$sub"
    continue
  fi
  mkdir -p "$COMFY_DIR/models/$folder" "$STAGE"
  "$HF" download "$repo" "$sub" --local-dir "$STAGE" >/dev/null
  mv -f "$STAGE/$sub" "$dest"
  got="$(stat -c %s "$dest")"
  [ "$got" = "$size" ] || die "Sai dung lượng $dest: $got byte, cần $size (xóa file và chạy lại)"
done
[ "$DRY_RUN" = 1 ] || rm -rf "$STAGE"

# ------------------------------------------------------------------ chạy ComfyUI
RUNNER="$COMFY_DIR/run_bokin_comfyui.sh"
if [ "$DRY_RUN" = 0 ]; then
  cat > "$RUNNER" <<EOF
#!/usr/bin/env bash
# Khởi động lại ComfyUI cho BOKIN MV Studio (tạo bởi setup_comfyui.sh)
cd "$COMFY_DIR" && exec "$VENV/bin/python" main.py --listen "${LISTEN}" --port "${PORT}" --disable-auto-launch "\$@"
EOF
  chmod +x "$RUNNER"
fi

if [ "$LISTEN" = "0.0.0.0" ]; then
  warn "ComfyUI KHÔNG có đăng nhập. Cổng $PORT chỉ được mở trong LAN (tường lửa chỉ cho IP máy BOKIN) hoặc dùng --listen 127.0.0.1 + đường hầm SSH. Đừng mở công khai ra Internet."
fi
log "Xong. Lần sau khởi động bằng: $RUNNER"
echo "Từ máy BOKIN kiểm tra: python tools/check_comfyui.py --url http://<địa-chỉ>:$PORT --all"
if [ "$START" = 1 ]; then
  log "Chạy ComfyUI ở $LISTEN:$PORT (Ctrl+C để dừng)"
  exec "$RUNNER"
fi
