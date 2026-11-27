"""Placeholder data for milestone 0.

The app shell shows a realistic project so every screen can be laid out and
tried before the features behind it exist. Each later milestone replaces a
part of this with the real thing; when nothing uses it any more, it goes.
"""
from __future__ import annotations

import copy

_RECIPE_A = {
    "name": "Upscale and finish a season",
    "video": {
        "enabled": True,
        "layers": [
            {"id": "l1", "type": "filter", "title": "Denoise", "summary": "Light", "enabled": False,
             "settings": [{"id": "strength", "label": "Strength", "min": 0, "max": 10, "step": 1, "value": 2}],
             "help": "Light spatial denoise. 0 removes this layer from the job."},
            {"id": "l2", "type": "model", "title": "Model", "summary": "PLKSR Mini V2 · 2×", "enabled": True,
             "settings": [], "help": "Upscales with an AI model. Models arrive in milestone 1."},
            {"id": "l3", "type": "recover", "title": "Recover Detail", "summary": "20", "enabled": True,
             "settings": [{"id": "amount", "label": "Amount", "min": 0, "max": 100, "step": 1, "value": 20}],
             "help": "Mixes source brightness back into the result. 0 removes this layer from the job."},
        ],
    },
    "encode": {
        "enabled": True,
        "title": "AV1 · 10-bit",
        "summary": "Quality 18",
        "mode": "simple",
        "simple": {"encoder": "av1", "rate": "quality", "quality": 18, "bitrate": 4000, "preset": "6",
                   "depth": 10, "tune": "", "keep_hdr": True},
        "advanced": "",
    },
    "tracks": {
        "enabled": True,
        "items": [
            {"id": "t1", "title": "Audio & subtitles", "summary": "2 audio · 1 sub", "enabled": True},
            {"id": "t2", "title": "Episode names", "summary": "Show S01E02", "enabled": True},
        ],
    },
    "output": {"container": "MKV", "folder": "…/Season 01 (Amberkit)", "video_only": False},
}

_RECIPE_B = copy.deepcopy(_RECIPE_A)
_RECIPE_B["name"] = "Upscale and finish a season (HDR)"
_RECIPE_B["encode"] = {
    "enabled": True,
    "title": "HEVC · 10-bit",
    "summary": "Quality 20",
    "mode": "simple",
    "simple": {"encoder": "hevc", "rate": "quality", "quality": 20, "bitrate": 8000, "preset": "slow",
               "depth": 10, "tune": "", "keep_hdr": True},
    "advanced": "",
}

DEMO_PROJECT = {
    "name": "Example Show",
    "folder": "Example Show / Season 01",
    "groups": [
        {"id": "A", "kind": "video", "recipe": _RECIPE_A},
        {"id": "B", "kind": "encode", "recipe": _RECIPE_B},
    ],
    "sources": [
        {"id": "s1", "name": "S01E01.mkv", "ticked": True, "status": "done", "progress": 100, "badges": [], "group": "A", "layout": "L1",
         "info": "1920×1080 · 23.976 fps · 23:40"},
        {"id": "s2", "name": "S01E02.mkv", "ticked": True, "status": "running", "progress": 61, "badges": [], "group": "A", "layout": "L1",
         "info": "1920×1080 · 23.976 fps · 23:40"},
        {"id": "s3", "name": "S01E03.mkv", "ticked": True, "status": "queued", "progress": 0, "badges": [], "group": "A", "layout": "L1",
         "info": "1920×1080 · 23.976 fps · 23:41"},
        {"id": "s4", "name": "S01E04.mkv", "ticked": True, "status": "queued", "progress": 0, "badges": [], "group": "A", "layout": "L1",
         "info": "1920×1080 · 23.976 fps · 23:40"},
        {"id": "s5", "name": "S01E05.mkv", "ticked": False, "status": "idle", "progress": 0, "badges": ["HDR"], "group": "B", "layout": "L1",
         "info": "3840×2160 · 23.976 fps · 23:42 · HDR10"},
        {"id": "s6", "name": "S01E06.mkv", "ticked": False, "status": "idle", "progress": 0, "badges": [], "group": "A", "layout": "L1",
         "info": "1920×1080 · 23.976 fps · 23:40"},
        {"id": "s7", "name": "NCOP.mkv", "ticked": True, "status": "queued", "progress": 0, "badges": [], "group": "A", "layout": "L2",
         "info": "1920×1080 · 23.976 fps · 1:30"},
        {"id": "s8", "name": "NCED.mkv", "ticked": True, "status": "queued", "progress": 0, "badges": [], "group": "A", "layout": "L2",
         "info": "1920×1080 · 23.976 fps · 1:30"},
    ],
    # Track layouts: files in a group whose audio and subtitle tracks match share one.
    "layouts": [
        {"id": "L1", "tracks": [
            {"id": "a1", "kind": "Audio", "n": 1, "lang": "Japanese", "fmt": "FLAC 2.0", "name": "Japanese · FLAC 2.0", "keep": True, "default": True},
            {"id": "a2", "kind": "Audio", "n": 2, "lang": "English", "fmt": "AC-3 5.1", "name": "English · AC-3 5.1", "keep": True, "default": False},
            {"id": "a3", "kind": "Audio", "n": 3, "lang": "English", "fmt": "AAC 2.0", "name": "Commentary", "keep": False, "default": False},
            {"id": "s1", "kind": "Subtitles", "n": 1, "lang": "English", "fmt": "ASS", "name": "English · Full", "keep": True, "default": True},
            {"id": "s2", "kind": "Subtitles", "n": 2, "lang": "English", "fmt": "ASS", "name": "Signs & songs", "keep": False, "default": False},
            {"id": "f", "kind": "Fonts", "n": 0, "lang": "", "fmt": "", "name": "6 attachments", "keep": True, "default": False},
            {"id": "c", "kind": "Chapters", "n": 0, "lang": "", "fmt": "", "name": "5 chapters", "keep": True, "default": False},
        ]},
        {"id": "L2", "tracks": [
            {"id": "a1", "kind": "Audio", "n": 1, "lang": "Japanese", "fmt": "FLAC 2.0", "name": "Japanese · FLAC 2.0", "keep": True, "default": True},
            {"id": "s1", "kind": "Subtitles", "n": 1, "lang": "English", "fmt": "ASS", "name": "Songs", "keep": True, "default": True},
            {"id": "f", "kind": "Fonts", "n": 0, "lang": "", "fmt": "", "name": "2 attachments", "keep": True, "default": False},
        ]},
    ],
    "recipes": [
        "Upscale 2× (pick a model)",
        "Upscale and finish a season",
        "Clean up: light denoise",
        "Shrink: AV1",
        "Shrink: HEVC",
        "Remux: keep chosen languages",
        "Fix names and metadata",
    ],
    "queue": [
        {"id": "q1", "source": "s1", "name": "S01E01.mkv", "kind": "video", "route": "Upscale → encode → mux",
         "state": "done", "progress": 100, "detail": "Finished in 38 min"},
        {"id": "q2", "source": "s2", "name": "S01E02.mkv", "kind": "video", "route": "Upscale → encode → mux",
         "state": "running", "progress": 61, "detail": "Limited by GPU · 14.2 fps"},
        {"id": "q3", "source": "s3", "name": "S01E03.mkv", "kind": "video", "route": "Upscale → encode → mux",
         "state": "queued", "progress": 0, "detail": "Waiting"},
        {"id": "q4", "source": "s4", "name": "S01E04.mkv", "kind": "video", "route": "Upscale → encode → mux",
         "state": "queued", "progress": 0, "detail": "Waiting"},
    ],
    "log": [
        {"time": "21:02:11", "level": "info", "text": "Project opened: Example Show / Season 01 (6 files)"},
        {"time": "21:02:15", "level": "info", "text": "Engine found for PLKSR Mini V2 · 1920×1080 · FP16"},
        {"time": "21:02:16", "level": "info", "text": "S01E01.mkv: started (VapourSynth → FFmpeg → mux)"},
        {"time": "21:40:02", "level": "ok", "text": "S01E01.mkv: finished, output verified and renamed into place"},
        {"time": "21:40:03", "level": "info", "text": "S01E02.mkv: started (VapourSynth → FFmpeg → mux)"},
        {"time": "21:40:03", "level": "warn", "text": "S01E05.mkv is HDR10. Its group keeps HDR through the encode."},
    ],
    "preview": {"source": "s2", "frame": 14212, "position": "00:09:52", "duration": "00:23:40",
                "source_size": [1920, 1080], "result_size": [3840, 2160], "trim": [0.12, 0.80], "playhead": 0.41},
    "engine": {"state": "ready", "text": "Engine ready · 1920×1080 · 16-bit"},
}


def demo_project() -> dict:
    return copy.deepcopy(DEMO_PROJECT)
