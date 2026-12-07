"""Muse-only 720p intake and postproduction adapter. No network submissions.
Reuse the existing media/QC engines; human approval remains explicit.
"""
import math
from pathlib import Path
from . import media, hf16_cinema_qc

NATIVE_RESOLUTION = {"16:9": (1280, 720), "9:16": (720, 1280)}
MAX_SHOT_SECONDS = 10

def validate_muse_project(document, aspect):
    if aspect not in NATIVE_RESOLUTION:
        raise ValueError("Unsupported Muse aspect")
    script = document.get("templateJson", document)
    if not isinstance(script, dict) or not script.get("title") or not script.get("episodes"):
        raise ValueError("Missing series or episodes")
    assets = [a["name"] for a in script.get("masterAssets", [])]
    if len(set(assets)) != len(assets):
        raise ValueError("Duplicate master asset names")
    episode_numbers = set()
    for episode in script["episodes"]:
        number = episode["episodeNumber"]
        if type(number) is not int or number < 1 or number in episode_numbers:
            raise ValueError("Invalid or duplicate episode number")
        episode_numbers.add(number)
        seen = set()
        if not episode.get("scenes"):
            raise ValueError("Empty episode")
        for shot in episode["scenes"]:
            number = shot["sceneNumber"]
            if type(number) is not int or number < 1 or number in seen:
                raise ValueError("Invalid or duplicate scene number")
            seen.add(number)
            seconds = shot.get("durationSeconds", MAX_SHOT_SECONDS)
            if type(seconds) is not int or not 0 < seconds <= MAX_SHOT_SECONDS:
                raise ValueError("Shot duration must be 1-10 seconds (planning limit)")
            if not str(shot.get("videoPrompt") or "").strip():
                raise ValueError("Missing video prompt")
            if set(shot.get("assetNames", [])) - set(assets):
                raise ValueError("Unknown master asset")
    return script

def verify_native_video(path, aspect, expected_hash=None):
    if aspect not in NATIVE_RESOLUTION:
        raise ValueError("Unsupported Muse aspect")
    digest = media.file_sha256(path)
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("Source SHA256 mismatch")
    info = media.probe_media(path)
    if (info["width"], info["height"]) != NATIVE_RESOLUTION[aspect]:
        raise ValueError("Muse source must be native 720p at selected aspect")
    duration = info["duration_seconds"]
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid source duration")
    if media.file_sha256(path) != digest:
        raise ValueError("Source changed during verification")
    return {"sha256": digest, "technical": info}

def inspect_shot(shot, root, aspect, audio=None, model_path=None):
    verified = verify_native_video(shot["media_path"], aspect, shot["media_hash"])
    report, folder = hf16_cinema_qc.inspect(shot, root, audio=audio, model_path=model_path)
    if report.get("media_hash") != verified["sha256"]:
        raise ValueError("QC source mismatch")
    return report, folder

def render_approved_episode(shots, output, aspect, progress=None):
    """Caller supplies explicitly approved records from the authoritative store.
    Never generate, upscale or overwrite approved source clips.
    """
    if not shots:
        raise ValueError("No approved shots")
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Output already exists; choose a new draft")
    sources = []
    for shot in shots:
        if shot.get("status") != "QC_PASS":
            raise ValueError("Every shot must be approved")
        path = Path(shot["media_path"]).resolve()
        if path == output:
            raise ValueError("Output aliases a source")
        verify_native_video(path, aspect, shot["media_hash"])
        sources.append(path)
    result = media.render_clips(sources, output, aspect=aspect, progress=progress)
    verify_native_video(output, aspect)
    for shot, path in zip(shots, sources):
        if media.file_sha256(path) != shot["media_hash"]:
            raise ValueError("Source changed during render; draft requires investigation")
    return result
