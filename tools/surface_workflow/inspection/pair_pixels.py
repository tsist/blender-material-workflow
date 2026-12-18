"""Use the bundled pixel reader when inspection.execute runs outside Blender Python."""
if __name__ == "__main__":
    from pathlib import Path
    import json
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from surface_workflow.inspection.pair import _compare
    from surface_workflow.jobs import encode

    sys.stdout.buffer.write(encode(_compare(*json.load(sys.stdin.buffer))))
