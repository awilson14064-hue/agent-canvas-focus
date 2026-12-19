"""Offline checks for local runtime selection. Only fixture scripts execute."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import portable
else:
    import portable


class RuntimeTests(unittest.TestCase):
    def test_restore_only_approved_settings_without_mutating_python(self):
        keys = (
            "LD_LIBRARY_PATH",
            "PATH",
            "PYTHONHOME",
            "PYTHONPATH",
            "PYTHONNOUSERSITE",
            "GI_TYPELIB_PATH",
            "GDK_BACKEND",
            "GSETTINGS_SCHEMA_DIR",
            "GDK_PIXBUF_MODULE_FILE",
            "FONTCONFIG_FILE",
            "GIO_EXTRA_MODULES",
            "GTK_PATH",
            "XDG_DATA_DIRS",
            "GIO_MODULE_DIR",
        )
        prefix = "AGENT_CANVAS_SAVED_"
        for saved in ("0", "1", "1/host path:a:b", "110", "unsupported"):
            with self.subTest(saved=saved):
                env = {key: "/bundle" for key in keys}
                env.update({prefix + key: saved for key in keys})
                env.update(HOME="/private", DISPLAY=":7", CANVAS_VIEW_SOCKET="private.sock")
                env[prefix + "HOME"] = "1/changed"
                env[prefix + "DISPLAY"] = "0"
                with patch.dict(os.environ, env, clear=True):
                    restored = portable.host_env()
                    self.assertEqual(dict(os.environ), env)
                self.assertEqual(restored["HOME"], "/private")
                self.assertEqual(restored["DISPLAY"], ":7")
                self.assertEqual(restored["CANVAS_VIEW_SOCKET"], "private.sock")
                for key in keys:
                    self.assertNotIn(prefix + key, restored)
                    if saved == "0":
                        self.assertNotIn(key, restored)
                    else:
                        original = saved[1:] if saved.startswith("1") else "/bundle"
                        self.assertEqual(restored[key], original)

    def test_only_release_local_wrappers_override_host_executables(self):
        with tempfile.TemporaryDirectory(prefix="portable test ") as work:
            root = Path(work).resolve()
            bundled = root / "runtime/bin"
            bundled.mkdir(parents=True)
            local = root / ".local/kitty.app/bin/kitty"
            local.parent.mkdir(parents=True)
            on_path = root / "host/kitty"
            on_path.parent.mkdir()
            on_path.touch(mode=0o700)
            self.enterContext(patch.object(portable.sys,"platform","linux"))
            self.enterContext(patch.object(portable, "_BIN", bundled))
            self.enterContext(patch.object(portable.Path, "home", return_value=root))
            self.enterContext(
                patch.dict(
                    os.environ,
                    {
                        "PATH": str(bundled),
                        "AGENT_CANVAS_SAVED_PATH": "1" + str(on_path.parent),
                        "AGENT_CANVAS_PYTHON": "/unused/python",
                        "AGENT_CANVAS_KITTY": "/unused/kitty",
                    },
                )
            )
            self.assertEqual(portable.python_command(), "/usr/bin/python3")
            self.assertEqual(portable.python_command("/my/python"), "/my/python")
            self.assertEqual(portable.kitty_command(), on_path)
            local.touch()
            self.assertEqual(portable.kitty_command(), local)
            (bundled / "python").touch()
            self.assertEqual(portable.python_command(), str(bundled / "python"))
            self.assertEqual(portable.python_command("/my/python"), str(bundled / "python"))
            self.assertEqual(portable.kitty_command(), local)
            (bundled / "kitty").touch()
            self.assertEqual(portable.kitty_command(), bundled / "kitty")

    @unittest.skipIf(os.name == "nt", "Linux shell launcher")
    def test_launch_preserves_spaces_and_arguments_without_starting_app(self):
        with tempfile.TemporaryDirectory(prefix="portable path ") as work:
            root = Path(work).resolve()
            focus = root / "app/focus"
            focus.mkdir(parents=True)
            launcher = focus / "launch-views"
            shutil.copy(Path(__file__).with_name("launch-views"), launcher)
            wrapper = root / "runtime/bin/python"
            wrapper.parent.mkdir(parents=True)
            wrapper.write_text('#!/bin/bash\nprintf \'%s\\0\' "$0" "$@"\n')
            wrapper.chmod(0o700)
            for args, script in (
                ([], "chooser.py"),
                (["--cwd", "a b", "--program", "codex", "arg; $x"], "native.py"),
            ):
                output = subprocess.check_output(["/bin/bash", str(launcher), *args], cwd=root)
                self.assertEqual(
                    output.decode().split("\0"),
                    [str(wrapper), "-B", str(focus / script), *args, ""],
                )
