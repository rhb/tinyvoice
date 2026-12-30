#!/usr/bin/env python3
"""Run a WAV file through the chip and write what comes out of the audio jack.

    python3 sim/listen.py                    # sample voice, every mode
    python3 sim/listen.py me.wav             # your voice, every mode
    python3 sim/listen.py me.wav robot       # one mode
    python3 sim/listen.py me.wav demo        # what the chip does by itself
    python3 sim/listen.py me.wav 0x05        # raw switch value
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfilt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
FS = 39062.5
MODES = {
    "normal": 0x00, "robot": 0x01, "drive_thru": 0x02, "wobble": 0x04,
    "drunk": 0x08, "broken_robot": 0x03, "pure_one_gate_robot": 0x41,
    "secret_raspberry": 0x0F, "secret_burp": 0x1F,
    "secret_trombone": 0x2F, "secret_whistle": 0x3F,
    "demo": 0x4F,
}


def build():
    exe = HERE / "build" / "chip"
    srcs = [ROOT / "src/project.v", HERE / "harness.cpp"]
    if not exe.exists() or exe.stat().st_mtime < max(s.stat().st_mtime for s in srcs):
        subprocess.run(
            ["verilator", "--cc", "--exe", "--build", "-O3", "-Wno-fatal",
             "--top-module", "tt_um_rhb_voice_changer", "--Mdir", str(exe.parent),
             "-o", "chip", *map(str, srcs)],
            check=True, stdout=subprocess.DEVNULL)
    return exe


def load(path, rms_dbfs):
    """Read a WAV and scale it to the level a PDM mic gives for close speech."""
    fs, x = wavfile.read(path)
    x = x.astype(float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    t = np.arange(int(len(x) / fs * FS)) / FS
    x = np.interp(t, np.arange(len(x)) / fs, x)
    speech = np.abs(x) > 0.05 * np.abs(x).max()
    x *= 10 ** (rms_dbfs / 20) / np.sqrt(np.mean(x[speech] ** 2))
    x += np.random.default_rng(1).normal(0, 10 ** (-85 / 20), len(x))  # mic noise
    return np.clip(x * 32767, -32767, 32767).astype("<i2")


def run(exe, pcm, switches, offset=0.02):
    raw = subprocess.run([str(exe), str(switches), str(offset)],
                         input=pcm.tobytes(), capture_output=True, check=True).stdout
    raw = np.frombuffer(raw, np.uint8)
    # Approximate the audio Pmod: low-pass filter, then a coupling capacitor.
    x = (raw & 1) * 2.0 - 1.0
    x = x[: len(x) // 8 * 8].reshape(-1, 8).mean(axis=1)   # 312.5 kHz
    x = resample_poly(x, 16, 125)                          # 40 kHz
    x = sosfilt(butter(2, 20, "high", fs=40000, output="sos"), x)
    return x, raw >> 1


def main():
    args = sys.argv[1:]
    wav = Path(args[0]) if args else HERE / "sample_voice.wav"
    todo = MODES
    if len(args) > 1:
        todo = {args[1]: MODES[args[1]] if args[1] in MODES else int(args[1], 0)}
    OUT.mkdir(exist_ok=True)
    exe, pcm = build(), load(wav, -28)
    for name, sw in todo.items():
        # Demo mode ignores the mic, so give it 15 seconds of nothing.
        demo = sw & 0x4F == 0x4F
        y, _ = run(exe, np.zeros(int(15 * FS), "<i2") if demo else pcm, sw)
        peak = np.abs(y).max()
        rms = np.sqrt(np.mean(y ** 2))
        out = OUT / f"{wav.stem}_{name}.wav"
        # Pure mode has no gain, so raise it here to make it audible.
        z = y / peak * 0.9 if sw & 0x40 and not demo else y
        wavfile.write(out, 40000, (np.clip(z, -1, 1) * 32000).astype(np.int16))
        print(f"{name:22s} switches {sw:08b}  peak {peak:.2f}  rms {rms:.3f}  {out.name}")


if __name__ == "__main__":
    main()
