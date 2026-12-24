# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded Linux support for the original single-project Compose ledger."""
from pathlib import Path


def direct(value, suffix):
    path = Path(value)
    if not path.is_absolute() or path.suffix.lower() != suffix or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Use a direct absolute local " + suffix + " file")
    return path


def check_request(req, registered_root=None):
    if req.get("schema") != "surface.request.v2" or req.get("edit", {}).get("op") != "compose":
        raise ValueError("Linux project entry currently supports plain v2 compose")
    edit = req["edit"]
    if set(edit) != {"op","name","layers"}:
        raise ValueError("Use a registered UV with native analytic layers, without external maps or a grip mask")
    if edit["layers"]["paths"] or edit["layers"]["recipe"]["images"]:
        if registered_root is None:
            raise ValueError("External maps are not allowed in ordinary plan; use explicit plan-mask for one coverage PNG")
        from .linux_mask_input import registered
        registered(req, registered_root)
    direct(req["source"], ".blend")


def check_images(images):
    """Conservative Linux-only eligibility; no decoder for sequences, videos or UDIMs."""
    for image in images:
        if image.source in ("GENERATED", "VIEWER"):
            continue
        if (image.source != "FILE" or len(image.packed_files) != 1 or
                not image.packed_file or image.packed_file.size <= 0):
            raise ValueError(f"Unsupported or unpacked image in Compose source: {image.name} ({image.source})")
