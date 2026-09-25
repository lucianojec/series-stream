"""Thin wrapper around ffprobe to extract media metadata.

Only reads metadata; never decodes or converts the video.
"""
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class FFprobeError(RuntimeError):
    pass


@dataclass
class MediaInfo:
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    bitrate: int | None = None
    file_size_bytes: int | None = None


def _to_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _to_float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def probe_media(path: str | Path) -> MediaInfo:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise FFprobeError("ffprobe executable not found on PATH")

    path = Path(path)
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise FFprobeError(f"ffprobe failed for {path}: {result.stderr.strip()}")

    data = json.loads(result.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = _to_float(fmt.get("duration"))
    if duration is None and video_stream is not None:
        duration = _to_float(video_stream.get("duration"))

    file_size = _to_int(fmt.get("size"))
    if file_size is None:
        try:
            file_size = path.stat().st_size
        except OSError:
            file_size = None

    return MediaInfo(
        duration_seconds=duration,
        width=_to_int(video_stream.get("width")) if video_stream else None,
        height=_to_int(video_stream.get("height")) if video_stream else None,
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        bitrate=_to_int(fmt.get("bit_rate")),
        file_size_bytes=file_size,
    )
