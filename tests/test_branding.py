"""Run from any desktop to detect inconsistent logo sources before packaging."""
from importlib.util import find_spec
from io import BytesIO
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from sync_icon import SOURCE, SIZES, render


class BrandingTests(unittest.TestCase):
    def test_shared_source(self):
        source = SOURCE.relative_to(ROOT).as_posix()
        for name in ("README.md", "AgentCanvas", "app/focus/chooser.py",
                     "app/focus/controls.py", "app/focus/kitty_views.py",
                     "app/focus/mac_ui.py", "mac/build.sh", "portable/setup",
                     "portable/shortcuts.py"):
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn(source, text)
                self.assertNotIn("agent-canvas-app.png", text)
        if (ROOT / "AgentCanvas.cmd").exists():
            text = (ROOT / "win/branding.py").read_text(encoding="utf-8")
            self.assertIn(source.replace(".png", ".ico"), text)

    @unittest.skipUnless(find_spec("resvg_py"), "Install resvg-py to check SVG export")
    def test_png_matches_master(self):
        png = render(SOURCE.with_suffix(".svg"))
        with Image.open(BytesIO(png)) as expected, Image.open(SOURCE) as actual:
            self.assertEqual(actual.size, (1024, 1024))
            self.assertTrue(
                actual.convert("RGBA").tobytes() == expected.convert("RGBA").tobytes(),
                "Refresh both exports with python scripts/sync_icon.py --from-svg",
            )

    def test_windows_frames_match_png(self):
        with Image.open(SOURCE) as src, Image.open(SOURCE.with_suffix(".ico")) as ico:
            self.assertEqual(src.width, src.height)
            self.assertGreaterEqual(src.width, 512)
            self.assertEqual(ico.ico.sizes(), {(n, n) for n in SIZES})
            for size in ico.ico.sizes():
                with self.subTest(size=size):
                    actual = ico.ico.getimage(size).convert("RGBA")
                    expected = src.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
                    self.assertTrue(actual.tobytes() == expected.tobytes(),
                                    "Refresh the Windows icon with python scripts/sync_icon.py")
