"""Thin wrapper around ffprobe to extract media metadata.

Only reads metadata; never decodes or converts the video.
"""
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROBE_TIMEOUT_SECONDS = 60


class FFprobeError(RuntimeError):
    """One file could not be analysed."""


class FFprobeNotFound(RuntimeError):
    """ffprobe itself is missing, which says nothing about the files."""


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
        raise FFprobeNotFound("O ffprobe não está instalado no servidor.")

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
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=PROBE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise FFprobeError(f"falha ao executar o ffprobe ({type(exc).__name__})") from exc
    if result.returncode != 0:
        raise FFprobeError("o ffprobe não conseguiu ler o arquivo")

    try:
        data = json.loads(result.stdout or "{}")
    except ValueError as exc:
        raise FFprobeError("resposta inválida do ffprobe") from exc
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video_stream is None:
        raise FFprobeError("o arquivo não contém vídeo")

    duration = _to_float(fmt.get("duration"))
    if duration is None:
        duration = _to_float(video_stream.get("duration"))

    file_size = _to_int(fmt.get("size"))
    if file_size is None:
        try:
            file_size = path.stat().st_size
        except OSError:
            file_size = None

    return MediaInfo(
        duration_seconds=duration,
        width=_to_int(video_stream.get("width")),
        height=_to_int(video_stream.get("height")),
        video_codec=video_stream.get("codec_name"),
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        bitrate=_to_int(fmt.get("bit_rate")),
        file_size_bytes=file_size,
    )
