"""Counterexamples for the exact native launcher orchestration (not GUI evidence)."""
from contextlib import ExitStack
import hashlib
from http.client import HTTPResponse
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import socketserver
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
# Also executed by the embedded interpreter with -I (isolated sys.path).
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "progression_launcher", ROOT / "packaging/windows/progression_launcher.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class LauncherTests(unittest.TestCase):
    def test_setup_revision_binds_exact_source_and_rejects_duplicate_entries(self):
        from tools.grand_prix.classroom_context import catalog_tag, require_setup_tag
        script = b"const revision = 1;\n"
        revision = hashlib.sha256(script).hexdigest()
        tag = f'<script src="setup.js?rev={revision}"></script>'
        profile = '<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>'
        page = "<head>" + profile + tag + "</head>"
        self.assertEqual(require_setup_tag(page, script), tag)
        self.assertEqual(require_setup_tag(page, script.replace(b"\n", b"\r\n")), tag)
        self.assertIn(f'src="setup.js?rev={revision}" data-classroom-session=', catalog_tag(page, [], script))
        for bad in (page.replace(tag, ""), page + tag,
                    page + '<script src="setup.js"></script>',
                    page + tag.replace(revision, "0" * 64),
                    page.replace(revision, "0" * 64),
                    page.replace(tag, tag.replace('></script>', ' data-classroom-session="stale"></script>'))):
            with self.subTest(page=bad), self.assertRaises(ValueError):
                require_setup_tag(bad, script)
        with self.assertRaises(ValueError):
            require_setup_tag(page, script + b";")
        with tempfile.TemporaryDirectory() as temp:
            # main() supplies an already resolved package root. Windows TEMP
            # may use a DOS short name that resolve() expands on child assets.
            root = Path(temp).resolve()
            window = root / launcher.PLUGIN
            window.mkdir(parents=True)
            profile_path = window.parent / "blockly/webeeblocks/grand_prix_progression.js"
            profile_path.parent.mkdir(parents=True)
            profile_path.write_text("", encoding="utf-8")
            (window / "setup.js").write_bytes(script)
            (window / launcher.HTML).write_text(page, encoding="utf-8")
            result = launcher.rewrite_html(root, None, "test", 12345, [])
            self.assertIn(f"setup.js?rev={revision}", result)
            self.assertIn('data-classroom-contexts="[]"', result)
            (window / "setup.js").write_bytes(script + b";")
            with self.assertRaises((ValueError, RuntimeError)):
                launcher.rewrite_html(root, None, "test", 12345, [])

    def test_selection_and_mismatch(self):
        indices = [launcher.selection(a, v) for a, count in enumerate(launcher.COUNTS, 1)
                   for v in range(1, count + 1)]
        self.assertEqual(indices, list(range(35)))
        for args in ((1, 2), (8, 13), (0, 1), (9, 1), (1, 1, 0), (1, 1, 61), (8, 1, 20, 0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                launcher.selection(*args)

    def test_diagnostics_do_not_invent_policy_or_progress(self):
        cases = (
            ("WARNING: grand_prix_route_flight: failed to start: executable", "not-observed", "failed-to-start"),
            ("WARNING: 'grand_prix_route_flight' controller crashed.", "not-observed", "crashed"),
            ("INFO: 'grand_prix_route_flight' controller exited successfully.", "engine-exited", "exited-successfully"),
            ("WARNING: 'grand_prix_route_flight' controller exited with status: 1.", "not-observed", "exited-with-status"),
            ("WARNING: grand_prix_route_flight controller directory has not been found", "not-observed", "lookup-failed"),
            ("WARNING: grand_prix_route_flight: Could not find the controller directory.", "not-observed", "lookup-failed"),
            ('WARNING: Crazyflie "Crazyflie WebeeBlocks": The controller directory has not been found, searched the following locations:', "not-observed", "not-observed"),
            ("WARNING: grand_prix_route_evaluator: failed to start: python", "not-observed", "not-observed"),
            ("", "observation-unavailable", "observation-unavailable"),
            ("WEBEEBLOCKS_RUNTIME_V2 READY", "permanent-process-observed", "permanent-process-observed"),
        )
        for native, observation, expected in cases:
            with self.subTest(native=native):
                self.assertEqual(launcher.classify(native, "grand_prix_route_flight", observation), expected)
        clock = launcher.StartupClock()
        self.assertEqual(clock.progress(False, "startup-observation"), "not-established")
        clock.update("GP_ROUTE_STARTUP_CLOCK_V1 sample=0 time_ms=0")
        self.assertEqual(clock.progress(True, "startup-observation"),
                         "baseline-observed-no-completed-progress-sample")
        self.assertEqual(clock.progress(False, "startup-observation"), "not-established")
        clock.update("GP_ROUTE_STARTUP_CLOCK_V1 sample=0 time_ms=0\nGP_ROUTE_STARTUP_CLOCK_V1 sample=1 time_ms=8")
        self.assertEqual(clock.progress(True, "startup-observation"), "native-clock-progress-observed")
        clock.update("GP_ROUTE_STARTUP_CLOCK_V1 sample=1 time_ms=16")
        self.assertEqual(clock.progress(True, "startup-observation"), "clock-observation-invalid")

    def test_start_failure_detail_is_bound_to_matching_controller(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = Mock(token="123456789abc", path=root)
            with patch.object(launcher, "local_base", return_value=root):
                journal = launcher.Journal(root, session, "a"*40, 24, 20)
            journal.stdout.write_text("unrelated line\n", encoding="utf-8")
            journal.stderr.write_text(
                "grand_prix_route_flight: failed to start: Access is denied\n"
                "grand_prix_route_evaluator: ordinary status\n"
                "other: failed to start: unrelated error\n", encoding="utf-8")
            census = {"flight": "not-observed", "evaluator": "permanent-process-observed"}
            with patch.object(launcher, "controller_census", return_value=census):
                journal.observe(Mock(), "startup-observation")
            sample = json.loads(journal.path.read_text(encoding="utf-8"))["samples"][0]
            self.assertEqual(sample["flight"], "failed-to-start")
            self.assertEqual(sample["evaluator"], "permanent-process-observed")
            self.assertEqual(sample["native_start_failure_details"], {"flight": "Access is denied"})
            self.assertFalse(sample["native_ready_observed"])
            self.assertEqual(sample["simulation_progress"], "not-established")
            self.assertEqual(launcher.start_failure_detail(
                "failed to start: grand_prix_route_flight " + "x"*600, "grand_prix_route_flight"),
                ("grand_prix_route_flight " + "x"*600)[:512])
            self.assertIsNone(launcher.start_failure_detail("unrelated failure", "grand_prix_route_flight"))
            self.assertEqual(launcher.classify("grand_prix_route_flight: failed to start:",
                                             "grand_prix_route_flight", "not-observed"), "failed-to-start")

            # Native Windows R2025a negative in run 49755448868, artifact
            # 16978233869: first warning is the attempted command, followed by
            # the controller-specific explanation. These strings are evidence,
            # not a determination of the true OS denial mechanism.
            native = (
                'WARNING: grand_prix_route_flight: failed to start: "C:\\User private path\\grand_prix_route_flight.exe" gp-progression-v1-a1-v1\n'
                'WARNING: grand_prix_route_flight: This is not a valid executable file.\n'
                'WARNING: grand_prix_route_flight: Maybe it has the wrong binary architecture: try to recompile this controller.\n'
                'WARNING: grand_prix_route_evaluator: failed to start: Other detail\n'
                'WARNING: grand_prix_route_evaluator: Unrelated explanation\n'
            )
            self.assertEqual(launcher.start_failure_detail(native, "grand_prix_route_flight"),
                             "This is not a valid executable file. | Maybe it has the wrong binary architecture: try to recompile this controller.")
            self.assertEqual(launcher.start_failure_detail(native, "grand_prix_route_evaluator"),
                             "Other detail | Unrelated explanation")
            journal.stderr.write_text(native, encoding="utf-8")
            with patch.object(launcher, "controller_census", return_value=census):
                journal.observe(Mock(), "startup-observation")
            sample = json.loads(journal.path.read_text(encoding="utf-8"))["samples"][-1]
            self.assertEqual(sample["native_start_failure_details"]["flight"],
                             launcher.start_failure_detail(native, "grand_prix_route_flight"))
            self.assertNotIn("User private path", sample["native_start_failure_details"]["flight"])
            self.assertEqual(len(launcher.start_failure_detail(
                'WARNING: grand_prix_route_flight: failed to start: "C:\\flight.exe"\n'
                'WARNING: grand_prix_route_flight: ' + 'x'*600, "grand_prix_route_flight")), 512)

    def test_census_checks_actual_path_and_parent(self):
        process = Mock(pid=20)
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = [(21, 20, "webots-bin.exe"), (22, 21, "grand_prix_route_flight.exe"),
                    (23, 21, "webeeblocks-gp-python.exe"), (24, 99, "grand_prix_route_flight.exe")]
            with patch.object(launcher, "process_snapshot", return_value=rows), \
                    patch.object(launcher, "executable_path", side_effect=lambda pid:
                                 str(root / launcher.CONTROLLERS["flight"][1]) if pid == 22 else str(root / "foreign.exe")):
                self.assertEqual(launcher.controller_census(root, process),
                                 {"flight": "permanent-process-observed", "evaluator": "unexpected-executable-path"})
            with patch.object(launcher, "process_snapshot", return_value=rows[:1]):
                self.assertEqual(launcher.controller_census(root, process),
                                 {"flight": "not-observed", "evaluator": "not-observed"})

    def test_browser_selection_and_managed_policy_delegation(self):
        with tempfile.TemporaryDirectory(prefix="WBB browser fixture ") as temp:
            local = Path(temp)
            chrome = local / "Google/Chrome/Application/chrome.exe"
            firefox = local / "Mozilla Firefox/firefox.exe"
            for exe in (chrome, firefox):
                exe.parent.mkdir(parents=True)
                exe.touch()
            profile = local / "WebeeBlocks/Chrome-R2025a"
            with patch.dict(os.environ, {"ProgramFiles": "", "ProgramFiles(x86)": ""}), \
                    patch.object(launcher, "local_base", return_value=local), \
                    patch.object(launcher, "registry_values", return_value=[(1, 1)]):
                normal_args = [str(chrome), "--no-first-run", "--no-default-browser-check", "--new-window"]
                # Even a network path or Chrome policy variable belongs to Chrome.
                # No local profile creation or write-probe in the managed branch.
                for mandated in (str(profile), str(local / "foreign"),
                                 r"U:\System\Chrome", r"\\server\profiles",
                                 "${user_name}", ""):
                    with self.subTest(mandated=mandated), \
                            patch.object(launcher, "registry_value", return_value=(True, mandated)), \
                            patch.object(launcher, "private_dir") as private, \
                            patch.object(launcher.tempfile, "NamedTemporaryFile") as probe:
                        self.assertEqual(launcher.browser_arguments("Chrome"), normal_args)
                        self.assertEqual(launcher.browser_arguments("Firefox"), [str(firefox), "-new-window"])
                        private.assert_not_called()
                        probe.assert_not_called()
                self.assertFalse(profile.exists())
                # A policy in a later registry location must also be delegated.
                with patch.object(launcher, "registry_value", side_effect=[(False, None), (True, r"U:\System\Chrome")]):
                    self.assertEqual(launcher.browser_arguments("Chrome"), normal_args)
                self.assertFalse(profile.exists())
                with patch.object(launcher, "registry_value", return_value=(False, None)):
                    args = launcher.browser_arguments("Chrome")
                    self.assertEqual(args, [str(chrome), "--user-data-dir=" + str(profile), *normal_args[1:]])
                    self.assertEqual(launcher.browser_arguments("Firefox"), [str(firefox), "-new-window"])
                    self.assertEqual(list(profile.iterdir()), [])

    def test_http_scope_and_abort_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            css = root / "plugins/robot_windows/blockly_v2/main.css"
            css.parent.mkdir(parents=True)
            css.write_bytes(b"test bytes")
            (root / "SOURCE_SHA").write_bytes(b"outside serving scope")
            with launcher.asset_server(root) as port:
                url = f"http://127.0.0.1:{port}/"
                with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
                    client.sendall(b"GET /incomplete")
                with launcher.OPENER.open(url + "plugins/robot_windows/blockly_v2/main.css", timeout=5) as reply:
                    self.assertEqual(reply.read(), b"test bytes")
                    self.assertEqual(reply.headers["Connection"], "close")
                for target in ("SOURCE_SHA", "plugins/robot_windows/%2e%2e/%2e%2e/SOURCE_SHA"):
                    with self.assertRaises(HTTPError) as error:
                        launcher.OPENER.open(url + target, timeout=5)
                    self.assertEqual(error.exception.code, 404)

    def test_http_accept_burst(self):
        # Real sockets, deterministic scheduling pause: the complete asset
        # burst must fit before the server starts to accept connections.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            css = root / "plugins/robot_windows/blockly_v2/main.css"
            css.parent.mkdir(parents=True)
            css.write_bytes(b"test bytes")
            release = threading.Event()
            serve = socketserver.BaseServer.serve_forever

            def delayed_accept(server, *args, **kwargs):
                release.wait()
                serve(server, *args, **kwargs)

            with patch.object(socketserver.BaseServer, "serve_forever", delayed_accept):
                with launcher.asset_server(root) as port, ExitStack() as clients:
                    pending = []
                    try:
                        for _ in range(32):
                            client = clients.enter_context(socket.create_connection(
                                ("127.0.0.1", port), timeout=2))
                            client.sendall(b"GET /plugins/robot_windows/blockly_v2/main.css?rev=burst HTTP/1.1\r\n"
                                           b"Host: localhost\r\nConnection: close\r\n\r\n")
                            pending.append(client)
                    finally:
                        release.set()
                    for client in pending:
                        client.settimeout(5)
                        with HTTPResponse(client) as reply:
                            reply.begin()
                            self.assertEqual(reply.status, 200)
                            self.assertEqual(reply.read(), b"test bytes")
                            self.assertEqual(reply.headers["Connection"], "close")

    def test_package_integrity_refuses_extra_or_changed_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = "a" * 40
            (root / "SOURCE_SHA").write_text(source, encoding="utf-8")
            (root / "COURSES.json").write_text(json.dumps(dict(profile="progression-grand-prix-a1-a8-v1",
                variant_counts=list(launcher.COUNTS), course_ids=list(map(str, range(35))),
                physics_step_ms=8, fps_default=20, free_flight_id="gp-free-flight-v1")), encoding="utf-8")
            (root / "COMPOSITION.json").write_text(json.dumps(dict(source_sha=source, webots="R2025a",
                delivery="progression-a1-a8", scene_policy="classroom-static-v1")), encoding="utf-8")
            manifest = "".join(f"{launcher.sha256(p)}  {p.name}\n" for p in sorted(root.iterdir()))
            (root / "MANIFEST.sha256").write_text(manifest, encoding="utf-8")
            self.assertEqual(launcher.verify_package(root)[0], source)
            (root / "extra").touch()
            with self.assertRaises(ValueError):
                launcher.verify_package(root)
            (root / "extra").unlink()
            (root / "SOURCE_SHA").write_text("b" * 40, encoding="utf-8")
            with self.assertRaises(ValueError):
                launcher.verify_package(root)

    def test_explicit_preflight_adds_only_verified_package_to_isolated_path(self):
        fake_os = Mock(wraps=os)
        fake_os.name = "nt"
        course_manifest = {"course_ids": [str(i) for i in range(35)]}
        package = str(Path(launcher.__file__).resolve().parent)
        isolated = [entry for entry in launcher.sys.path if entry != package]
        def verify(root):
            self.assertEqual(str(root), package)
            self.assertEqual(launcher.sys.path, isolated)
            return "a"*40, course_manifest
        def preflight(root, activity, index, fps, course_id):
            self.assertEqual(launcher.sys.path, [package, *isolated])
            self.assertEqual((str(root), activity, index, fps, course_id),
                             (package, 1, 0, 20, "0"))
        with (patch.object(launcher, "os", fake_os),
              patch.object(launcher, "verify_package", side_effect=verify) as verify_mock,
              patch.object(launcher, "assert_controller_resolution"),
              patch.object(launcher, "find_webots", return_value="webots"),
              patch.object(launcher, "preflight", side_effect=preflight) as check,
              patch.object(launcher.sys, "path", list(isolated)),
              patch("builtins.input", side_effect=AssertionError("unexpected terminal prompt"))):
            self.assertEqual(launcher.main(["--activity", "1", "--variant", "1", "--validate-only"]), 0)
            verify_mock.assert_called_once()
            check.assert_called_once()
        with (patch.object(launcher, "os", fake_os),
              patch.object(launcher, "verify_package", side_effect=ValueError("invalid package")),
              patch.object(launcher.sys, "path", list(isolated))):
            with self.assertRaisesRegex(ValueError, "invalid package"):
                launcher.main(["--activity", "1", "--variant", "1", "--validate-only"])
            self.assertEqual(launcher.sys.path, isolated)

    def test_default_entry_does_not_prompt_or_select_a_course(self):
        fake_os = Mock(wraps=os)
        fake_os.name = "nt"
        course_manifest = {"course_ids": [str(i) for i in range(35)]}
        with (patch.object(launcher, "os", fake_os),
              patch.object(launcher, "verify_package", return_value=("a"*40, course_manifest)),
              patch.object(launcher, "assert_controller_resolution"),
              patch.object(launcher, "find_webots", return_value="webots"),
              patch.object(launcher, "browser_arguments", return_value=["chrome"]) as browser,
              patch.object(launcher, "launch") as launch,
              patch.object(launcher.sys, "path", list(launcher.sys.path)),
              patch("builtins.input", side_effect=AssertionError("pupil terminal prompt"))):
            self.assertEqual(launcher.main([]), 0)
            browser.assert_called_once_with("Chrome")
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1:],
                             ("a"*40, None, None, 20, None, "webots", ["chrome"], course_manifest))

    def test_integrated_session_stages_free_flight_and_all_windows_contexts(self):
        from tools.grand_prix.classroom_context import FREE_INDEX, world_name
        from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
        from tools.grand_prix.package_windows_route import windows_free_flight_world
        from tools.grand_prix.launch_progression_linux import selected_course, render_route
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "protos").mkdir()
            worlds = [(selected_course(a, v), a, v) for a, count in enumerate(launcher.COUNTS, 1)
                      for v in range(1, count+1)]
            ids = [course.identifier for course, _, _ in worlds] + [FREE_FLIGHT_IDENTIFIER]
            perspective = "Webots Project File version R2025a\nrobotWindow: Crazyflie WebeeBlocks\n"
            def canonical(_, index, identifier):
                self.assertEqual(identifier, ids[index])
                # Windows canonical package localizes the render FPS anchor.
                scene = windows_free_flight_world(20) if index == FREE_INDEX else render_route(worlds[index][0]).replace("basicTimeStep 8 randomSeed 1 ",
                                                             "basicTimeStep 8 randomSeed 1 FPS 20 ")
                self.assertEqual(scene.count(launcher.ANCHOR), 1)
                return "unused", scene, perspective
            with (patch.object(launcher, "session_base", return_value=root),
                  patch.object(launcher, "canonical_world", side_effect=canonical),
                  patch.object(launcher, "rewrite_html", return_value="<html></html>") as rewrite):
                session = launcher.Session(root, None, None, 20, None, 12345, {"course_ids": ids[:-1], "free_flight_id": FREE_FLIGHT_IDENTIFIER})
                try:
                    self.assertEqual(session.world.name, world_name(FREE_INDEX))
                    offered = rewrite.call_args.args[4]
                    self.assertEqual([x["course"] for x in offered], ids)
                    self.assertEqual([x["index"] for x in offered], list(range(36)))
                    self.assertEqual(len(list(session.world.parent.glob("*.wbt"))), 36)
                    self.assertNotIn("robotWindow:", session.world.with_name("."+session.world.stem+".wbproj").read_text())
                    for i in range(36):
                        item = session.world.parent / world_name(i)
                        self.assertEqual(item.read_text(), canonical(root, i, ids[i])[1])
                finally:
                    session.close()

    def test_native_launch_uses_exact_world_env_and_browser_handoff(self):
        # Like the former stub handoff, this is orchestration evidence only.
        # Neither the real native flight oracle nor the browser is simulated as PASS.
        with tempfile.TemporaryDirectory(prefix="WBB native handoff ") as temp:
            root = Path(temp)
            webots = root / "Webots/msys64/mingw64/bin/webots.exe"
            session = Mock()
            session.path = root
            session.world = root / "selected.wbt"
            process = Mock(pid=1, returncode=0)
            process.poll.return_value = 0
            journal = Mock()
            journal.stdout = root / "out"
            journal.stderr = root / "err"
            with patch.object(launcher, "assert_no_webots"), \
                    patch.object(launcher, "asset_server", new_callable=unittest.mock.MagicMock) as server, \
                    patch.object(launcher, "Session", return_value=session) as session_type, \
                    patch.object(launcher, "Journal", return_value=journal), \
                    patch.object(launcher, "webots_port", return_value=12345), \
                    patch.object(launcher, "wait_robot_window", return_value="http://127.0.0.1:12345/test"), \
                    patch.object(launcher.subprocess, "Popen", side_effect=[process, Mock()]) as popen:
                server.return_value.__enter__.return_value = 12346
                for activity, index, browser in ((1, 0, "Chrome"), (8, 34, "Firefox")):
                    process.stdout = io.BufferedReader(io.BytesIO(b"native stdout\n"))
                    process.stderr = io.BufferedReader(io.BytesIO(b"native stderr\n"))
                    popen.reset_mock(side_effect=True)
                    popen.side_effect = [process, Mock()]
                    launcher.launch(root, "a"*40, activity, index, 20, "course", webots, [browser])
                    session_type.assert_called_with(root, activity, index, 20, "course", 12346)
                    engine, browser_call = popen.call_args_list
                    self.assertEqual(engine.args[0], [str(webots), "--port=12345", "--mode=realtime",
                                     "--stdout", "--stderr", str(session.world)])
                    self.assertEqual(engine.kwargs["cwd"], root)
                    self.assertEqual(engine.kwargs["stdout"], launcher.subprocess.PIPE)
                    self.assertEqual(engine.kwargs["stderr"], launcher.subprocess.PIPE)
                    self.assertEqual(journal.stdout.read_bytes(), b"native stdout\n")
                    self.assertEqual(journal.stderr.read_bytes(), b"native stderr\n")
                    self.assertEqual(engine.kwargs["env"]["WEBOTS_EXTRA_PROJECT_PATH"], str(root))
                    self.assertEqual(engine.kwargs["env"]["WEBEEBLOCKS_GP_PYTHON_DIR"], str(root / "runtime/python"))
                    self.assertEqual(browser_call.args[0], [browser, "http://127.0.0.1:12345/test"])
                    self.assertEqual(browser_call.kwargs["executable"], browser)
                    self.assertIsNotNone(journal.browser_process)
                    session.close.assert_called()


if __name__ == "__main__":
    unittest.main()
