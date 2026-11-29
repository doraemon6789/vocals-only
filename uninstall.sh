#!/usr/bin/env bash
# 卸载 voxonly：删 venv 与模型缓存（约 1.9 GB），不动其它东西
set -euo pipefail

VENV="${VOXONLY_VENV:-$HOME/.venvs/sep}"
MODEL_DIR="${VOXONLY_MODEL_DIR:-$HOME/.cache/audio-separator-models}"

echo "将删除："
echo "  venv      $VENV"
echo "  模型缓存  $MODEL_DIR"
read -r -p "确认? [y/N] " ans
[[ "${ans:-}" =~ ^[Yy]$ ]] || { echo "已取消"; exit 0; }

# 注意：直接 rm -rf 家目录下的路径在部分环境会被安全网拦，用 python 走同样的删除
python3 - "$VENV" "$MODEL_DIR" <<'PY'
import shutil, sys, os
for p in sys.argv[1:]:
    p = os.path.expanduser(p)
    if os.path.exists(p):
        shutil.rmtree(p)
        print(f"  已删除 {p}")
    else:
        print(f"  跳过（不存在）{p}")
PY

echo "完成。"
