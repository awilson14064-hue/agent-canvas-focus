"""No live Popen, display, shell or control socket is used by these tests."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, call, patch

if os.name == "nt":
    views = None
elif __package__:
    from . import kitty_views as views
else:
    import kitty_views as views


RECT = (32, 48, 900, 720)


@unittest.skipIf(os.name == "nt", "Kitty and X11 host")
class KittyViewTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(views.sys,"platform","linux"))
        for name in ("_children", "WindowManager"):
            mock = patch.object(views, name, {} if name == "_children" else Mock())
            mock.start()
            self.addCleanup(mock.stop)
        launcher = patch.object(views.subprocess, "Popen")
        self.popen = launcher.start()
        self.addCleanup(launcher.stop)
        self.proc = self.popen.return_value
        self.proc.pid = 701
        self.proc.poll.return_value = None
        self.wm = views.WindowManager.return_value
        self.wm.find_by_pid.return_value = 123
        self.wm._property.return_value = [701]
        self.window = self.wm._window.return_value
        self.window.get_wm_class.return_value = ("AgentCanvasViews", "AgentCanvasViews")
        self.windows = views.OwnedWindows()

    def test_exact_native_argv_with_only_mode_and_geometry(self):
        runtime = Path(__file__).resolve().parents[2] / "runtime/bin/python"
        for mode in ("main", "activity", "progress"):
            with patch.dict(os.environ, {"DISPLAY": ":15", "PREEXISTING": "inherited"}):
                proc = views.open_view(mode, RECT, env={"ONLY_IN_ENV": "sensitive-value"})
                self.assertNotIn("ONLY_IN_ENV", os.environ)
            self.assertIs(proc, self.proc)
            (argv,) = self.popen.call_args.args
            kwargs = self.popen.call_args.kwargs
            self.assertEqual(argv[0], str(views.KITTY))
            self.assertEqual(
                argv[-5:],
                [
                    str(runtime) if runtime.is_file() else "/usr/bin/python3",
                    "-B",
                    str(Path(__file__).resolve().with_name("native.py")),
                    "--pane",
                    mode,
                ],
            )
            for flag in ("--name", "--class"):
                self.assertEqual(argv[argv.index(flag) + 1], "AgentCanvasViews")
            for value in (
                "--position=32x48",
                "initial_window_width=900",
                "initial_window_height=720",
                "linux_display_server=x11",
                "resize_in_steps=no",
                "allow_remote_control=no",
            ):
                self.assertIn(value, argv)
            self.assertNotIn("sensitive-value", " ".join(argv))
            self.assertNotIn("--listen-on", argv)
            self.assertFalse(kwargs.get("shell"))
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(kwargs["env"]["PREEXISTING"], "inherited")
            self.assertEqual(kwargs["env"]["ONLY_IN_ENV"], "sensitive-value")
            self.assertTrue(kwargs["start_new_session"])
        views.WindowManager.assert_not_called()

    def test_host_environment_for_kitty_and_bundled_python_for_panes(self):
        wrapper = "/bundle with spaces/runtime/bin/python"
        saved = {
            "PATH": "/bundle/bin",
            "PYTHONHOME": "/bundle/python",
            "AGENT_CANVAS_SAVED_PATH": "1/bin:/usr/bin",
            "AGENT_CANVAS_SAVED_PYTHONHOME": "0",
        }
        with patch.dict(os.environ, saved), patch.object(views, "python_command", return_value=wrapper):
            views.open_view("activity", RECT, env={"CANVAS_VIEW_SOCKET": "/private/events.sock"})
            self.assertEqual(os.environ["PYTHONHOME"], "/bundle/python")
        (argv,) = self.popen.call_args.args
        self.assertEqual(argv[-5], wrapper)
        env = self.popen.call_args.kwargs["env"]
        self.assertEqual(env["PATH"], "/bin:/usr/bin")
        self.assertEqual(env["CANVAS_VIEW_SOCKET"], "/private/events.sock")
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("AGENT_CANVAS_SAVED_PATH", env)

    def test_modes_and_rectangles_are_checked_before_launch(self):
        for mode in ("demo", "main --help", "--pane", [], None):
            with self.assertRaises(ValueError):
                views.open_view(mode)
        for rect in (
            (1, 2, 3),
            (1, 2, 0, 12),
            (1, 2, 3, 4.0),
            (True, 2, 3, 4),
            (-40000, 0, 50, 50),
        ):
            with self.assertRaises(ValueError):
                views.open_view("main", rect)
        self.popen.assert_not_called()

    def shell_fixture(self):
        folder = tempfile.TemporaryDirectory(prefix="runtime with spaces ")
        self.addCleanup(folder.cleanup)
        directory = Path(folder.name)
        return dict(
            listen_path=directory / "control.sock",
            image_path=directory / "first.png",
            bindings={},
            program=["/bin/bash", "--rcfile", str(directory / "rc file"), "-i"],
        )

    def test_director_is_independent_with_private_socket_and_normal_shortcuts(self):
        options = self.shell_fixture()
        target = str(options["listen_path"].parent / "Director's Controls.py")
        command = ["/usr/bin/python3", "-B", target, "open views", "a; b"]
        options["bindings"] = {"ctrl+shift+g": command}
        with patch.dict(os.environ, {"KITTY_LISTEN_ON": "unix:do-not-inherit"}):
            result = views.open_shell(**options, rect=RECT, env={"DIRECTOR": "private-value"})
        (argv,) = self.popen.call_args.args
        kwargs = self.popen.call_args.kwargs
        self.assertIs(result, self.proc)
        self.assertEqual(argv[argv.index("--title") + 1], "Agent Canvas · Director")
        self.assertEqual(argv[argv.index("--listen-on") + 1], "unix:" + str(options["listen_path"]))
        self.assertEqual(argv[-4:], options["program"])
        self.assertFalse(kwargs.get("shell"))
        self.assertEqual(kwargs["env"]["DIRECTOR"], "private-value")
        self.assertNotIn("KITTY_LISTEN_ON", kwargs["env"])
        self.assertNotIn("private-value", " ".join(argv))
        for setting in (
            "window_padding_width=20",
            "allow_remote_control=socket-only",
            "background_image=" + str(options["image_path"]),
            "background_image_layout=cscaled",
            "background_tint=0.05",
            "confirm_os_window_close=-1",
            "linux_display_server=x11",
        ):
            self.assertIn(setting, argv)
        self.assertNotIn("clear_all_shortcuts=yes", argv)
        self.assertNotIn("allow_remote_control=yes", argv)
        (binding,) = [arg for arg in argv if arg.startswith("map=")]
        self.assertEqual(
            shlex.split(binding), ["map=ctrl+shift+g", "launch", "--type=background", *command]
        )
        self.assertTrue(self.windows.place(result, RECT))

    def test_metal_uses_existing_solid_terminal_background(self):
        options = self.shell_fixture()
        folder = options["listen_path"].parent
        (folder / "auth.py").write_text("# fixture only")
        options["image_path"] = None
        with patch.object(views.sys, "platform", "darwin"):
            views.open_shell(**options)
            views.open_view("main", RECT, layer=folder, solid=True)
        for invocation in self.popen.call_args_list:
            argv = invocation.args[0]
            self.assertIn("background=#030811", argv)
            self.assertFalse(any(a.startswith("background_image=") for a in argv))
            self.assertIn("allow_remote_control=password", argv)

    def test_director_policy_with_spaces_replaces_socket_only(self):
        options = self.shell_fixture()
        auth = options["listen_path"].with_name("auth.py")
        auth.write_text("# fixture only")
        views.open_shell(**options)
        (argv,) = self.popen.call_args.args
        self.assertIn("allow_remote_control=password", argv)
        self.assertNotIn("allow_remote_control=socket-only", argv)
        (policy,) = [arg for arg in argv if arg.startswith("remote_control_password=")]
        self.assertEqual(shlex.split(policy.split("=", 1)[1]), ["", str(auth)])

    def test_reject_existing_socket_nonprivate_runtime_and_policy_link(self):
        options = self.shell_fixture()
        directory = options["listen_path"].parent
        directory.chmod(0o755)
        with self.assertRaises(ValueError):
            views.open_shell(**options)
        directory.chmod(0o700)
        options["listen_path"].touch()
        with self.assertRaises(ValueError):
            views.open_shell(**options)
        self.assertTrue(options["listen_path"].exists())
        options["listen_path"] = directory / "second.sock"
        (directory / "auth.py").symlink_to("absent.py")
        with self.assertRaises(ValueError):
            views.open_shell(**options)
        self.popen.assert_not_called()

    def test_reject_unsafe_binding_and_program_without_launch(self):
        options = self.shell_fixture()
        for bindings in (
            {"ctrl+g launch": ["echo"]},
            {"ctrl+g": "echo hi"},
            {"ctrl+g": ["echo", "new\nline"]},
            {"ctrl+g": ["--option"]},
        ):
            with self.assertRaises(ValueError):
                views.open_shell(**dict(options, bindings=bindings))
        for program in ([], "bash -i", ["--config", "other.conf"]):
            with self.assertRaises(ValueError):
                views.open_shell(**dict(options, program=program))
        self.popen.assert_not_called()

    def test_shutdown_preserves_director_and_detach_prevents_future_control(self):
        side = Mock(pid=702)
        side.poll.return_value = None
        self.popen.side_effect = [self.proc, side]
        shell = views.open_shell(**self.shell_fixture())
        views.open_view("activity")
        self.windows.shutdown()
        side.terminate.assert_called_once_with()
        self.assertTrue(self.windows.detach(shell))
        self.assertFalse(self.windows.place(shell, RECT))
        self.assertFalse(self.windows.close(shell))
        self.windows.shutdown()
        shell.terminate.assert_not_called()
        shell.kill.assert_not_called()
        shell.wait.assert_not_called()

    def test_default_geometry_and_negative_monitor_origin(self):
        views.open_view("main")
        self.assertFalse(any(arg.startswith("--position") for arg in self.popen.call_args.args[0]))
        views.open_view("progress", (-2000, 24, 640, 480))
        self.assertIn("--position=-2000x24", self.popen.call_args.args[0])

    def test_icon_refresh_checks_ownership_and_runs_only_once(self):
        with patch.object(views.time, "monotonic", return_value=10) as clock:
            proc = views.open_view("main")
            self.assertTrue(self.windows.place(proc, RECT))
            self.wm.active_window.return_value = None
            self.windows.sync_stack({"main": proc})
            self.assertEqual(self.window.change_property.call_count, 1)
            clock.return_value = 12
            self.windows.sync_stack({"main": proc})
            self.windows.sync_stack({"main": proc})
            self.assertEqual(self.window.change_property.call_count, 2)
            views._registered(proc).icon_due = 11
            self.wm._property.return_value = [702]
            self.windows.sync_stack({"main": proc})
            self.assertEqual(self.window.change_property.call_count, 2)

    def test_verify_immediately_and_on_repeated_resizes(self):
        proc = views.open_view("progress", env={"DISPLAY": ":42"})
        self.assertTrue(self.windows.place(proc, RECT))
        views.WindowManager.assert_called_once_with(":42")
        self.wm.move.assert_called_once_with(123, RECT)
        resized = (8, 10, 720, 800)
        self.assertTrue(self.windows.place(proc, resized))
        self.wm.move.assert_called_with(123, resized)
        self.wm.rectangle.return_value = resized
        self.assertTrue(self.windows.place(proc, resized))
        self.assertEqual(self.wm.move.call_count, 2)
        self.window.change_property.assert_called_once()
        icon = self.window.change_property.call_args.args[3]
        self.assertEqual(icon[:2], [128, 128])
        self.assertEqual(len(icon), 2 + 128 * 128)
        self.assertEqual(self.wm.find_by_pid.call_count, 1)
        self.assertEqual(self.window.get_wm_class.call_count, 3)
        self.assertEqual(self.wm._property.call_count, 3)
        self.wm.focus.assert_not_called()
        self.windows.shutdown()
        self.wm.close.assert_called_once_with()

    def test_changed_pid_or_class_never_redirects_resize(self):
        proc = views.open_view("main")
        self.assertTrue(self.windows.place(proc, RECT))
        self.wm.move.reset_mock()
        self.wm._property.return_value = [999]
        self.assertFalse(self.windows.place(proc, RECT))
        self.wm._property.return_value = [proc.pid]
        self.window.get_wm_class.return_value = ("kitty", "AgentCanvas")
        self.assertFalse(self.windows.place(proc, RECT))
        self.wm.move.assert_not_called()
        self.assertEqual(self.wm.find_by_pid.call_count, 1)

    def stack_fixture(self):
        self.ids = {123: 701, 124: 702, 125: 703}
        self.panes = {}
        self.desktops = dict.fromkeys(self.ids, 2)
        self.hidden = set()
        self.iconic = set()
        for xid, pid in self.ids.items():
            pane = Mock(pid=pid, id=xid)
            pane.get_wm_class.return_value = (views.WM_CLASS, views.WM_CLASS)
            pane.get_attributes.return_value.map_state = views.X.IsViewable
            self.panes[xid] = pane

        def prop(window, name):
            if name == "_NET_WM_PID":
                return [window.pid]
            if name == "WM_STATE":
                return [
                    views.Xutil.IconicState
                    if window.id in self.iconic
                    else views.Xutil.NormalState,
                    0,
                ]
            if name == "_NET_WM_STATE":
                return [17] if window.id in self.hidden else []
            raise AssertionError(name)

        self.wm._atom.return_value = 17
        self.wm._window.side_effect = self.panes.__getitem__
        self.wm._property.side_effect = prop
        self.wm.desktop.side_effect = self.desktops.__getitem__
        self.wm.current_desktop.return_value = 2
        self.wm.active_window.return_value = 124

    def test_activation_raises_siblings_and_then_clicked_window_without_changing_focus(self):
        self.stack_fixture()
        active = views.sync_group(self.wm, self.ids, None)
        self.assertEqual(active, 124)
        self.assertEqual(
            self.wm._send.call_args_list,
            [
                call(self.panes[xid], "_NET_RESTACK_WINDOW", [2, sibling, mode, 0, 0])
                for xid, sibling, mode in [
                    (123, 124, views.X.Below),
                    (123, 0, views.X.Above),
                    (125, 124, views.X.Below),
                    (125, 0, views.X.Above),
                    (124, 0, views.X.Above),
                ]
            ],
        )
        self.wm.display.flush.assert_called_once_with()
        self.wm.focus.assert_not_called()
        self.wm.move_to_desktop.assert_not_called()
        self.wm.move.assert_not_called()
        self.wm.set_above.assert_not_called()

    def test_covered_siblings_clear_the_obstruction_with_any_pane_active(self):
        self.stack_fixture()
        for clicked in self.ids:
            stack = [x for x in self.ids if x != clicked] + [999, clicked]

            def restack(window, message, args):
                self.assertEqual(message, "_NET_RESTACK_WINDOW")
                _, sibling, detail, *_ = args
                if sibling == 0 and detail == views.X.Above:
                    stack.remove(window.id)
                    stack.append(window.id)
                elif detail == views.X.Below and stack.index(window.id) > stack.index(sibling):
                    stack.remove(window.id)
                    stack.insert(stack.index(sibling), window.id)

            self.wm._send.side_effect = restack
            self.wm.active_window.return_value = clicked
            views.sync_group(self.wm, self.ids, None)
            self.assertEqual(stack[0], 999)
            self.assertEqual(stack[-1], clicked)

    def test_external_return_restores_only_verified_iconic_panes_and_finishes_on_target(self):
        self.stack_fixture()
        self.hidden.update((123, 125))
        self.iconic.update(self.hidden)
        views.sync_group(self.wm, self.ids, None)
        calls = self.wm._send.call_args_list
        self.assertEqual(
            [c.args[0].id for c in calls if c.args[1] == "_NET_ACTIVE_WINDOW"], [123, 125, 124]
        )
        self.assertEqual(calls[-1].args[0].id, 124)
        self.wm._send.reset_mock()
        views.sync_group(self.wm, self.ids, 123)
        self.assertFalse(
            any(c.args[1] == "_NET_ACTIVE_WINDOW" for c in self.wm._send.call_args_list)
        )

    def test_unchanged_or_unrelated_focus_reads_only_active_property(self):
        self.stack_fixture()
        previous = 124
        for xid in (124, 124, 888, None, 999):
            self.wm.active_window.return_value = xid
            previous = views.sync_group(self.wm, self.ids, previous)
            self.assertEqual(previous, 124 if xid == 124 else None)
        self.assertEqual(self.wm.method_calls, [call.active_window()] * 5)
        # Clicking the same member after leaving the workspace raises it again.
        self.wm.active_window.return_value = 124
        self.assertEqual(views.sync_group(self.wm, tuple(self.ids), previous), 124)
        self.assertEqual(self.wm._send.call_count, 5)

    def test_skip_unconfirmed_hidden_unmapped_foreign_and_reassigned_windows(self):
        self.stack_fixture()
        self.desktops[125] = 3
        self.hidden.add(123)
        views.sync_group(self.wm, self.ids, None)
        self.wm._send.assert_not_called()
        self.hidden.clear()
        self.desktops[125] = 0xFFFFFFFF
        self.panes[123].get_attributes.return_value.map_state = views.X.IsUnmapped
        views.sync_group(self.wm, self.ids, None)
        self.assertEqual(
            self.wm._send.call_args_list,
            [
                call(self.panes[125], "_NET_RESTACK_WINDOW", [2, 124, views.X.Below, 0, 0]),
                call(self.panes[125], "_NET_RESTACK_WINDOW", [2, 0, views.X.Above, 0, 0]),
                call(self.panes[124], "_NET_RESTACK_WINDOW", [2, 0, views.X.Above, 0, 0]),
            ],
        )
        self.wm._send.reset_mock()
        self.panes[123].get_attributes.return_value.map_state = views.X.IsViewable
        self.panes[123].pid = 900
        self.panes[125].get_wm_class.return_value = ("kitty", "kitty")
        views.sync_group(self.wm, self.ids, None)
        self.wm._send.assert_not_called()
        self.panes[123].pid = 701
        self.panes[124].pid = 901
        self.assertIsNone(views.sync_group(self.wm, self.ids, None))
        self.wm._send.assert_not_called()

    def test_abandon_restack_on_focus_or_desktop_change_and_closed_display(self):
        self.stack_fixture()
        self.wm.active_window.side_effect = [124, 777]
        self.assertIsNone(views.sync_group(self.wm, self.ids, None))
        self.wm.active_window.side_effect = None
        self.wm.current_desktop.side_effect = [2, 3]
        self.assertIsNone(views.sync_group(self.wm, self.ids, None))
        self.wm.active_window.side_effect = OSError()
        self.assertIsNone(views.sync_group(self.wm, self.ids, None))
        self.wm._send.assert_not_called()

    def test_sync_stack_only_accepts_live_placed_children_of_this_controller(self):
        self.stack_fixture()
        self.wm.find_by_pid.side_effect = [123, 124, 125]
        self.popen.side_effect = [Mock(pid=pid) for pid in self.ids.values()]
        processes = {}
        for name in ("main", "activity", "progress"):
            proc = views.open_view(name)
            proc.poll.return_value = None
            self.assertTrue(self.windows.place(proc, RECT))
            processes[name] = proc
        self.windows.sync_stack(processes)
        self.windows.sync_stack(processes)
        self.assertEqual(self.wm._send.call_count, 5)
        self.wm._send.reset_mock()
        self.wm.active_window.return_value = 123
        self.assertTrue(self.windows.detach(processes["progress"]))
        self.windows.sync_stack(processes)
        self.assertEqual(
            self.wm._send.call_args_list,
            [
                call(self.panes[124], "_NET_RESTACK_WINDOW", [2, 123, views.X.Below, 0, 0]),
                call(self.panes[124], "_NET_RESTACK_WINDOW", [2, 0, views.X.Above, 0, 0]),
                call(self.panes[123], "_NET_RESTACK_WINDOW", [2, 0, views.X.Above, 0, 0]),
            ],
        )
        self.wm._send.reset_mock()
        self.wm.active_window.return_value = 124
        processes["activity"].poll.return_value = 0
        processes["progress"] = Mock(pid=703)
        self.windows.sync_stack(processes)
        self.wm._send.assert_not_called()

    def test_reclick_refreshes_only_our_group_and_new_siblings_join_on_placement(self):
        self.stack_fixture()
        self.wm.find_by_pid.side_effect = [123, 124, 125]
        self.popen.side_effect = [Mock(pid=p) for p in self.ids.values()]
        processes = {}
        for name in ("main", "activity", "progress"):
            proc = views.open_view(name)
            proc.poll.return_value = None
            self.assertTrue(self.windows.place(proc, RECT))
            processes[name] = proc
            self.windows.sync_stack(processes)
        self.assertEqual(self.wm._send.call_count, 8)
        self.wm._send.reset_mock()
        window = self.panes[124]
        window.get_geometry.return_value = Mock(width=300, height=150)
        for x, mask, expected in (
            (-1, views.X.Button1Mask, 0),
            (20, 0, 0),
            (20, views.X.Button1Mask, 5),
            (20, views.X.Button1Mask, 5),
        ):
            window.query_pointer.return_value = Mock(mask=mask, win_x=x, win_y=5)
            self.windows.sync_stack(processes)
            self.assertEqual(self.wm._send.call_count, expected)
        window.xinput_select_events.assert_not_called()
        self.wm.focus.assert_not_called()

    def test_not_yet_mapped_window_can_be_placed_later(self):
        proc = views.open_view("activity")
        self.wm.find_by_pid.side_effect = [views.WindowUnavailableError(), 123]
        self.assertFalse(self.windows.place(proc, RECT))
        self.assertTrue(self.windows.place(proc, RECT))
        self.wm.move.assert_called_once_with(123, RECT)

    def test_registration_is_per_object_and_controller(self):
        proc = views.open_view("activity")
        impostor = Mock(pid=proc.pid)
        self.assertFalse(self.windows.place(impostor, RECT))
        self.assertFalse(self.windows.close(impostor))
        impostor.terminate.assert_not_called()
        with patch.object(views.os, "getpid", return_value=-1):
            self.assertFalse(self.windows.place(proc, RECT))
            self.windows.shutdown()
        proc.pid += 1
        self.assertFalse(self.windows.close(proc))
        proc.terminate.assert_not_called()
        views.WindowManager.assert_not_called()

    def test_already_exited_process_is_never_signalled(self):
        proc = views.open_view("activity")
        proc.poll.return_value = 0
        self.assertFalse(self.windows.place(proc, RECT))
        self.assertFalse(self.windows.close(proc))
        self.windows.shutdown()
        proc.terminate.assert_not_called()
        proc.kill.assert_not_called()

    def test_shutdown_closes_only_registered_children_once(self):
        other = Mock(pid=702)
        other.poll.return_value = None
        self.popen.side_effect = [self.proc, other]
        first = views.open_view("main")
        second = views.open_view("progress")
        self.assertTrue(self.windows.close(second))
        self.assertFalse(self.windows.close(second))
        first.terminate.assert_not_called()
        first.wait.side_effect = [subprocess.TimeoutExpired("kitty", 0.6), 0]
        self.windows.shutdown()
        self.windows.shutdown()
        first.terminate.assert_called_once_with()
        first.kill.assert_called_once_with()
        second.terminate.assert_called_once_with()
        second.kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
