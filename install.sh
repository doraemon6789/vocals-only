#!/usr/bin/env bash
# voxonly 安装脚本 —— 在隔离 venv 里装 audio-separator（版本组合经过验证）
#
# 用法:
#   ./install.sh                 # 装程序（约 1.2 GB 磁盘）
#   ./install.sh --with-models   # 装程序 + 预下载 fast/best 两个模型（再 +688 MB）
#   ./install.sh --dir ~/opt/vocals-only-venv
#
# 为什么要钉死版本（Intel mac / 任何 mac 通用）见 docs/TROUBLESHOOTING.md
set -euo pipefail

VENV="${VOXONLY_VENV:-$HOME/.venvs/sep}"
WITH_MODELS=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-models) WITH_MODELS=1; shift ;;
    --dir) VENV="$2"; shift 2 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

# ---------- 1. 前置检查 ----------
command -v uv >/dev/null 2>&1 || die "需要 uv：curl -LsSf https://astral.sh/uv/install.sh | sh"

PY_OK=0
for p in python3.12 /usr/local/bin/python3.12 /opt/homebrew/bin/python3.12; do
  if command -v "$p" >/dev/null 2>&1; then PY_OK=1; break; fi
done
if [[ $PY_OK -eq 0 ]]; then
  say "本机没有 Python 3.12，用 uv 装一个（不污染系统）"
  uv python install 3.12
fi

if ! xcode-select -p >/dev/null 2>&1; then
  die "diffq 需要编译，缺 Xcode Command Line Tools：xcode-select --install"
fi

# ---------- 2. venv ----------
if [[ -x "$VENV/bin/python" ]]; then
  say "复用已有 venv: $VENV"
else
  say "创建 venv: $VENV"
  uv venv -p 3.12 "$VENV"
fi
V="$VENV/bin/python"

# ---------- 3. 依赖（顺序有意义） ----------
say "编译安装 diffq（无 cp312 轮子，约 30s）"
uv pip install --python "$V" diffq

say "安装 onnxruntime（Intel mac 解析到 1.19.2）+ pysocks（走 socks5 代理下模型）"
uv pip install --python "$V" --only-binary :all: onnxruntime pysocks

say "安装 audio-separator 与关键 pin"
uv pip install --python "$V" \
  "audio-separator==0.24.1" \
  "numba<0.63" \
  "numpy<2" \
  "ml-dtypes==0.5.1" \
  "scipy<1.14" \
  "librosa<0.11"

# ---------- 4. 自检 ----------
say "自检"
"$V" - <<'PY'
import numpy, torch, librosa, onnxruntime
print(f"  numpy       {numpy.__version__}")
print(f"  torch       {torch.__version__}")
print(f"  librosa     {librosa.__version__}")
print(f"  onnxruntime {onnxruntime.__version__}")
assert numpy.__version__.startswith("1."), "numpy 必须 <2（torch 2.2.x ABI）"
from audio_separator.separator import Separator
print("  audio_separator 导入 OK")
PY

# ---------- 5. 可选：预下载模型 ----------
if [[ $WITH_MODELS -eq 1 ]]; then
  say "预下载模型（fast 64 MB + best 624 MB；失败不影响安装，首次使用时再下）"
  "$V" - <<'PY' || echo "  [warn] 模型预下载未完成，稍后可重跑 ./install.sh --with-models 或直接用 ./voxonly 触发下载"
import os, time
from audio_separator.separator import Separator
d = os.path.expanduser(os.environ.get("VOXONLY_MODEL_DIR", "~/.cache/audio-separator-models"))
os.makedirs(d, exist_ok=True)
sep = Separator(log_level=20, model_file_dir=d, output_dir="/tmp")
bad = []
for m in ("Kim_Vocal_2.onnx", "model_bs_roformer_ep_317_sdr_12.9755.ckpt"):
    print(f"  -> {m}")
    for attempt in range(1, 4):
        try:
            sep.load_model(model_filename=m); break
        except Exception as e:
            print(f"     第 {attempt} 次失败: {type(e).__name__}")
            f = os.path.join(d, m)
            if os.path.exists(f):          # 半截文件必须删，否则一直报 zip archive 损坏
                os.remove(f); print(f"     已删除不完整的 {m}")
            if attempt == 3:
                bad.append(m)
            else:
                time.sleep(3 * attempt)
print("模型就绪" if not bad else f"未完成: {bad}")
raise SystemExit(1 if bad else 0)
PY
fi

say "完成"
cat <<EOF

用法：
  $VENV/bin/python $(cd "$(dirname "$0")" && pwd)/voxonly.py song.mp3
  # 或直接
  $(cd "$(dirname "$0")" && pwd)/voxonly --doctor
  $(cd "$(dirname "$0")" && pwd)/voxonly "song.mp3" -m best

卸载：
  ./uninstall.sh
EOF
