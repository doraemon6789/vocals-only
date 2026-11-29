# voxonly

**从一首歌里只把人声抽出来** —— 鼓点、贝斯、吉他、键盘、铺底全部丢掉，只留 vocals。

底层是 [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)（UVR 生态的 Python 版），
本仓库解决的是「**装得上、跑得动、效果最好**」这三件麻烦事：把验证过的版本组合钉死、把模型选型说清楚、把踩过的坑写下来。

```
song.mp3  ──►  voxonly  ──►  song_(Vocals).wav
                              └─ 只有人声，44.1kHz / 立体声
```

---

## 快速开始

```bash
git clone https://github.com/<you>/vocals-only.git && cd vocals-only
./install.sh --with-models        # 约 1.9 GB（程序 1.2 G + 模型 688 M）

./voxonly song.mp3                # 快速档：36 秒的歌约 90 秒
./voxonly song.mp3 -m best        # 高质量档：36 秒的歌约 9 分钟
./voxonly ~/Music/album/ -o out   # 整个目录
./voxonly --doctor                # 环境自检
```

输出默认在 `./vocals/`，文件名 `原文件名_(Vocals)_模型名.wav`。

---

## 两种档位怎么选

| 别名 | 模型 | 体积 | 速度（实测） | 说明 |
|---|---|---|---|---|
| `fast`（默认） | MDX **Kim Vocal 2** | 64 MB | **2.4× 实时**（36.3s → 86s） | 先出个能听的版本，性价比最高 |
| `best` | **BS-RoFormer Viperx 1297** | 624 MB | **15.2× 实时**（36.3s → 553.6s） | 鼓点残渣和镲片尾音最少，人声中位 SDR 12.10 dB |
| `deverb` | BS-RoFormer De-Reverb | 624 MB | 同 best | 人声混响重时再叠一遍，声音更干 |

> 实测环境：Intel i5-5257U（双核四线程，无 GPU）、16 GB、CPU 推理。
> 「倍实时」按整首歌量级测；**很短的片段（<15 秒）会被固定开销淹没**（实测 8 秒片段 MDX 反而要 69 秒）。
> Apple Silicon 上没有 torch 2.2.2 的限制，可以装新版并走 MPS，速度会快数倍——见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

---

## 安装做了什么（以及为什么钉版本）

`install.sh` 只做四件事：建 Python 3.12 venv → 编译 `diffq` → 装 `onnxruntime` → 装 `audio-separator==0.24.1` 加四个 pin。

```
audio-separator 0.24.1   # 不是最新版，原因见下
numpy<2                  # torch 2.2.x 与 numpy 2 的 ABI 不兼容
ml-dtypes==0.5.1         # 0.4 缺 float4_e2m1fn（onnx 1.21 要），0.7 只认 numpy 2
scipy<1.14               # 1.14+ 要求 numpy>=2
librosa<0.11             # 0.11+ 把 numpy 拉上 2.x
numba<0.63               # 0.63+ 依赖 llvmlite 0.50，Intel mac 无轮子必然编译失败
pysocks                  # 让 requests 能走 socks5 代理下模型（国内常需要）
```

**为什么不是最新版**：`audio-separator>=0.26` 要求 `torch>=2.3`，而 **Intel mac 的 torch 最后一版是 2.2.2**，解析直接失败（`no wheels with a matching platform tag`）。0.24.1 已支持 RoFormer，功能够用。完整死路清单见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

安装后的期望版本：

```
audio-separator 0.24.1 · torch 2.2.2 · numpy 1.26.4 · onnxruntime 1.19.2
librosa 0.10.2.post1 · ml_dtypes 0.5.1 · scipy 1.13.1 · numba 0.62.1 · diffq 0.2.4
```

---

## 模型下载

首次用某个模型时自动下载，落在 `~/.cache/audio-separator-models/`（可用 `VOXONLY_MODEL_DIR` 改）。
模型托管在 GitHub Releases（`TRvlvr/model_repo`），一般直连即可；连不上或速度 0：

```bash
export https_proxy=socks5h://127.0.0.1:10808   # 或你自己的代理端口
```

`install.sh` 已带 `pysocks`，所以 `https_proxy=socks5h://…` 能直接生效。
下载中断会留下半截文件，下一次 `load_model()` 会一直报 `PytorchStreamReader failed reading zip archive`；
本仓库的脚本会在重试前自动删掉残file，手动处理见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) 第 11 条。

> 不要用默认的 `/tmp/audio-separator-models` —— 会被系统清掉，下次又要重下 600 MB。

---

## 常用参数

```bash
./voxonly song.mp3 -m best -o ~/Music/vocals     # 指定模型与输出目录
./voxonly song.mp3 --keep-all-stems              # 同时给人声和伴奏两轨
./voxonly song.mp3 --stem instrumental           # 反过来：要伴奏（卡拉OK）
./voxonly song.mp3 -f FLAC --sample-rate 48000   # 换格式/采样率
./voxonly --list-models                          # 列出后端支持的全部模型
```

---

## 只想去鼓、但要保留贝斯和吉他？

单轨模型做不到。用 **6 轨模型**（Demucs `htdemucs_6s`）分出 drums/bass/other/vocals/piano/guitar，
再把你要的几轨混回去：

```bash
uv pip install --python ~/.venvs/sep/bin/python demucs
~/.venvs/sep/bin/python -m demucs -n htdemucs_6s -o stems song.mp3
```

---

## 已知限制

- **源质量**：128 kbps MP3 的高频上限就摆在那，分离结果再好也补不回来；320 kbps / WAV 源明显更干净。
- **人声轨会有残留**：镲片尾音、人声混响里的鼓 bleed 属正常；换 `best` 模型比调参数有效。
- **不是实时**：CPU 上 `best` 档约 15 倍实时，长音频请挂着跑（脚本已用 `caffeinate` 防睡眠）。
- **纯音乐**：整首没有人声时，vocals 轨会只剩乐器残片，属预期。

---

## 目录结构

```
vocals-only/
├── install.sh          # 建 venv + 装钉死版本的依赖（可选 --with-models）
├── uninstall.sh        # 删 venv 与模型缓存
├── voxonly             # 启动器（定位 venv 后调 voxonly.py）
├── voxonly.py          # CLI：模型别名、批量、命名、自检
└── docs/
    └── TROUBLESHOOTING.md   # 每个 pin 的失败现场与报错原文
```

## 许可

MIT。分离算法与模型来自 [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)、
[Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui)、[Demucs](https://github.com/facebookresearch/demucs)，
模型各自有各自的许可，商用前请自行确认。
