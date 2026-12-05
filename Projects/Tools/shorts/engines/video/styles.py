"""
Kestrel Shorts - Production styles
==================================

A production style is the finishing recipe of a video: which animation vocabulary the editor may use, how playful it
is, and which finishing agents run after the directors. Profiles live in core/registry/styles/<style_id>.json; a
channel picks one with "production_style" in its JSON (default: narrative_story). Nothing here decides a number: the
profile lists NAMES the Remotion renderer draws, and the agents and the compiler choose from them.

To try a style on a channel that has another one, set an environment variable for the PowerShell session:

    $env:KESTREL_STYLE = "motion_graphics"      # every command now treats the run as motion_graphics
    Remove-Item Env:KESTREL_STYLE               # back to the channel's own style
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

from core import config

DEFAULT_STYLE = "narrative_story"
TIERS = ("calm", "steady", "high")
_ENERGY = {"hush": "calm", "calm": "calm", "steady": "steady", "rising": "steady", "intense": "high", "peak": "high"}
_REQUIRED = ("style_id", "tiers")


class StyleError(RuntimeError):
    pass


def _styles_dir() -> Path:
    return Path(config.SHORTS_ROOT) / "core" / "registry" / "styles"


def load_style(style_id: str) -> Dict[str, Any]:
    path = _styles_dir() / f"{style_id}.json"
    if not path.is_file():
        known = ", ".join(sorted(p.stem for p in _styles_dir().glob("*.json"))) or "none"
        raise StyleError(f"No style profile {style_id!r} in {_styles_dir()} (known: {known}).")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise StyleError(f"{path} is not valid JSON: {exc}") from exc
    missing = [k for k in _REQUIRED if k not in data]
    if missing:
        raise StyleError(f"{path} is missing {', '.join(missing)}.")
    for tier in TIERS:
        for key in ("transitions", "backdrops", "text_motions", "overlays"):
            if key not in (data["tiers"].get(tier) or {}):
                raise StyleError(f"{path}: tiers.{tier}.{key} is missing.")
    return data


def channel_style_id(channel_id: str) -> str:
    path = Path(config.SHORTS_ROOT) / "core" / "registry" / "channels" / f"{channel_id}.json"
    if not path.is_file():
        return DEFAULT_STYLE
    try:
        return str(json.loads(path.read_text(encoding="utf-8-sig")).get("production_style") or DEFAULT_STYLE)
    except ValueError as exc:
        raise StyleError(f"{path} is not valid JSON: {exc}") from exc


def resolve(channel_id: str, override: str = "") -> Dict[str, Any]:
    """The style of a run: the KESTREL_STYLE environment variable (or `override`), else the channel's production_style."""
    return load_style(override or os.environ.get("KESTREL_STYLE", "").strip() or channel_style_id(channel_id))


def energy_tier(energy: str) -> str:
    """The Voice Director's energy words (hush ... peak) in three tiers: calm, steady, high."""
    return _ENERGY.get(str(energy).lower(), "steady")


def options(style: Dict[str, Any], energy: str) -> Dict[str, Any]:
    tier = energy_tier(energy)
    return {"tier": tier, **{k: list(v) for k, v in style["tiers"][tier].items()}}
