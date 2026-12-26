"""Synchronous public CLI adapter. Surface owns its requests, jobs and receipts."""
import argparse
import json
from pathlib import Path
import re
import sys

from protocol import CODES, DEFAULT_JOBS, ROOT, Failure, envelope


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        raise Failure("INVALID_REQUEST", message)


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"{option_string} 只能指定一次")
        setattr(namespace, self.dest, values)


def digest(value):
    if not re.fullmatch("[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("需要 64 位小写 SHA-256")
    return value


def parser():
    p = Parser(prog="blenderctl surface", description="分层材质工作候选。同步执行，独立管理作业，不覆盖源文件。",
               epilog="全局选项 --jobs-dir DIR、--timeout 秒、--compact 放在 surface 之前。不支持 --async。")
    p.add_argument("--jobs-dir", default=DEFAULT_JOBS, help=argparse.SUPPRESS)
    p.add_argument("--timeout", type=int, default=120, help=argparse.SUPPRESS)
    p.add_argument("--full", action="store_true", help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="operation", required=True)

    def operation(name, help_text):
        cmd = sub.add_parser(name, help=help_text, description=help_text)
        cmd.register("action", None, Once)
        return cmd

    operation("describe", "查询当前接口及适用范围")
    for name, description in (
        ("tile-author", "创建或检查平铺创作工程，预演分件改色或显隐，按计划另存新候选"),
        ("tile-direction", "独立平面接收检查，区分映射转向与实际 UV 切线转向"),
        ("tile-retrieve", "用内置库身份取用材质，在新工程保存并冷开核对控制与打包图"),
        ("tile-finish", "从单周期贴图制作可调材质，复开、实改导出并在独立进程重建对照"),
        ("tile-bake", "单周期自烘、投射或接入平铺图。可选 relief 分频与材质置换，studio.proof 核对基础球、四角、换光和贴图重建"),
        ("strokes", "在灰度遮罩上增减笔迹、保护禁改区、撤销与复核"),
        ("procedural", "按真实尺度预演、生成和复查程序材质，支持无 UV 或已有贴图混层"),
        ("revision-check", "逐槽核对两版公开清单、改动通道与禁改范围，识别未更新和越界改图"),
        ("recipe", "按图层批量编译接图请求，保存、检查或独立取用普通配方与单材质副本"),
        ("assembly-export", "对照原白模，按对象、槽位和已有 UV 批量导出标准贴图及公开清单"),
        ("assembly-receive", "只用原白模、公开清单和贴图重建材质，断开暂存输入后独立重开"),
        ("inspection", "按清单拍摄和复核候选，或登记、复查审看意见。不会自动签收"),
    ):
        cmd = operation(name, description)
        if name == "tile-author":
            cmd.epilog = ("surface.tile.author.v1 支持 create / inspect / plan / build。"
                          "只在独立副本工作，改一个周期会在所有重复位置生效。"
                          "先检查选区图，再用相同 --jobs-dir 和计划摘要构建。")
        if name == "tile-bake":
            cmd.epilog = ("surface.tile.v1 支持 material / projection / maps / verify。"
                          "仅产出独立材质与周期图。relief 可由完整高度和法线自动分频，或给定 16 位 displacement 与 detail_normal。"
                          "studio.proof 可增加两极、改名 UV、跨缝和置换对照。技术回执不代表美术签收。")
            cmd.add_argument("--rebuild-check", action="store_true", default=None,
                             help="另从 PNG 重建，逐引擎对比同视图 RGB。需要 preview 非零")
            cmd.add_argument("--strict-inputs", action="store_true", default=None,
                             help="material/projection 在烘焙前拒绝遗漏的非默认或已连接原理化输入")
        cmd.add_argument("--request", required=True, metavar="PATH", help="本地请求 JSON 的直接绝对路径")
        cmd.add_argument("--expected-sha256", required=True, type=digest, metavar="SHA",
                         help="请求文件原始字节的小写 SHA-256")
    inspect = operation("inspect", "读取已保存工程，检查目标对象与材质槽")
    inspect.add_argument("file", metavar="FILE", help="源 .blend 工程")
    inspect.add_argument("--object", metavar="NAME", help="目标对象名")
    inspect.add_argument("--slot", type=int, metavar="N", help="材质槽索引，从 0 开始")
    plan = operation("plan", "读取请求并预演，检查接线和影响范围")
    plan.add_argument("--request", required=True, metavar="PATH", help="请求 JSON 路径")
    run = operation("run", "按请求或已核摘要的计划生成工作候选，默认独立检查")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--request", metavar="PATH", help="直接运行的请求 JSON 路径")
    source.add_argument("--plan", metavar="PATH", help="已预演的计划 JSON 路径，须同时给出 --expected-sha256")
    verify = operation("verify", "对工作候选执行独立检查")
    observe = operation("observe", "对已通过独立复验的工作候选进行多角度与逐通道审看")
    accept = operation("accept", "按检查回执及审看记录推进 jobs_dir/surface 内的工作版本，保留源工程")
    accept.add_argument("--review", required=True, metavar="PATH", help="审看记录 JSON 路径")
    lookup = operation("lookup", "查询请求状态及已有回执")
    recover = operation("recover", "核对登记状态后恢复检查或重试")
    recover.add_argument("--action", required=True, choices=("verify", "retry"), help="恢复动作")
    export = operation("export", "从受检的单槽工作候选导出标准贴图、几何和清单")
    export.add_argument("--file", required=True, metavar="FILE", help="源 .blend 工程绝对路径")
    export.add_argument("--object", required=True, metavar="NAME", help="目标网格对象名")
    export.add_argument("--uv", required=True, metavar="NAME", help="作者材质使用的 UV 层")
    export.add_argument("--resolution", type=int, metavar="N", help="正方形边长，64–2048 像素，默认 512")
    rebuild = operation("rebuild", "从可信清单和标准贴图重建独立接收工程并冷开检查")
    rebuild.add_argument("--manifest", required=True, metavar="FILE", help="manifest.json 绝对路径")
    for cmd in (export, rebuild):
        cmd.add_argument("--render", action="store_true", help="渲染双引擎对照")
        cmd.add_argument("--diagnostics", action="store_true", help="保留图层权重或接收端解码样本")
        cmd.add_argument("--require-face-boundaries", action="store_true",
                         help="要求保留面界，无法保证时拒绝交换")
    transfer = operation("transfer", "按已冻结的对应计划跨网格转移材质，生成候选并复验，不签收")
    transfer.add_argument("--request", required=True, metavar="PATH",
                          help="surface.transfer.v1 请求 JSON 的本地绝对路径")
    status = operation("transfer-status", "查询转移状态及 state_sha256，复查已完成候选的证据")
    resume = operation("transfer-recover", "按最近一次状态摘要恢复中断的材质转移")
    reuse = operation("reuse", "从打包工程取用普通图层，在另一网格空槽上独立建材质，复验后返回本地候选")
    reuse.add_argument("--request", required=True, metavar="PATH",
                       help="surface.reuse.v1 请求 JSON 的本地绝对路径，含来源、目标和适配依据")
    batch_plan = operation("batch-plan", "预演一批空槽接图或一批普通图层修订。保留计划，用相同参数运行 batch 继续。")
    batch = operation("batch", "执行批量接图或批量修订，同批不可混用。独立重开核验候选，不签收。中断后用 batch-recover。")
    for cmd in (batch_plan, batch):
        cmd.add_argument("--request", required=True, metavar="PATH",
                         help="surface.batch.v1 请求 JSON 的本地绝对路径，含 1–64 个对象与槽位组合")
    batch_status = operation("batch-status", "核查批次及已提交的证据，返回 state_sha256 与 next_action")
    batch_recover = operation("batch-recover", "按最新状态摘要续跑中断的批次。单独预演中断时只恢复预演。")
    for cmd in (transfer, status, resume, reuse, batch_plan, batch, batch_status, batch_recover):
        cmd.add_argument("--request-id", required=True, metavar="TOKEN",
                         help="同一作业目录下的请求号，1–64 位小写字母、数字、下划线或连字符，首位为字母或数字")
    portable = operation("portable", "生成仅限本机验证的材质副本、预览和清单，不允许发布或分发")
    portable.add_argument("--params", required=True, metavar="PATH",
                          help="参数 JSON，包含 file、expected_sha256、object、uv、route、definition_sha256、"
                               "trace_sha256，可同时提供 solo 和 solo_sha256")
    check = operation("portable-check", "按可信清单摘要独立复开本地材质副本，不授予分发许可")
    check.add_argument("--params", required=True, metavar="PATH",
                       help="参数 JSON，包含 manifest 和 expected_sha256，可附加来源、对象及 UV 约束")
    for cmd in (run, verify, observe, accept, lookup, recover):
        cmd.add_argument("--request-id", required=True, metavar="TOKEN", help="本工作区的请求标识")
    for cmd, target in ((inspect, "源工程"), (run, "计划文件（仅用于 --plan）"),
                        (accept, "检查回执"), (recover, "登记状态"),
                        (export, "源工程"), (rebuild, "可信导出清单"),
                        (transfer, "转移请求文件原始字节"), (resume, "transfer-status 返回的登记状态"),
                        (reuse, "取用请求文件原始字节"),
                        (batch_plan, "批次请求文件原始字节"), (batch, "批次请求文件原始字节"),
                        (batch_recover, "batch-status 返回的登记状态（data.state_sha256）")):
        cmd.add_argument("--expected-sha256", type=digest, required=cmd is not run,
                         metavar="SHA", help=target + "的小写 SHA-256")
    return p


def execute(action, params, **kwargs):
    # Keep help and discovery independent of the workflow and native runtime.
    tools = str(ROOT / "tools")
    sys.path.insert(0, tools)
    try:
        if action in ("export", "rebuild"):
            from surface_workflow.exchange.cli import execute as call
            if action == "export":
                kwargs["core"] = ROOT / "tools/surface_workflow/exchange/target/release/surface-exchange.exe"
        elif action in ("transfer", "transfer-status", "transfer-recover"):
            if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", params["request_id"]):
                raise Failure("INVALID_REQUEST", "无效的材质转移请求号")
            if action == "transfer" and not Path(params["request"]).is_absolute():
                raise Failure("INVALID_REQUEST", "--request 需要本地绝对路径")
            from surface_workflow.transfer.cli import execute as call
        elif action in ("reuse", "batch-plan", "batch", "batch-status", "batch-recover"):
            if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", params["request_id"]):
                raise Failure("INVALID_REQUEST", "无效的材质请求号")
            if action in ("reuse", "batch-plan", "batch"):
                path = Path(params["request"])
                if (not re.match(r"^[a-zA-Z]:[\\/]", params["request"]) or ":" in params["request"][2:]
                        or path.suffix.lower() != ".json" or ".." in path.parts):
                    raise Failure("INVALID_REQUEST", "--request 需要本地 JSON 文件的直接绝对路径")
            if action == "reuse":
                from surface_workflow.reuse.cli import execute as call
            else:
                from surface_workflow.batch.cli import execute as call
        elif action in ("portable", "portable-check"):
            from surface_workflow.jobs import Failure as InputFailure, read
            try:
                params = read(params["params"])
            except InputFailure as exc:
                raise Failure(exc.code, str(exc)) from exc
            except FileNotFoundError as exc:
                raise Failure("NOT_FOUND", str(exc)) from exc
            except OSError as exc:
                raise Failure("IO_ERROR", str(exc)) from exc
            except (ValueError, RecursionError) as exc:
                raise Failure("INVALID_REQUEST", str(exc)) from exc
            from surface_workflow.portable.cli import execute as call
        else:
            from surface_workflow.api import execute as call
        return call(action, params, **kwargs)
    finally:
        sys.path.remove(tools)


def dispatch(binary, options, tail, *, compact=False):
    command = "surface"
    try:
        if "--async" in options:
            raise Failure("INVALID_REQUEST", "surface 仅支持同步执行，不支持 --async")
        if tail and tail[0].startswith("--") and tail[0] != "--help":
            raise Failure("INVALID_REQUEST", "surface 后应指定动作，全局选项请放在 surface 前")
        parsed = vars(parser().parse_args([*options, *tail]))
        action = parsed.pop("operation")
        command += "." + action
        for key, value in parsed.items():
            if isinstance(value, str) and not value.strip():
                raise Failure("INVALID_REQUEST", f"{key} 不能为空")
        jobs = Path(parsed.pop("jobs_dir")).resolve()
        timeout = parsed.pop("timeout")
        parsed.pop("full")
        if timeout <= 0:
            raise Failure("INVALID_REQUEST", "--timeout 需要正整数秒")
        params = {k: v for k, v in parsed.items() if v is not None}
        if action == "run" and ("plan" in params) != ("expected_sha256" in params):
            raise Failure("INVALID_REQUEST", "--expected-sha256 仅且必须与 --plan 一起使用")
        if params.get("slot", 0) < 0:
            raise Failure("INVALID_REQUEST", "--slot 需要非负索引")
        if action == "export" and not 64 <= params.setdefault("resolution", 512) <= 2048:
            raise Failure("INVALID_REQUEST", "--resolution 需要 64–2048 之间的整数")
        result = execute(action, params, blender=str(Path(binary).resolve()), jobs_dir=str(jobs), timeout=timeout)
        code = 0 if result["ok"] else CODES.get(result["error"]["code"], CODES["WORKER_FAILED"])
        output = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":") if compact else None)
    except Exception as exc:
        name = exc.code if isinstance(exc, Failure) else "WORKER_FAILED"
        code = CODES.get(name, CODES["WORKER_FAILED"])
        output = json.dumps(envelope(command, error={"code": name, "message": str(exc)}), ensure_ascii=False)
    print(output)
    return code
