"""Read-only CLI contract tests. No Blender process or workflow files needed."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launcher
from protocol import CODES, DEFAULT_BLENDER, DEFAULT_JOBS, ROOT, envelope, read_json


SHA = "4f" * 32
SOURCE = "分层 机箱.blend"
REQUEST = "未读取的 请求.json"
TOKEN = ["--request-id", "case01"]
HASH = ["--expected-sha256", SHA]
EXPORT = ["--file", str(ROOT / SOURCE), "--object", "提 手", "--uv", "FinishUV"]
REBUILD = ["--manifest", str(ROOT / "交接" / "manifest.json")]


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("launcher.linux", return_value=False))
        self.api = Mock()
        self.exchange = Mock()
        self.transfer = Mock()
        self.batch = Mock()
        self.reuse = Mock()
        self.portable = Mock()
        self.enterContext(patch.dict(sys.modules, {"surface_workflow.api": self.api,
                                                   "surface_workflow.transfer.cli": self.transfer,
                                                   "surface_workflow.batch.cli": self.batch,
                                                   "surface_workflow.reuse.cli": self.reuse,
                                                   "surface_workflow.portable.cli": self.portable,
                                                   "surface_workflow.exchange.cli": self.exchange}))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("unexpected subprocess")))

    def route(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = launcher.main(args)
        return code, json.loads(out.getvalue())

    def test_actions(self):
        for action, argv, params in (
            ("describe", [], {}),
            ("tile-bake", ["--request", REQUEST, *HASH, "--strict-inputs", "--rebuild-check"],
             dict(request=REQUEST, expected_sha256=SHA, strict_inputs=True, rebuild_check=True)),
            *((action, ["--request", REQUEST, *HASH], dict(request=REQUEST, expected_sha256=SHA))
              for action in ("tile-bake", "tile-finish", "tile-direction", "tile-retrieve", "assembly-export", "assembly-receive", "inspection", "procedural", "revision-check", "recipe", "strokes")),
            ("inspect", [SOURCE, *HASH], dict(file=SOURCE, expected_sha256=SHA)),
            ("inspect", [SOURCE, *HASH, "--object", "提 手", "--slot", "0"],
             dict(file=SOURCE, expected_sha256=SHA, object="提 手", slot=0)),
            ("plan", ["--request", REQUEST], dict(request=REQUEST)),
            ("run", [*TOKEN, "--request", REQUEST], dict(request_id="case01", request=REQUEST)),
            ("run", [*TOKEN, "--plan", REQUEST, *HASH], dict(request_id="case01", plan=REQUEST, expected_sha256=SHA)),
            ("verify", TOKEN, dict(request_id="case01")),
            ("observe", TOKEN, dict(request_id="case01")),
            ("accept", [*TOKEN, *HASH, "--review", REQUEST],
             dict(request_id="case01", expected_sha256=SHA, review=REQUEST)),
            ("lookup", TOKEN, dict(request_id="case01")),
            ("recover", [*TOKEN, *HASH, "--action", "verify"],
             dict(request_id="case01", expected_sha256=SHA, action="verify")),
            ("recover", [*TOKEN, *HASH, "--action", "retry"],
             dict(request_id="case01", expected_sha256=SHA, action="retry")),
        ):
            with self.subTest(argv=argv):
                reply = envelope("surface." + action, job_id="unit", data={"name": SOURCE})
                self.api.execute.reset_mock()
                self.api.execute.return_value = reply
                self.assertEqual(self.route("--compact", "--jobs-dir", "job space", "--timeout", "345",
                                            "surface", action, *argv), (0, reply))
                self.api.execute.assert_called_once_with(action, params, blender=str(DEFAULT_BLENDER.resolve()),
                                                        jobs_dir=str(Path("job space").resolve()), timeout=345)

    def test_exchange(self):
        for action, argv, params in (
            ("export", EXPORT, dict(file=EXPORT[1], object=EXPORT[3], uv=EXPORT[5])),
            ("rebuild", REBUILD, dict(manifest=REBUILD[1])),
        ):
            for flags in (False, True):
                with self.subTest(action=action, flags=flags):
                    extra = ["--diagnostics", "--render", "--require-face-boundaries"] if flags else []
                    expected = dict(params, expected_sha256=SHA, diagnostics=flags, render=flags,
                                    require_face_boundaries=flags)
                    options = dict(jobs_dir=str(Path("job space").resolve()), timeout=240,
                                   blender=str(DEFAULT_BLENDER.resolve()))
                    if action == "export":
                        options["core"] = ROOT / "tools/surface_workflow/exchange/target/release/surface-exchange.exe"
                        expected["resolution"] = 2048 if flags else 512
                        if flags:
                            extra.extend(["--resolution", "2048"])
                    reply = envelope("surface." + action, job_id="unit", data={"name": SOURCE})
                    self.exchange.execute.reset_mock()
                    self.exchange.execute.return_value = reply
                    self.assertEqual(self.route("--compact", "--jobs-dir", "job space", "--timeout", "240",
                                                "surface", action, *argv, *HASH, *extra), (0, reply))
                    self.exchange.execute.assert_called_once_with(action, expected, **options)
        self.api.execute.assert_not_called()

    def test_exchange_failure(self):
        reply = envelope("surface.rebuild", job_id="unit",
                         error={"code": "EXCHANGE_FAILED", "message": "FACE_BOUNDARIES"})
        self.exchange.execute.return_value = reply
        code, result = self.route("surface", "rebuild", *REBUILD, *HASH, "--require-face-boundaries")
        self.assertNotEqual(code, 0)
        self.assertEqual(result, reply)
        self.api.execute.assert_not_called()

    def test_transfer(self):
        path = str(ROOT / REQUEST)
        for action, argv, params in (
            ("transfer", ["--request", path, *HASH], dict(request=path, expected_sha256=SHA)),
            ("transfer-status", [], {}),
            ("transfer-recover", HASH, dict(expected_sha256=SHA)),
        ):
            with self.subTest(action=action):
                reply = envelope("surface." + action, job_id="unit", data={"accepted": False})
                self.transfer.execute.reset_mock()
                self.transfer.execute.return_value = reply
                self.assertEqual(self.route("--jobs-dir", "job space", "--timeout", "240",
                                            "surface", action, *TOKEN, *argv), (0, reply))
                self.transfer.execute.assert_called_once_with(
                    action, dict(params, request_id="case01"), blender=str(DEFAULT_BLENDER.resolve()),
                    jobs_dir=str(Path("job space").resolve()), timeout=240)
        self.api.execute.assert_not_called()

    def test_reuse(self):
        # This explicitly mocks the Windows host, including its native request path.
        path = "C:/SurfaceWork/" + REQUEST
        args = ["surface", "reuse", "--request", path, *HASH, *TOKEN]
        reply = envelope("surface.reuse", job_id="fresh", data={"accepted": False})
        self.reuse.execute.return_value = reply
        self.assertEqual(self.route("--timeout", "310", *args), (0, reply))
        self.reuse.execute.assert_called_once_with(
            "reuse", dict(request=path, request_id="case01", expected_sha256=SHA),
            blender=str(DEFAULT_BLENDER.resolve()), jobs_dir=str(DEFAULT_JOBS.resolve()), timeout=310)
        refusal = envelope("surface.reuse", error={"code": "CONFLICT", "message": "来源变化"})
        self.reuse.execute.return_value = refusal
        self.assertEqual(self.route(*args), (CODES["CONFLICT"], refusal))
        self.api.execute.assert_not_called()
        self.batch.execute.assert_not_called()

    def test_reuse_invalid_arguments(self):
        path = str(ROOT / REQUEST)
        for tail in (["--request", path, *TOKEN], ["--request", path, *HASH],
                     ["--request", path, *HASH, *TOKEN, *TOKEN],
                     ["--request", path, *TOKEN, *HASH, "--publish"],
                     ["--request", path, *TOKEN, "--expected-sha256", "a" * 63],
                     ["--request", path, *HASH, "--request-id", "_wrong"],
                     *[["--request", name, *HASH, *TOKEN] for name in
                       (REQUEST, path + ":stream.json", str(ROOT / ".." / REQUEST), SOURCE, str(ROOT / SOURCE))]):
            with self.subTest(arguments=tail):
                code, reply = self.route("surface", "reuse", *tail)
                self.assertEqual(code, CODES["INVALID_REQUEST"])
                self.assertFalse(reply["ok"])
        self.reuse.execute.assert_not_called()
        self.api.execute.assert_not_called()

    def test_batch(self):
        # This explicitly mocks the Windows host, including its native request path.
        path = "C:/SurfaceWork/" + REQUEST
        start = ["--request", path, *HASH]
        request_id = "0-b_" + "a" * 60
        for action, argv, params in (
            ("batch-plan", start, dict(request=path, expected_sha256=SHA)),
            ("batch", start, dict(request=path, expected_sha256=SHA)),
            ("batch-status", [], {}),
            ("batch-recover", HASH, dict(expected_sha256=SHA)),
        ):
            with self.subTest(action=action):
                reply = envelope("surface." + action, job_id="unit", data={"accepted": False})
                self.batch.execute.reset_mock()
                self.batch.execute.return_value = reply
                self.assertEqual(self.route("--compact", "--jobs-dir", "job space", "--timeout", "345",
                                            "surface", action, "--request-id", request_id, *argv), (0, reply))
                self.batch.execute.assert_called_once_with(
                    action, dict(params, request_id=request_id), blender=str(DEFAULT_BLENDER.resolve()),
                    jobs_dir=str(Path("job space").resolve()), timeout=345)
        self.api.execute.assert_not_called()
        self.transfer.execute.assert_not_called()

    def test_batch_errors(self):
        for reason in ("INVALID_REQUEST", "NOT_FOUND", "CONFLICT", "WORKER_FAILED", "TIMEOUT",
                       "VALIDATION_FAILED", "IO_ERROR", "RESOURCE_LIMIT"):
            with self.subTest(reason=reason):
                reply = envelope("surface.batch-recover", error={"code": reason, "message": "拒绝"})
                self.batch.execute.return_value = reply
                self.assertEqual(self.route("surface", "batch-recover", *TOKEN, *HASH), (CODES[reason], reply))

    def test_portable(self):
        for action, params in (
            ("portable", dict(file=str(ROOT / SOURCE), object="提手", uv="FinishUV", route="native",
                              expected_sha256=SHA, trace_sha256=SHA, definition_sha256=SHA,
                              solo=str(ROOT / "solo.blend"), solo_sha256=SHA)),
            ("portable-check", dict(manifest=REBUILD[1], expected_sha256=SHA, source_sha256=SHA)),
        ):
            raw = json.dumps(params, ensure_ascii=False).encode("utf-8-sig")
            with self.subTest(action=action), patch("builtins.open", mock_open(read_data=raw)):
                reply = envelope("surface." + action, data={"independent_reopen": True})
                self.portable.execute.reset_mock()
                self.portable.execute.return_value = reply
                self.assertEqual(self.route("surface", action, "--params", REQUEST), (0, reply))
                self.portable.execute.assert_called_once_with(action, params, blender=str(DEFAULT_BLENDER.resolve()),
                                                              jobs_dir=str(DEFAULT_JOBS.resolve()), timeout=120)
        self.api.execute.assert_not_called()

    def test_portable_invalid_json(self):
        for raw in (b'{"k":1,"k":2}', b'{"k":NaN}', b'[]', b'{', b'\xff'):
            with self.subTest(raw=raw), patch("builtins.open", mock_open(read_data=raw)):
                code, reply = self.route("surface", "portable", "--params", REQUEST)
                self.assertEqual(code, CODES["INVALID_REQUEST"])
                self.assertEqual(reply["command"], "surface.portable")
                self.assertFalse(reply["ok"])
        self.portable.execute.assert_not_called()

    def test_new_action_errors(self):
        for api, action, argv, reason in (
            (self.transfer, "transfer-recover", [*TOKEN, *HASH], "CONFLICT"),
            (self.portable, "portable-check", ["--params", REQUEST], "VALIDATION_FAILED"),
        ):
            with self.subTest(action=action), patch("builtins.open", mock_open(read_data=b'{}')):
                reply = envelope("surface." + action, error={"code": reason, "message": "拒绝"})
                api.execute.return_value = reply
                self.assertEqual(self.route("surface", action, *argv), (CODES[reason], reply))

    def test_rejected_before_execution(self):
        for argv in (
            ["--async", "surface", "describe"], ["--timeout=0", "surface", "describe"],
            ["--jobs-dir", "primary", "surface", "--jobs-dir", "override", "describe"],
            ["surface", "plan", "--request", ""], ["surface", "lookup", "--request-id", " "],
            ["surface", "run", "--plan", REQUEST, *TOKEN],
            ["surface", "run", "--request", REQUEST, *HASH, *TOKEN],
            ["surface", "run", "--request", REQUEST, "--plan", REQUEST, *HASH, *TOKEN],
            ["surface", "run", "--request", REQUEST], ["surface", "lookup", *TOKEN, *TOKEN],
            ["surface", "inspect", SOURCE, *HASH, "--slot", "-1"],
            ["surface", "inspect", SOURCE, "--expected-sha256", SHA[:20]],
            ["surface", "recover", *TOKEN, *HASH, "--action", "commit"],
            ["surface", "observe"], ["--async", "surface", "observe", *TOKEN],
            ["surface", "observe", *TOKEN, *HASH],
            ["surface", "accept", *TOKEN, *HASH], ["surface", "plan", "--req", REQUEST],
            ["surface", "export", *EXPORT], ["surface", "rebuild", *REBUILD],
            ["surface", "export", *EXPORT, *HASH, "--core", "external.exe"],
            ["surface", "rebuild", *REBUILD, *HASH, "--core", "external.exe"],
            ["surface", "export", *EXPORT, *HASH, "--resolution", "2049"],
            ["surface", "export", *EXPORT, *HASH, "--resolution", "63"],
            ["surface", "export", *EXPORT, *HASH, "--resolution", "256", "--resolution", "512"],
            ["surface", "rebuild", *REBUILD, *HASH, "--resolution", "512"],
            ["surface", "rebuild", *REBUILD, "--expected-sha256", SHA.upper()],
            ["surface", "export", *EXPORT, "--expected-sha256", "null"],
            ["surface", "export", *EXPORT, *HASH, "--require-face"],
            ["--async", "surface", "rebuild", *REBUILD, *HASH],
            ["surface", "transfer", *TOKEN, "--request", str(ROOT / REQUEST)],
            ["surface", "transfer", *TOKEN, *HASH, "--request", REQUEST],
            ["surface", "transfer-status", *TOKEN, *HASH],
            ["surface", "transfer-status", "--request-id", "../bad"],
            ["surface", "transfer-recover", *TOKEN],
            ["surface", "transfer-recover", *TOKEN, "--expected-sha256", SHA.upper()],
            ["surface", "batch-plan", *TOKEN, "--request", str(ROOT / REQUEST)],
            ["surface", "batch-plan", *TOKEN, *HASH, "--request", REQUEST],
            ["surface", "batch-plan", *TOKEN, *HASH, "--request", str(ROOT / SOURCE)],
            ["surface", "batch", *TOKEN, *HASH],
            ["surface", "batch", *TOKEN, *HASH, "--request", str(ROOT / ".." / REQUEST)],
            ["surface", "batch", *TOKEN, *HASH, "--request", str(ROOT / REQUEST), "--accept"],
            ["surface", "batch-status", *TOKEN, *HASH],
            ["surface", "batch-status", *TOKEN, *TOKEN],
            ["surface", "batch-status", "--request-id", "_bad"],
            ["surface", "batch-status", "--request-id", "a" * 65],
            ["surface", "batch-status", "--request-id", "Bad"],
            ["surface", "batch-recover", *TOKEN],
            ["surface", "batch-recover", *TOKEN, "--expected-sha256", SHA.upper()],
            ["surface", "batch-recover", *TOKEN, *HASH, "--request", str(ROOT / REQUEST)],
            ["--async", "surface", "batch", *TOKEN, *HASH, "--request", str(ROOT / REQUEST)],
            ["surface", "portable", "--params", REQUEST, "--publish"],
            ["surface", "portable-check", "--params", REQUEST, "--params", REQUEST],
            ["--async", "surface", "transfer-status", *TOKEN],
        ):
            with self.subTest(argv=argv):
                code, reply = self.route(*argv)
                self.assertEqual(code, CODES["INVALID_REQUEST"])
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["error"]["code"], "INVALID_REQUEST")
        self.api.execute.assert_not_called()
        self.exchange.execute.assert_not_called()
        self.transfer.execute.assert_not_called()
        self.batch.execute.assert_not_called()
        self.portable.execute.assert_not_called()

    def test_failure_and_defaults(self):
        reply = envelope("surface.verify", job_id="unit", error={"code": "CONFLICT", "message": "状态冲突"})
        self.api.execute.return_value = reply
        self.assertEqual(self.route("surface", "verify", *TOKEN), (CODES["CONFLICT"], reply))
        self.api.execute.assert_called_once_with("verify", {"request_id": "case01"},
                                                blender=str(DEFAULT_BLENDER.resolve()),
                                                jobs_dir=str(DEFAULT_JOBS.resolve()), timeout=120)
        self.api.execute.side_effect = RuntimeError("test")
        code, result = self.route("surface", "describe")
        self.assertEqual(code, CODES["WORKER_FAILED"])
        self.assertFalse(result["ok"])

    def test_assembly_and_inspection_require_one_pinned_request(self):
        req = ["--request", REQUEST]
        for action in ("tile-bake", "tile-finish", "tile-direction", "tile-retrieve", "assembly-export", "assembly-receive", "inspection", "procedural", "revision-check", "recipe", "strokes"):
            for tail in (req, HASH, req + ["--expected-sha256", "broken"],
                         [*req, *req, *HASH], [*req, *HASH, *HASH], [*req, *HASH, *TOKEN]):
                with self.subTest(action=action, tail=tail):
                    code, result = self.route("surface", action, *tail)
                    self.assertEqual(code, CODES["INVALID_REQUEST"])
                    self.assertFalse(result["ok"])
        self.api.execute.assert_not_called()

    def test_catalog_help_does_not_execute(self):
        standalone = read_json(ROOT / "tools/blenderctl/registry.json")["standalone_products"]
        product, = [item for item in standalone if item["id"] == "surface"]
        rows = product["additional_actions"]
        self.assertEqual({r["action_id"] for r in rows}, {"surface." + action for action in
                          ("describe", "inspect", "plan", "run", "verify", "observe", "accept", "lookup", "recover",
                           "export", "rebuild", "transfer", "transfer-status", "transfer-recover",
                           "portable", "portable-check", "batch-plan", "batch", "batch-status", "batch-recover",
                           "reuse", "tile-bake", "tile-finish", "tile-direction", "tile-retrieve", "assembly-export", "assembly-receive", "inspection", "procedural", "revision-check", "recipe", "strokes")})
        self.assertEqual(len(rows), 32)
        for row in rows:
            with self.subTest(action=row["action_id"]):
                self.assertIn(row["status"], ("有对应待实跑", "已实跑"))
                if row["status"] == "已实跑":
                    self.assertTrue((ROOT / row["evidence_file"]).is_file())
                    self.assertNotEqual(row["evidence_file"], "tools/blenderctl/surface_cli.py")
                launcher.attach_launcher(row)
                route, = row["launchers"]
                self.assertTrue(route["file_present"])
                self.assertEqual(route["command_argv"][-2:], row["cli_command"].split())
                self.assertEqual(route["argv"], route["command_argv"] + ["--help"])
                with self.assertRaises(SystemExit) as exit_code:
                    self.route(*route["argv"][1:])
                self.assertEqual(exit_code.exception.code, 0)
        self.reuse.execute.assert_not_called()
        self.api.execute.assert_not_called()
        self.exchange.execute.assert_not_called()
        self.transfer.execute.assert_not_called()
        self.batch.execute.assert_not_called()
        self.portable.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
