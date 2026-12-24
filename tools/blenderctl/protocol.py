# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface distribution of the blenderctl envelope and status codes."""
import json
import os
import sys
from pathlib import Path

VERSION = "0.9.0"
SCHEMA = "1.0"
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLENDER = Path(os.environ.get("SURFACE_BLENDER") or
                       ROOT / "runtime/blender/releases/5.3.0" / ("blender-5.3.0-linux-x64/blender" if sys.platform=="linux" else "blender-5.3.0-windows-x64/blender.exe"))
DEFAULT_JOBS = ROOT / "runtime/blenderctl/jobs"
CODES = {"INVALID_REQUEST": 2, "NOT_FOUND": 3, "CONFLICT": 4,
         "WORKER_FAILED": 5, "TIMEOUT": 6, "CANCELLED": 7,
         "VALIDATION_FAILED": 8, "IO_ERROR": 9, "UNSUPPORTED": 10, "RESOURCE_LIMIT":11, "RATE_LIMITED":12, "ARTIFACT_UNAVAILABLE":13}


class Failure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def envelope(command=None, job_id=None, data=None, error=None, artifacts=None):
    return {"schema_version": SCHEMA, "cli_version": VERSION, "command": command,
            "job_id": job_id, "ok": error is None, "data": data,
            "error": error, "artifacts": artifacts or {}}
