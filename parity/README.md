# Compare a port with the Mac artwork

These 14 lossless RGB frames come from the Metal passes at 4c7b963 on an Intel Mac. They contain only synthetic artwork. The clock is fixed so an animation can be compared without synchronizing computers.

![Phi at the first sample](metal/phi-beam-main-0.png)

## Linux and Windows

Read [frames.json](metal/frames.json). Each filename maps to the 36 floats passed to the shaders in [encodeScene](../mac/Rails.m). Use the values directly, with no additional elapsed time. Width and height are physical pixels. Coordinates start at the upper left. Clear to RGB (3, 8, 17), draw the field, then veRn if enabled, then the rails. Blend premultiplied source over destination in linear UNORM storage with no sRGB conversion. Save RGB PNGs with the same names in a separate directory.

- Indices 2, 4 and 30 are the border, travel and letter clocks. Frames 0 and 30 are half a second apart.
- Index 6 selects main, Activity or Progress (Inside). Index 18 selects the route. Indices 23 and 24 mark the main pane connections.
- Indices 7 and 25 select Relay, Orbit, Thread or Phi. Index 28 selects Beam, Halo, Matrix, Turn, Checkers, Tide, Tilt or Off. See [mac_rails.py](../app/focus/mac_rails.py) for the complete mapping.
- Generate the atlas with `python mac/letters.py`. The captured atlas SHA-256 was `54c0a45a535164cd206078b2b4fd2bce3c66c46de7ec244e99ad7870f5ee14dc`.

From the repository root with NumPy and Pillow installed, run

```sh
python parity/compare.py build/port-frames
```

The default requires identical RGB values. Missing frames and wrong sizes fail. For GPU rounding differences, `--max-mean N` allows up to N mean absolute channel levels (0–255) separately in the 36-pixel border and center. Peak error is diagnostic. Report any tolerance used and inspect localized differences. These samples cannot establish native window behavior, text quality or frame rate.

The fixed Relay reference uses Comet. Run `python parity/check_circuit.py` to check Relay’s default Circuit light with OpenGL. The test samples the top border in each of the three pane sizes from a 1920 × 1080 Windows display at 125%. It checks that all three pulses are visible and that the five transitions between bright and dim portions are continuous.

For each OS, also exercise guided replay, event selection and the linked Activity and Inside views. Check typing and resizing in a real shell, focus and group movement, pause and resume, toggling side panes, settings persistence and clean exit. Report the commit and remaining differences in [issue #2](https://github.com/awilson14064-hue/agent-canvas-focus/issues/2).

## Repeat on macOS

From the project root after setting up the [Mac dependencies](../mac/README.md), run

```sh
mkdir -p build
.venv/bin/python -B mac/letters.py
clang -O3 -fobjc-arc -framework Cocoa -framework QuartzCore -framework Metal mac/preview.m -o build/ParityPreview
.venv/bin/python -B parity/capture.py build/mac-frames
.venv/bin/python -B parity/compare.py build/mac-frames
```

The optional fourth and fifth preview arguments set the first frame and pane role. A single-frame capture with an explicit first frame writes the shader inputs to stderr and raw BGRA to stdout. The live renderer and installed application are unchanged.
