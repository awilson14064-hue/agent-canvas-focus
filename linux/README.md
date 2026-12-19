# Focus on Linux with the shared OpenGL artwork

This source preview uses the same four shaders as the Windows port and
the artwork parameters from the Mac renderer. The existing portable download
has a separate runtime. Use a fresh checkout for these steps.

Use an X11 or Xwayland desktop, a recent Kitty (0.50+), an OpenGL 3.3
driver with EGL and the [Linux system packages](../README.md#follow-a-live-conversation).
Install Python's venv package for your distribution if needed. From the
repository root, run

```sh
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install moderngl==5.13.0
.venv/bin/python -B mac/letters.py
./scripts/agent-canvas-focus --watch --demo --hold --style phi
```

Run `./scripts/agent-canvas-focus` without arguments for the chooser.
The launcher prefers a prepared portable runtime, then the local virtual
environment, then system Python. The artwork uses the generated
`mac/Letters.rgba` atlas. Regenerate it after updating the veRn paths or
glyphs. For the reference atlas use Pillow 12.1.1.

The controller prints the OpenGL device at startup. Smooth borders with
Flow, Still or Plain backgrounds use EGL. Custom packs and glyph edges
use CPU artwork. An unavailable OpenGL setup also falls back to CPU.
Set `FOCUS_QUALITY=cpu` to force that path.

The OpenGL clock targets 60 frames per second. The CPU frame limit in Studio
applies to the fallback. The Linux controller delivers each image through
Kitty and reports delivery acknowledgments. Actual display refresh can differ.
Large images scale to fit the private transport limit of 2,097,152 pixels.
Terminal text stays at native resolution.

## Verify a checkout

```sh
.venv/bin/python -B linux/check_frames.py build/linux-frames
.venv/bin/python -B parity/compare.py build/linux-frames --max-mean 0.1
FOCUS_QUALITY=gl .venv/bin/python -B linux/check_live.py
```

The first two commands compare fixed-clock images with the
[Mac reference](../parity/). The last command opens a temporary Bash
terminal and two companion panes. It uses simulated events, private
settings and a self-closing fixture. It checks the controller, event
selection, pause, themes and terminal resizing. Test actual keyboard
input, window focus, and your live CLI separately.
