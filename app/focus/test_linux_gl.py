"""Linux artwork checks that do not need an OpenGL driver."""
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import linux_gl


class LinuxGraphics(unittest.TestCase):
    def test_three_clocks_advance_without_mutating_the_snapshot(self):
        values = [0.0] * 36
        values[2:6] = [1, 2, 3, 4]
        values[30], values[33] = 5, 6
        result = linux_gl.timed_parameters(values, (720, 440), 0.5)
        self.assertEqual(result[:6], [720, 440, 2, 2, 5, 4])
        self.assertEqual(result[30], 8)
        self.assertEqual(values[30], 5)
        values[3] = values[5] = values[33] = 0
        self.assertEqual(linux_gl.timed_parameters(values, (0, 0), 40), values)

    def test_private_transport_limits(self):
        for w, h in ((720, 440), (3840, 2160), (1500, 1500), (12000, 128)):
            x, y = linux_gl.frame_size((0, 0, w, h))
            self.assertLessEqual(x * y, 2097152)
            self.assertLessEqual(max(x, y), 8192)
            self.assertLess(abs(w * y - h * x), max(w, h))

    def test_fallback_without_driver(self):
        with ExitStack() as stack, patch.object(linux_gl, "ATLAS") as atlas, patch.object(
            linux_gl, "Renderer", side_effect=RuntimeError("no EGL")
        ) as create, patch.dict("os.environ", FOCUS_QUALITY="gl"), patch("sys.stderr"):
            atlas.is_file.return_value = True
            self.assertIsNone(linux_gl.start(stack))
            create.assert_called_once()
