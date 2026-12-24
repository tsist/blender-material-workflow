# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone Surface CLI and action discovery. No addon installation required."""
import json
import sys
from protocol import DEFAULT_BLENDER, ROOT, CODES, Failure, envelope, read_json
from surface_cli import Parser, dispatch


def linux():
    return sys.platform == "linux"


def attach_launcher(row):
    launcher = ROOT / ("blenderctl" if linux() else "blenderctl.ps1")
    args = [str(launcher), *row["cli_command"].split()]
    row["launchers"] = [dict(command_argv=args, argv=args + ["--help"],
                             file_present=launcher.is_file())]
    return row


def discover(argv):
    p = Parser(prog="blenderctl discover")
    p.add_argument("--product", choices=["surface"], default="surface")
    p.add_argument("--action")
    p.add_argument("--actions", action="store_true")
    p.add_argument("--limit", type=int, default=100)
    args = p.parse_args(argv)
    if args.limit < 1:
        p.error("--limit must be positive")
    product, = read_json(ROOT / "tools/blenderctl/registry.json")["standalone_products"]
    catalog = product["additional_actions"]
    if linux():
        from linux_surface import rows as local_rows
        catalog = [dict(row, host_supported=row["action_id"]=="surface.describe",
                        host_scope="Linux: metadata only" if row["action_id"]=="surface.describe"
                                   else "Windows-managed action; not supported on Linux",
                        upstream_status=row["status"],
                        status="接口查询" if row["action_id"]=="surface.describe" else "本机不支持")
                   for row in catalog] + [dict(row, host_supported=True) for row in local_rows()]
        catalog.append(dict(action_id="surface-project.compose", cli_command="surface-project",
                            label="Existing project: single-object layered coating on a new private candidate",
                            product="Surface Workflow", version="0.9.0", status="source route",
                            host_supported=True, host_scope="Linux x86_64 private single-project Compose only",
                            evidence_file="docs/LINUX-PROJECT.md"))
        catalog.append(dict(action_id="surface-batch.compose",cli_command="surface-batch",label="Pause and resume checked multi-object Compose on one new candidate",
                            product="Surface Workflow",version="0.9.0",status="source route",host_supported=True,
                            host_scope="Linux private native-layer batch, 2–8 independent meshes",evidence_file="docs/LINUX-COMPOSE-BATCH.md"))
    rows = [attach_launcher(row) for row in catalog
            if args.action is None or row["action_id"] == args.action]
    if not rows:
        raise Failure("NOT_FOUND", "Unknown Surface action")
    return envelope("discover", data=dict(product="surface", version="0.9.0",
                    selected_blender=dict(file=str(DEFAULT_BLENDER.resolve()), version="5.3.0",
                        available=DEFAULT_BLENDER.is_file(), verified=False),
                    actions=dict(total=len(rows), items=rows[:args.limit])))


def main(argv):
    if not argv or argv == ["--help"]:
        if linux():
            print("blenderctl surface-batch --help  |  blenderctl surface-project --help  |  blenderctl surface-local --help  |  blenderctl discover --product surface --actions")
            return 0
        print("blenderctl.ps1 [--jobs-dir DIR] [--timeout SECONDS] [--compact] surface --help")
        print("blenderctl.ps1 discover --product surface --actions --limit 100")
        return 0
    args = list(argv)
    options = []
    seen = set()
    try:
        while args and args[0].startswith("--"):
            key, eq, value = args.pop(0).partition("=")
            if key in seen:
                raise Failure("INVALID_REQUEST", f"Repeated option {key}")
            seen.add(key)
            if key in ("--jobs-dir", "--timeout"):
                if not eq and args:
                    value = args.pop(0)
                if not value.strip() or value.startswith("--"):
                    raise Failure("INVALID_REQUEST", f"Missing {key} value")
                options.append(key + "=" + value)
            elif key in ("--compact", "--full", "--async") and not eq:
                if key != "--compact":
                    options.append(key)
            else:
                raise Failure("INVALID_REQUEST", f"Unsupported option {key}")
        if linux() and args and args[0]=="surface-batch":
            if options or seen:raise Failure("INVALID_REQUEST","Use settings after surface-batch")
            import subprocess
            return subprocess.run([sys.executable,"-B",str(ROOT/"scripts/linux_native/compose_batch.py"),*args[1:]]).returncode
        if linux() and args and args[0] == "surface-project":
            if options or seen:
                raise Failure("INVALID_REQUEST", "Use explicit project settings after surface-project")
            import subprocess
            return subprocess.run([sys.executable,"-B",str(ROOT/"scripts/linux_native/project_cli.py"),*args[1:]]).returncode
        if linux() and args and args[0] == "surface-local":
            if options or seen:
                raise Failure("INVALID_REQUEST", "surface-local does not accept global job options")
            from linux_surface import main as local_main
            return local_main(args[1:])
        if args and args[0] == "surface":
            if linux():
                from linux_surface import managed
                return dispatch(DEFAULT_BLENDER, options, args[1:], compact="--compact" in seen, executor=managed)
            return dispatch(DEFAULT_BLENDER, options, args[1:], compact="--compact" in seen)
        if args and args[0] == "discover" and not options:
            print(json.dumps(discover(args[1:]), ensure_ascii=False))
            return 0
        raise Failure("INVALID_REQUEST", "Use surface or discover")
    except Failure as exc:
        print(json.dumps(envelope(error=dict(code=exc.code, message=str(exc))), ensure_ascii=False))
        return CODES[exc.code]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
