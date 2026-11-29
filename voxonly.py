#!/usr/bin/env python3
"""voxonly — 从音乐里只提取人声（去鼓点 / 贝斯 / 吉他等全部伴奏）。

薄封装：真正做分离的是 audio-separator（UVR 生态的 Python 版），
本文件只负责模型别名、批量、命名和一点安全检查。

用法示例：
    python voxonly.py song.mp3
    python voxonly.py song.mp3 -m best -o ~/Music/vocals
    python voxonly.py ~/Music/album/*.flac -m fast -j 1
    python voxonly.py --list-models
    python voxonly.py --doctor
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

# 别名 -> 模型文件名（audio-separator 的 model_filename）
MODEL_ALIASES = {
    "fast": "Kim_Vocal_2.onnx",
    "best": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
    "deverb": "deverb_bs_roformer_8_384dim_10depth.ckpt",
}

MODEL_NOTES = {
    "Kim_Vocal_2.onnx": "MDX · 约 64 MB · 快（~2.4x 实时）· 质量好",
    "model_bs_roformer_ep_317_sdr_12.9755.ckpt": "BS-RoFormer Viperx 1297 · 约 624 MB · 慢（~15x 实时）· 质量最好",
    "deverb_bs_roformer_8_384dim_10depth.ckpt": "BS-RoFormer De-Reverb · 去混响，人声更干",
}

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".aiff", ".aif", ".wma", ".mp4", ".mkv"}

DEFAULT_MODEL_DIR = Path(os.environ.get("VOXONLY_MODEL_DIR", "~/.cache/audio-separator-models")).expanduser()


def resolve_model(name: str) -> str:
    return MODEL_ALIASES.get(name, name)


def expand_inputs(patterns: list[str]) -> list[Path]:
    files: list[Path] = []
    for pat in patterns:
        p = Path(pat).expanduser()
        if p.is_dir():
            found = sorted(f for f in p.rglob("*") if f.suffix.lower() in AUDIO_EXTS)
        elif p.is_file():
            found = [p]
        else:
            found = [Path(m) for m in glob.glob(os.path.expanduser(pat)) if Path(m).suffix.lower() in AUDIO_EXTS]
        if not found:
            print(f"[warn] 没有匹配到音频文件: {pat}", file=sys.stderr)
        files.extend(found)
    # 去重且保序
    seen: set[Path] = set()
    uniq = []
    for f in files:
        rp = f.resolve()
        if rp not in seen:
            seen.add(rp)
            uniq.append(f)
    return uniq


def probe_duration(path: Path) -> float | None:
    """用 ffprobe/ffmpeg 读时长，读不到返回 None。"""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, timeout=30,
            )
            return float(out.stdout.strip())
        except Exception:
            pass
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            out = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)],
                                 capture_output=True, text=True, timeout=30)
            for line in out.stderr.splitlines():
                if "Duration:" in line:
                    hms = line.split("Duration:")[1].split(",")[0].strip()
                    h, m, s = hms.split(":")
                    return int(h) * 3600 + int(m) * 60 + float(s)
        except Exception:
            pass
    return None


def doctor() -> int:
    print("== 环境自检 ==")
    ok = True
    print(f"python      : {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info[:2] != (3, 12):
        print("  [!] 建议 Python 3.12；torch 2.2.2 在 Intel mac 上只有 cp312 之前的轮子")
    try:
        import numpy, torch, librosa, onnxruntime  # noqa: F401
        print(f"numpy       : {numpy.__version__}")
        print(f"torch       : {torch.__version__} (threads={torch.get_num_threads()})")
        print(f"librosa     : {librosa.__version__}")
        print(f"onnxruntime : {onnxruntime.__version__} {onnxruntime.get_available_providers()}")
        if int(numpy.__version__.split(".")[0]) >= 2 and torch.__version__.startswith("2.2"):
            print("  [!] numpy>=2 与 torch 2.2.x ABI 不兼容，请 `pip install 'numpy<2'`")
            ok = False
    except Exception as e:  # pragma: no cover
        print(f"  [!] 依赖导入失败: {e}")
        ok = False
    try:
        import audio_separator
        print(f"audio-sep   : {audio_separator.__version__ if hasattr(audio_separator,'__version__') else 'ok'}")
    except Exception as e:
        print(f"  [!] audio_separator 导入失败: {e}")
        ok = False
    print(f"model dir   : {DEFAULT_MODEL_DIR} ({'存在' if DEFAULT_MODEL_DIR.exists() else '不存在，首次运行会自动创建'})")
    if DEFAULT_MODEL_DIR.exists():
        for f in sorted(DEFAULT_MODEL_DIR.iterdir()):
            if f.suffix in {".onnx", ".ckpt", ".pth"}:
                print(f"  - {f.name}  {f.stat().st_size/1048576:.0f} MB")
    print(f"ffmpeg      : {shutil.which('ffmpeg') or '未找到（不影响分离，只影响时长估算）'}")
    print("== 结论 ==", "可以跑" if ok else "有问题，见上面 [!]")
    return 0 if ok else 1


def list_models() -> int:
    from audio_separator.separator import Separator  # 延迟导入，--help 不需要装依赖

    sep = Separator(log_level=30, model_file_dir=str(DEFAULT_MODEL_DIR), output_dir="/tmp")
    data = sep.list_supported_model_files()
    for arch, models in data.items():
        if not models:
            continue
        print(f"\n### {arch}")
        for name, files in models.items():
            if isinstance(files, dict):
                for fn in files:
                    print(f"  {name}  ->  {fn}")
            else:
                print(f"  {name}  ->  {files}")
    print("\n别名: " + ", ".join(f"{k}={v}" for k, v in MODEL_ALIASES.items()))
    return 0


def _purge_broken_model(model: str) -> None:
    """下载中断会留下半截文件，audio-separator 不会自动删，重试会一直报
    `PytorchStreamReader failed reading zip archive`。这里清掉再重试。"""
    p = DEFAULT_MODEL_DIR / model
    try:
        if p.exists():
            size = p.stat().st_size
            p.unlink()
            print(f"  已删除可能损坏的模型文件 {p.name}（{size/1048576:.0f} MB），准备重下", file=sys.stderr)
    except OSError as e:
        print(f"  [!] 删除 {p} 失败: {e}", file=sys.stderr)


def run(inputs: list[Path], out_dir: Path, model: str, fmt: str, sample_rate: int,
        single_stem: str, overwrite: bool) -> int:
    from audio_separator.separator import Separator

    out_dir.mkdir(parents=True, exist_ok=True)
    DEFAULT_MODEL_DIR.mkdir(parents=True, exist_ok=True)

    sep = Separator(
        log_level=20,
        model_file_dir=str(DEFAULT_MODEL_DIR),
        output_dir=str(out_dir),
        output_format=fmt.upper(),
        sample_rate=sample_rate,
        output_single_stem=single_stem or None,
    )
    print(f"模型: {model}  ({MODEL_NOTES.get(model, '自定义模型')})")
    t_load = time.time()
    # 模型首次使用会自动下载（GitHub Releases），网络抖动时 audio-separator 自己不会重试
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            sep.load_model(model_filename=model)
            last_err = None
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            print(f"  模型下载/加载第 {attempt} 次失败: {type(e).__name__}: {e}", file=sys.stderr)
            if attempt < 3:
                _purge_broken_model(model)
                time.sleep(3 * attempt)
    if last_err is not None:
        print("  [!] 模型仍不可用。检查网络，或设代理： export https_proxy=socks5h://127.0.0.1:10808", file=sys.stderr)
        return 1
    print(f"模型就绪，用时 {time.time() - t_load:.1f}s")

    fail = 0
    for i, f in enumerate(inputs, 1):
        dur = probe_duration(f)
        speed = 15.0 if "roformer" in model.lower() else 2.4
        if dur:
            print(f"\n[{i}/{len(inputs)}] {f.name}（{dur:.1f}s，预计约 {dur * speed / 60:.0f} 分钟）")
        else:
            print(f"\n[{i}/{len(inputs)}] {f.name}")
        t0 = time.time()
        try:
            outputs = sep.separate(str(f))
        except Exception as e:
            print(f"  [!] 失败: {e}", file=sys.stderr)
            fail += 1
            continue
        elapsed = time.time() - t0
        rtf = f"（{elapsed/dur:.1f}x 实时）" if dur else ""
        print(f"  用时 {elapsed:.1f}s{rtf}")
        for o in outputs:
            print(f"  -> {o}")
    if fail:
        print(f"\n{fail} 个文件失败", file=sys.stderr)
    return 1 if fail else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="voxonly",
        description="只提取人声（去掉鼓点/贝斯/吉他等伴奏）。后端: audio-separator (UVR 模型)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="模型别名: fast=Kim Vocal 2, best=BS-RoFormer Viperx 1297, deverb=BS-RoFormer De-Reverb",
    )
    ap.add_argument("inputs", nargs="*", help="音频文件 / 目录 / glob")
    ap.add_argument("-m", "--model", default="fast", help="模型别名或文件名（默认 fast）")
    ap.add_argument("-o", "--output", default="./vocals", help="输出目录（默认 ./vocals）")
    ap.add_argument("-f", "--format", default="WAV", help="输出格式（默认 WAV）")
    ap.add_argument("--sample-rate", type=int, default=44100, help="输出采样率（默认 44100）")
    ap.add_argument("--stem", default="vocals", choices=["vocals", "instrumental"],
                    help="只输出哪一轨（默认 vocals）")
    ap.add_argument("--keep-all-stems", action="store_true", help="输出全部轨，而不是单轨")
    ap.add_argument("--doctor", action="store_true", help="检查环境")
    ap.add_argument("--list-models", action="store_true", help="列出可用模型")
    args = ap.parse_args(argv)

    if args.doctor:
        return doctor()
    if args.list_models:
        return list_models()
    if not args.inputs:
        ap.print_help()
        return 2

    inputs = expand_inputs(args.inputs)
    if not inputs:
        print("没有可处理的音频文件", file=sys.stderr)
        return 2
    return run(inputs, Path(args.output).expanduser(), resolve_model(args.model),
               args.format, args.sample_rate, "" if args.keep_all_stems else args.stem, True)


if __name__ == "__main__":
    sys.exit(main())
