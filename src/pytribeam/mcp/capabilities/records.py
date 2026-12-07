#!/usr/bin/python3
"""
Record Capabilities
===================

Tier 0 tools for what the server has saved: states, images, and findings.
They use only files under ``<project_dir>``, never the microscope, so they
take no hardware lock and answer even while an acquisition is running or the
microscope is unreachable.

Findings (``record_finding``, ``list_findings``) are what the agent has
learned, as opposed to what it did, which is the audit log. They go in
``notes.jsonl``, one JSON object per line, so they outlive the session that
recorded them. ``record_finding`` is the one tool here that writes a file,
and so the one that is not annotated read-only.

Every image ``iNNNN.tif`` has a sidecar ``iNNNN.yml`` written by
``collect_single_image``, holding its settings, statistics, and stage
position, so listing never has to parse TIFFs.
"""

from __future__ import annotations

import datetime
import json
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

import yaml
from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from pytribeam.mcp import audit, state
from pytribeam.mcp.capabilities import _images
from pytribeam.mcp.capabilities.state import _STATE_ID

TIER = 0

_IMAGE_ID = re.compile(r"^i\d+$")

# record_finding limits: a finding is a sentence or a short paragraph, not a log.
MAX_FINDING_CHARS = 2000
MAX_FINDING_IDS = 50

# Fields of a sidecar shown by list_images; the rest is in the sidecar itself.
LISTED = (
    "recorded_at",
    "description",
    "beam",
    "detector",
    "detector_mode",
    "resolution",
    "bit_depth",
    "hfw_mm",
    "pixel_size_nm",
    "stage_position",
    "before_state_id",
    "after_state_id",
)


def sidecar_path(image: Path) -> Path:
    return image.with_suffix(".yml")


def read_sidecar(image: Path) -> Optional[Dict[str, Any]]:
    """The sidecar for *image*, or None if it has none (or it is unreadable)."""
    path = sidecar_path(image)
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except yaml.YAMLError:
        return None


def image_ids(images_dir: Path) -> List[str]:
    """Saved image ids, oldest first."""
    if not images_dir.is_dir():
        return []
    ids = (p.stem for p in images_dir.glob("i*.tif") if _IMAGE_ID.match(p.stem))
    return sorted(ids, key=lambda image_id: int(image_id[1:]))


def image_content(
    path: Path,
    max_px: int,
    region: Optional[Dict[str, float]] = None,
    grid: bool = False,
    fmt: str = "jpeg",
    stretch: str = "none",
) -> tuple:
    """Load *path* and return ``(stats, preview_info, Image)``.

    Statistics are for the region shown (the whole image if *region* is None),
    at full resolution, and never affected by *stretch*. *fmt* is the preview
    encoding, "jpeg" or "png"; *stretch* is "none" or "percentile".
    """
    data, bits = _images.load(path)
    shown, bounds = _images.crop(data, region)
    encoded, info = _images.preview(
        shown,
        bits,
        max_px,
        grid=grid,
        origin=(bounds["left"], bounds["top"]),
        fmt=fmt,
        stretch=stretch,
    )
    info["region_px"] = bounds
    info["full_size"] = {"width": data.shape[1], "height": data.shape[0]}
    return _images.stats(shown, bits), info, Image(data=encoded, format=fmt)


def register(add, config, connection) -> None:
    """Register this module's tools."""
    images_dir = config.images_dir
    states_dir = config.states_dir
    notes_path = config.project_dir / "notes.jsonl"
    notes_lock = threading.Lock()  # these tools run alongside each other

    def record_finding(
        text: str,
        image_ids: Optional[List[str]] = None,
        state_ids: Optional[List[str]] = None,
    ) -> dict:
        """Save something you have learned, so it outlives this session.

        Use it whenever you find something you would need again, or that the
        user would want if this session ended now: a feature's location and
        the settings that resolve it, a working focus, a dead end and why.
        The conversation can run out or be lost; findings stay in the
        project's ``notes.jsonl`` and ``list_findings`` returns them in any
        later session.

        ``image_ids`` and ``state_ids`` point at the evidence (from
        ``collect_single_image``, ``list_images``, ``get_state``); each must
        exist. ``text`` is at most 2000 characters. Writes a file; touches no
        hardware.
        """
        text = (text or "").strip()
        if not text:
            raise ToolError("A finding needs some text.")
        if len(text) > MAX_FINDING_CHARS:
            raise ToolError(
                f"A finding is at most {MAX_FINDING_CHARS} characters (got "
                f"{len(text)}); record several shorter findings instead."
            )
        image_ids, state_ids = list(image_ids or []), list(state_ids or [])
        if len(image_ids) + len(state_ids) > MAX_FINDING_IDS:
            raise ToolError(
                f"At most {MAX_FINDING_IDS} image and state ids per finding."
            )
        missing = [
            i
            for i in image_ids
            if not (_IMAGE_ID.match(i) and (images_dir / f"{i}.tif").is_file())
        ]
        missing += [
            i
            for i in state_ids
            if not (_STATE_ID.match(i) and (states_dir / f"{i}.yml").is_file())
        ]
        if missing:
            raise ToolError(
                f"No image or state with id {', '.join(map(repr, missing))}; "
                "list_images and list_states show the saved ids."
            )

        note = {
            "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "session": audit.SESSION_ID,
            "op_id": audit.current_op_id(),
            "text": text,
            "image_ids": image_ids,
            "state_ids": state_ids,
        }
        with notes_lock:
            notes_path.parent.mkdir(parents=True, exist_ok=True)
            with open(notes_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(note) + "\n")
                f.flush()
        return {"recorded": True, **note}

    def list_findings(limit: int = 20) -> dict:
        """List the most recent findings, oldest first, from every session.

        Call it at the start of a session, after ``get_recent_activity``, to
        pick up where earlier work left off. ``limit`` caps how many are
        returned (at most 200); ``total`` is how many exist. Reads a file only.
        """
        limit = max(0, min(int(limit), 200))
        notes = []
        if notes_path.is_file():
            with open(notes_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            notes.append(json.loads(line))
                        except json.JSONDecodeError:
                            notes.append({"unreadable": line.strip()})
        return {"total": len(notes), "findings": notes[-limit:] if limit else []}

    def list_states(limit: int = 20) -> dict:
        """List the most recent saved states, oldest first.

        Includes states from earlier sessions in this project. ``limit`` caps
        how many are returned; ``total`` is how many exist. Pass ids to
        ``compare_states``. Reads files only; touches no hardware.
        """
        ids = sorted(
            (p.stem for p in states_dir.glob("s*.yml") if _STATE_ID.match(p.stem)),
            key=lambda state_id: int(state_id[1:]),
        )
        recent = []
        for state_id in ids[-limit:] if limit > 0 else []:
            saved = state.load(states_dir / f"{state_id}.yml")
            recent.append(
                {
                    "state_id": state_id,
                    "recorded_at": saved["recorded_at"],
                    "description": saved.get("description") or "",
                }
            )
        return {"total": len(ids), "states": recent}

    def locate(image_id: str) -> Path:
        path = images_dir / f"{image_id}.tif"
        if not _IMAGE_ID.match(image_id) or not path.is_file():
            raise ToolError(
                f"No image with id {image_id!r}; list_images shows the saved ids."
            )
        return path

    def list_images(limit: int = 20) -> dict:
        """List the most recent saved images, oldest first, newest last.

        Includes images from earlier sessions in this project. Each entry has
        the settings it was taken with, its pixel size, the stage position
        (RAW, mm and deg, as ``get_stage_position`` reports), and the state
        ids from before and after it was taken. ``limit`` caps how many are
        returned; ``total`` is how many exist. Pass an ``image_id`` to
        ``view_image`` to see one. Reads files only; touches no hardware.
        """
        ids = image_ids(images_dir)
        recent = []
        for image_id in ids[-limit:] if limit > 0 else []:
            path = images_dir / f"{image_id}.tif"
            side = read_sidecar(path)
            entry: Dict[str, Any] = {"image_id": image_id}
            if side is None:
                entry["note"] = "no record of how this image was taken"
                entry["size_bytes"] = path.stat().st_size
            else:
                entry.update({key: side.get(key) for key in LISTED})
            recent.append(entry)
        return {"total": len(ids), "images": recent}

    def view_image(
        image_id: str,
        region: Optional[Dict[str, float]] = None,
        max_px: int = 768,
        grid: bool = False,
        preview_format: Literal["jpeg", "png"] = "jpeg",
        stretch: Literal["none", "percentile"] = "none",
    ) -> List[Union[dict, Image]]:
        """Show a saved image, or part of it, without taking a new one.

        ``region`` crops before downsampling, so a small region is seen at up
        to full resolution: ``{"left", "top", "width", "height"}`` as
        fractions 0-1 of the full image, origin at the top left. Use it to
        zoom in on a feature or to check focus, rather than asking for a
        larger picture of the whole image.

        Every picture stays in your context for the rest of the session, so
        take it only as large as you need. ``max_px`` is its long edge
        (capped at 1568). It is JPEG by default, which is several times
        smaller than PNG for noisy images; ask for ``preview_format="png"``
        only to check exact pixel values. ``preview.bytes`` is its size.

        ``grid`` draws a labelled grid (columns A, B, ..., rows 1, 2, ...)
        on the picture only, never on the saved image, and returns each
        cell's bounds in full-image pixels, so you can name a location
        ("the particle in C4") or turn it into a ``region``.

        By default the picture is not contrast-stretched: a dark or
        washed-out image looks that way, which is how to judge exposure.
        ``stretch="percentile"`` maps the region's 1st-99th percentile range
        to black-white, to see weak contrast (grains, phases, faint
        features); combine it with ``region`` to stretch only the area of
        interest. A stretched picture says nothing about exposure: judge that
        from ``stats``, which are never stretched. ``preview.mapping`` says
        which mapping was used, and ``preview.stretch`` gives the range.

        Returns the image's record, ``stats`` for the region shown (see
        ``collect_single_image``), and the picture. Reads files only; touches
        no hardware.
        """
        path = locate(image_id)
        try:
            image_stats, info, picture = image_content(
                path, max_px, region, grid, fmt=preview_format, stretch=stretch
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        record = read_sidecar(path) or {}
        return [
            {
                "image_id": image_id,
                **{key: record.get(key) for key in LISTED if key in record},
                "pixel_size_nm": record.get("pixel_size_nm"),
                "stats": image_stats,
                "preview": info,
            },
            picture,
        ]

    # record_finding writes a file, so it is not read-only, though it is tier 0
    # and touches no hardware.
    add(record_finding, uses_microscope=False)
    add(list_findings, read_only=True, uses_microscope=False)
    add(list_states, read_only=True, uses_microscope=False)
    add(list_images, read_only=True, uses_microscope=False)
    add(view_image, read_only=True, uses_microscope=False)
