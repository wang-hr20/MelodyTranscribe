"""Decode local audio, using PCM directly and a platform codec for containers."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import wave

import numpy as np


def _pcm(path):
    with wave.open(str(path), "rb") as wav:
        channels, size, rate, count, *_ = wav.getparams()
        data = wav.readframes(count)
    if size == 3:
        packed = np.frombuffer(data, "u1").reshape(-1, 3).astype(np.int32)
        a = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
        a = (a ^ 8388608) - 8388608
    elif size in (1, 2, 4):
        a = np.frombuffer(data, {1: "u1", 2: "<i2", 4: "<i4"}[size])
    else:
        raise ValueError("Unsupported PCM width")
    a = a.astype(np.float32)
    if size == 1:
        a -= 128
    return a.reshape(-1, channels).mean(axis=1) / float(1 << (8*size - 1)), rate


def _ffmpeg():
    exe = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            return None
    return exe


def _decode(path):
    errors = []
    exe = _ffmpeg()
    if exe:
        try:
            p = subprocess.run([exe, "-nostdin", "-v", "error", "-i", str(path),
                                "-map", "0:a:0", "-ac", "1", "-ar", "22050",
                                "-f", "f32le", "pipe:1"], capture_output=True, check=True)
            if p.stdout:
                return np.frombuffer(p.stdout, "<f4"), 22050
        except subprocess.CalledProcessError as err:
            errors.append(err.stderr.decode(errors="replace")[:320])
        except OSError as err:
            errors.append(str(err))
    if os.name == "nt":
        # Windows Media Foundation via WinRT. The target file must already exist.
        script = Path(__file__).with_name("transcode.ps1")
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp).resolve() / "decoded.wav"
            wav.touch()
            p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                                "-ExecutionPolicy", "RemoteSigned", "-File", str(script),
                                str(path), str(wav)], capture_output=True)
            if p.returncode == 0 and wav.stat().st_size > 44:
                return _pcm(wav)
            errors.append(p.stderr.decode("mbcs", errors="replace")[:320])
    raise ValueError("No readable audio track. Try full FFmpeg or install imageio-ffmpeg. "
                     + " ".join(errors))


def load_audio(path, start=0.0, end=None):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    try:
        y, sr = _pcm(path)
    except (wave.Error, EOFError, ValueError):
        y, sr = _decode(path)
    y = y[round(start * sr):None if end is None else round(end * sr)]
    if not y.size or not np.isfinite(y).all() or sr < 1000:
        raise ValueError("Empty or invalid audio selection")
    y = y - y.mean(dtype=np.float64).astype(np.float32)
    peak = float(np.max(np.abs(y)))
    if peak < 1e-7:
        raise ValueError("Audio selection is silent")
    return y / peak, sr
