"""Local Pillow image compliance & FFmpeg video assembly utilities."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps


def ffmpeg_available() -> Dict[str, Any]:
    path = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not path:
        return {"available": False, "ffmpeg_path": None, "ffprobe_path": ffprobe, "version": None}
    version = None
    try:
        proc = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0 and proc.stdout:
            version = proc.stdout.splitlines()[0].strip()
    except Exception:
        pass
    return {"available": True, "ffmpeg_path": path, "ffprobe_path": ffprobe, "version": version}


def inspect_image(path: Path) -> Dict[str, Any]:
    with Image.open(path) as img:
        return {
            "width": img.width,
            "height": img.height,
            "format": (img.format or "").upper(),
            "mode": img.mode,
        }


def fit_on_white_canvas(
    src_path: Path,
    dest_path: Path,
    *,
    width: int = 2000,
    height: int = 2000,
    fill_ratio: float = 0.85,
) -> Dict[str, Any]:
    """Place a product image centered on a pure white (#FFFFFF) Amazon-compliant canvas."""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as raw:
        img = ImageOps.exif_transpose(raw)
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        img = img.convert("RGBA" if has_alpha else "RGB")

        max_w = max(1, int(width * fill_ratio))
        max_h = max(1, int(height * fill_ratio))
        scale = min(max_w / img.width, max_h / img.height)
        new_w = max(1, int(round(img.width * scale)))
        new_h = max(1, int(round(img.height * scale)))
        resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        canvas = Image.new("RGB", (width, height), (255, 255, 255))
        offset_x = (width - new_w) // 2
        offset_y = (height - new_h) // 2
        if has_alpha:
            canvas.paste(resized, (offset_x, offset_y), resized)
        else:
            canvas.paste(resized, (offset_x, offset_y))
        canvas.save(dest_path, format="PNG", optimize=True)

    return {"output_path": str(dest_path), "width": width, "height": height, "size_bytes": dest_path.stat().st_size}


def upscale_image_local(src_path: Path, dest_path: Path, *, scale_factor: int = 2) -> Dict[str, Any]:
    """Deterministic local Lanczos upscale fallback when no GPU/cloud upscaler is selected."""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as raw:
        img = ImageOps.exif_transpose(raw)
        target_w = min(4096, img.width * scale_factor)
        target_h = min(4096, img.height * scale_factor)
        resized = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        resized.save(dest_path, format="PNG", optimize=True)
    return {"output_path": str(dest_path), "width": target_w, "height": target_h, "size_bytes": dest_path.stat().st_size}


def parse_aspect_resolution(aspect_ratio: str) -> Tuple[int, int]:
    ratio = (aspect_ratio or "16:9").strip()
    if ratio == "9:16":
        return (720, 1280)
    if ratio == "1:1":
        return (1080, 1080)
    if ratio == "4:5":
        return (864, 1080)
    return (1280, 720)


def _format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    s = (total_ms // 1000) % 60
    m = (total_ms // 60000) % 60
    h = total_ms // 3600000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt_file(shots: List[Dict[str, Any]], srt_path: Path, *, crossfade_sec: float = 0.0) -> Path:
    lines: List[str] = []
    cursor = 0.0
    for idx, shot in enumerate(shots, start=1):
        dur = float(shot.get("duration_sec") or 3.0)
        start = cursor
        end = start + dur
        text = str(shot.get("subtitle_text") or "").strip() or f"Scene {idx}"
        lines.append(f"{idx}\n{_format_srt_timestamp(start)} --> {_format_srt_timestamp(end)}\n{text}\n")
        cursor = end - (crossfade_sec if idx < len(shots) else 0.0)
        if cursor < 0:
            cursor = 0.0
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace("\n", " ")
    )


def probe_video(video_path: Path) -> Dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not video_path.is_file():
        return {"duration_sec": None, "width": None, "height": None}
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            return {"duration_sec": None, "width": None, "height": None}
        data = json.loads(proc.stdout)
        duration = float((data.get("format") or {}).get("duration") or 0) or None
        width = None
        height = None
        for stream in data.get("streams") or []:
            if stream.get("codec_type") == "video":
                width = stream.get("width")
                height = stream.get("height")
                break
        return {"duration_sec": round(duration, 2) if duration else None, "width": width, "height": height}
    except Exception:
        return {"duration_sec": None, "width": None, "height": None}


def render_storyboard_mp4(
    *,
    shot_specs: List[Dict[str, Any]],
    output_mp4: Path,
    aspect_ratio: str = "16:9",
    crossfade_sec: float = 0.4,
    burn_subtitles: bool = True,
) -> Dict[str, Any]:
    """Assemble product image/video shots into a real playable MP4 with FFmpeg xfade transitions.

    Each shot dict requires: ``path`` (Path), ``duration_sec`` (float), ``subtitle_text`` (str).
    Static images get subtle Ken Burns zoom motion so the output is dynamic and ad-ready.
    """
    info = ffmpeg_available()
    if not info["available"]:
        raise RuntimeError("ffmpeg is not installed on this host.")
    if not shot_specs:
        raise ValueError("At least one shot is required to render video.")

    width, height = parse_aspect_resolution(aspect_ratio)
    fps = 24
    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = output_mp4.parent / f".render_{output_mp4.stem}"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    clip_paths: List[Path] = []
    durations: List[float] = []
    try:
        for i, shot in enumerate(shot_specs):
            src = Path(shot["path"])
            dur = max(1.0, min(12.0, float(shot.get("duration_sec") or 3.0)))
            durations.append(dur)
            clip_out = tmp_dir / f"clip_{i:02d}.mp4"
            is_video = src.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}

            subtitle = str(shot.get("subtitle_text") or "").strip()
            drawtext_filter = ""
            if burn_subtitles and subtitle:
                escaped = _escape_drawtext(subtitle[:72])
                drawtext_filter = (
                    f",drawtext=text='{escaped}':fontcolor=white:fontsize={max(22, width//38)}"
                    f":box=1:boxcolor=black@0.48:boxborderw=10:x=(w-text_w)/2:y=h-th-{max(36, height//12)}"
                )

            if is_video:
                vf = (
                    f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
                    f"fps={fps},format=yuv420p{drawtext_filter}"
                )
                cmd = [
                    "ffmpeg", "-y", "-i", str(src),
                    "-t", f"{dur:.2f}",
                    "-vf", vf,
                    "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    str(clip_out),
                ]
            else:
                frames = int(round(dur * fps))
                # Gentle alternating zoom-in / zoom-out Ken Burns motion on the product photo.
                zoom_expr = (
                    f"if(eq(on,1),1.0,min(zoom+0.0018,1.12))"
                    if i % 2 == 0
                    else f"if(eq(on,1),1.10,max(zoom-0.0016,1.0))"
                )
                vf = (
                    f"scale={width*2}:{height*2}:force_original_aspect_ratio=decrease,"
                    f"pad={width*2}:{height*2}:(ow-iw)/2:(oh-ih)/2:color=white,"
                    f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                    f":d={frames}:s={width}x{height}:fps={fps},"
                    f"format=yuv420p{drawtext_filter}"
                )
                cmd = [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(src),
                    "-t", f"{dur:.2f}",
                    "-vf", vf,
                    "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    str(clip_out),
                ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if proc.returncode != 0:
                # Retry once without drawtext in case fontconfig is missing on minimal containers.
                if drawtext_filter:
                    cmd_no_text = [c.replace(drawtext_filter, "") for c in cmd]
                    proc = subprocess.run(cmd_no_text, capture_output=True, text=True, timeout=120)
                if proc.returncode != 0:
                    raise RuntimeError(f"FFmpeg failed on shot {i+1}: {proc.stderr[-400:]}")
            clip_paths.append(clip_out)

        if len(clip_paths) == 1:
            shutil.copy2(clip_paths[0], output_mp4)
        else:
            effective_fade = min(crossfade_sec, min(durations) * 0.4)
            if effective_fade <= 0.05:
                concat_list = tmp_dir / "concat.txt"
                concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in clip_paths), encoding="utf-8")
                cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(output_mp4)]
            else:
                inputs: List[str] = []
                for p in clip_paths:
                    inputs.extend(["-i", str(p)])
                filters: List[str] = []
                prev_label = "[0:v]"
                offset = durations[0] - effective_fade
                for idx in range(1, len(clip_paths)):
                    out_label = f"[v{idx}]"
                    filters.append(
                        f"{prev_label}[{idx}:v]xfade=transition=fade:duration={effective_fade:.2f}:offset={max(0.0, offset):.2f}{out_label}"
                    )
                    prev_label = out_label
                    offset += durations[idx] - effective_fade
                cmd = [
                    "ffmpeg", "-y",
                    *inputs,
                    "-filter_complex", ";".join(filters),
                    "-map", prev_label,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-movflags", "+faststart",
                    str(output_mp4),
                ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if proc.returncode != 0:
                raise RuntimeError(f"FFmpeg assembly failed: {proc.stderr[-400:]}")

        srt_path = output_mp4.with_suffix(".srt")
        write_srt_file(shot_specs, srt_path, crossfade_sec=crossfade_sec if len(clip_paths) > 1 else 0.0)
        probed = probe_video(output_mp4)
        return {
            "output_path": str(output_mp4),
            "srt_path": str(srt_path),
            "size_bytes": output_mp4.stat().st_size,
            **probed,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
