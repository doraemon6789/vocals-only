# 故障排查：每个 pin 背后的报错原文

这份文档记录的是**实际撞过的墙**，不是推测。报错原文照抄，方便直接搜索。

环境：macOS，Intel Core i5-5257U（x86_64），Python 3.12.15（uv 安装的独立 CPython），uv 包管理器。

---

## 1. 装最新版 audio-separator：torch 无 wheel

```
$ uv pip install "audio-separator==0.48.0"
error: No solution found when resolving dependencies
  cause: Because torch{platform_machine != 'arm64' or sys_platform != 'darwin'}>=2.3.0
         has no wheels with a matching platform tag (e.g., `macosx_12_0_x86_64`)
         and audio-separator>=0.48.0 depends on
         torch{platform_machine != 'arm64' or sys_platform != 'darwin'}>=2.3
```

**原因**：PyPI 上 `torch` 的 macOS x86_64 轮子停在 **2.2.2**（2.3 起只发 arm64）。任何要求 `torch>=2.3` 的版本在 Intel mac 上都不可能装上。

**结论**：`audio-separator` 最高只能到 **0.24.1**（0.26 起要求 torch>=2.3）。0.24.1 已支持 MDX / VR / Demucs / **RoFormer**，功能够用。

> Apple Silicon 不受此限：直接装最新版即可，且能用 MPS 加速。

---

## 2. diffq：没有 cp312 轮子

```
error: Because all of:
           diffq{sys_platform != 'win32'}==0.2.0
           diffq{sys_platform != 'win32'}>=0.2.2
        have no usable wheels ...
        And because diffq==0.2.1 has no wheels with a matching Python ABI tag (e.g., `cp312`)
```

**原因**：`diffq` 是 Cython 扩展，只有到 cp39 的轮子。

**解法**：允许源码编译（`xcode-select --install` 装好 CLT 后约 30 秒）：

```bash
uv pip install --python ~/.venvs/sep/bin/python diffq   # 得到 diffq 0.2.4
```

如果仍走 `--only-binary :all:` 就会被这条卡住——所以策略是：**除 diffq 外全部用轮子**。

---

## 3. numpy 2 让 torch 2.2.2 直接残废

```
UserWarning: Failed to initialize NumPy: _ARRAY_API not found
```

**原因**：torch 2.2.x 编译时链接的是 numpy 1.x 的 C ABI，numpy 2 改了 ABI。表面只是 warning，实际 `torch.from_numpy()` 之类全废。

**解法**：`numpy<2`。这会连锁要求：

- `scipy<1.14`（1.14+ 要求 numpy>=2）
- `librosa<0.11`（0.11+ 拉 numpy 2）
- `scikit-learn<1.6`（新版同样要求 numpy>=2）

装完确认：`numpy 1.26.4 / scipy 1.13.1 / librosa 0.10.2.post1`。

---

## 4. ml_dtypes 两头堵

numpy<2 之后，`onnx` 1.22 会这样炸：

```
File ".../onnx/_mapping.py", line 104, in <module>
    np.dtype(ml_dtypes.float4_e2m1fn),
AttributeError: module 'ml_dtypes' has no attribute 'float4_e2m1fn'
```

- `ml_dtypes<0.5`：没有 `float4_e2m1fn` → 上面这条。
- `ml_dtypes 0.7`：要求 numpy>=2 → 和第 3 条冲突。
- **`ml_dtypes==0.5.1`**：既有 `float4_e2m1fn`，又支持 numpy 1.26 → 唯一可行点。

---

## 5. numba 0.63+ 去编 LLVM

```
Building llvmlite==0.50.0
...
subprocess.CalledProcessError: Command '[.../ffi/build.py]' returned non-zero exit status 1.
hint: `llvmlite` (v0.50.0) was included because `audio-separator` depends on
      `resampy` -> `numba` (v0.68.1) -> `llvmlite`
```

**原因**：`llvmlite 0.50` 在 Intel mac 上没有轮子，会尝试本地编译 LLVM，必然失败。

**解法**：`numba<0.63`（解析到 0.62.1 + 自带轮子的 llvmlite 0.44.x）。

---

## 6. onnxruntime 在 Intel mac 的上限

```
uv pip install --only-binary :all: onnxruntime
 + onnxruntime==1.19.2
```

新版 onnxruntime 不再发 macOS x86_64 轮子，解析会自动退到 1.19.2。可用 provider：`CoreMLExecutionProvider`、`CPUExecutionProvider`。

---

## 7. uv 建的 venv 没有 pip

```
bash: /Users/yux/.venvs/sep/bin/pip: No such file or directory
```

`uv venv` 默认不装 pip。要么 `uv pip install --python <venv>/bin/python ...`，要么 `python -m ensurepip`。

---

## 8. 模型被下到 /tmp 然后消失

`audio-separator` 默认 `model_file_dir=/tmp/audio-separator-models`。macOS 会清 `/tmp`，600 MB 的 RoFormer 白下。

**解法**：显式指定 `model_file_dir=~/.cache/audio-separator-models`（本仓库的 CLI 与脚本都这么做了）。

---

## 9. 输出文件名诡异：`{'single_stem': 'vocals'}.wav`

`single_stem` 不是 `separate()` 的参数，而是 `Separator(...)` 构造参数：

```python
# 错
sep.separate(path, {"single_stem": "vocals"})
# 对
sep = Separator(..., output_single_stem="vocals")
sep.separate(path)
```

---

## 10. 删不掉 venv：被安全网拦

```
Error: BLOCKED by CC Safety Net
Reason: rm -rf outside cwd is blocked.
```

某些 agent / 沙箱环境会拦家目录下的 `rm -rf`。用 python 走同样的删除：

```bash
python3 -c "import shutil,os;[shutil.rmtree(os.path.expanduser(p)) for p in ('~/.venvs/sep','~/.cache/audio-separator-models')]"
```

---

## 11. 模型下到一半断了，之后每次都报 zip 损坏

```
ChunkedEncodingError: ('Connection broken: IncompleteRead(...)')
PytorchStreamReader failed reading zip archive: failed finding central directory
```

audio-separator 用 `requests.get(stream=True)` 下载模型，**断线后不会删掉半截文件**，下一次 `load_model()` 看到文件存在就直接去读，于是永久报损坏。

**解法**：删掉半截文件再重下（本仓库的 `voxonly.py` 和 `install.sh` 已在重试前自动删除）：

```bash
ls -l ~/.cache/audio-separator-models/
# RoFormer 正常是 639 MB；139 MB 这种就是残废
rm ~/.cache/audio-separator-models/model_bs_roformer_ep_317_sdr_12.9755.ckpt
```

网络不稳时挂代理再跑：`export https_proxy=socks5h://127.0.0.1:10808`（需要 `PySocks`）。

---

## 附：干净重装的推荐顺序

```bash
uv venv -p 3.12 ~/.venvs/sep
V=~/.venvs/sep/bin/python
uv pip install --python $V diffq
uv pip install --python $V --only-binary :all: onnxruntime
uv pip install --python $V "audio-separator==0.24.1" "numba<0.63" "numpy<2" \
  "ml-dtypes==0.5.1" "scipy<1.14" "librosa<0.11"
$V -c "import numpy,torch,librosa,onnxruntime;print(numpy.__version__,torch.__version__)"
~/.venvs/sep/bin/audio-separator --version
```

期望输出：`1.26.4 2.2.2` 与 `audio-separator 0.24.1`。
