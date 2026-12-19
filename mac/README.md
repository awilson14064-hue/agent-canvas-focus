# Agent Canvas Focus for macOS

This source preview shares Focus's artwork, diagrams, settings, CLI and event
readers with Linux. It uses AppKit for the windows and Metal for Retina motion.

## Install from source

Use macOS 14+ with the Xcode Command Line Tools, Python 3.11 or newer as
`python3` and Kitty 0.50+ in `/Applications` or `~/Applications`. Use a writable
checkout. The first build needs internet access for Python dependencies.
Close any running Focus workspaces before updating the installed app.

```sh
./mac/build.sh
open "$HOME/Applications/Agent Canvas Focus.app"
```

The build creates a local Python environment, generates the letter atlas,
compiles the renderer and signs the launcher locally. There is no notarized
Mac download for this preview. The original Kitty app stays in place.

Open **Agent Canvas Focus** in your home Applications folder. Select the project
folder and choose **Start Codex**, **Open local shell**, or **Watch guided replay**.
Claude Code appears when its CLI is installed on PATH. The Mac launcher defaults
to keeping both companion windows open. The right panes never submit prompts.

- Ctrl+Shift+O opens settings. Ctrl+Shift+S opens Live Studio.
- Ctrl+Shift+G changes theme. Ctrl+Shift+W changes the veRn animation.
- Ctrl+Shift+N toggles the side panes. Ctrl+Shift+Space pauses motion.
- With a display pane focused, use a plain letter. Q closes that pane.
- Exit the main CLI to finish its workspace. The read-only replay closes with Q
  in its left pane. The launcher itself can be opened again for another workspace.

### Retina · Metal

The macOS 14+ renderer targets 60 Hz at the actual backing resolution of
each window. **Ctrl+Shift+4** selects **Phi**. Its linked border panels have
lengths of 5, 8, 13, 21, 34, 55 and 89 units. Each folding joint follows the
previous joint by the golden angle. With the inner pattern on Match and the
background on Flow, the center animates 19 interlocking circles, golden
spirals and hinged plates in groups of 5, 8 and 13. **Ctrl+Shift+1–3** selects
Relay, Orbit or Thread. Each theme retains its own settings.

A single click-through Metal layer per window draws the borders, background
and veRn on the same clock. Kitty continues to draw the text and handle input.
The veRn atlas comes from the existing Focus paths. The 3D effects, glyphs,
pulses and rail glow are GPU approximations. Packs and non-smooth borders
use the CPU renderer. The CPU frame limit in Studio affects that path only.

Each display link uses an independent command queue and allows at most two
frames in flight. Hidden windows, display sleep, an inactive login session
and missing controller updates suspend rendering. A failed initialization
or stalled presentation switches the workspace to Balanced for that run.
The launcher, signed microphone permission and private terminal copy remain
independent of the shaders.

**Ctrl+Shift+S** reports the lowest sampled presentation rate and the
worst 95th-percentile interval. The first reading needs 120 presentations.
Run `.venv/bin/python -B mac/check_rails.py /private/tmp/acv-… --seconds 60`
with a visible workspace and unchanged layout for a longer sample. These
timestamps cover displayed artwork in each pane. They do not measure input
latency, terminal throughput or time spent waiting for a CLI response.
Set `FOCUS_PROFILE=1` for optional per-pane timing samples in
`presented.json.gpu`. Each row holds the callback, end of encoding, GPU
start and end, kernel start and end, and display target in monotonic seconds.
No terminal text enters those samples.

The Balanced preset scales the background only, limiting the long edge
to 560 pixels for the main window and 340 for the smaller windows. The other
presets use a background pixel per point or the primary screen's backing scale.
Kitty renders text and diagrams at the native display resolution in all modes.
The Mac adapter blends two consecutive procedural border samples, renders the
veRn animation and activity pulses on the current clock, and spends less work
on idle companion borders. A single mapped RGBA file per pane is reused after
acknowledgment. Kitty permissions are limited to the private presentation helper.

The Finder bundle uses a runtime copy in `~/Library/Application Support/Agent Canvas Focus/runtime`.
Rebuild after changing sources. For direct use, run `./AgentCanvas --watch --demo --hold`.
Set `FOCUS_QUALITY=1x` or `FOCUS_QUALITY=retina` for higher-resolution direct launches.
The chooser remembers the last project, and Studio uses the repository's Focus
preferences. Use `FOCUS_QUALITY=metal` for direct launches with Metal artwork.

## Verification on the Intel MacBook Air

- 217 Focus and 25 shared unit tests passed using the two discovery commands in
  the root README with `.venv/bin/python -B`.
- `.venv/bin/python -B mac/check_live.py` tests an isolated native executable with
  a synthetic Codex event and temporary settings. It checks session ownership,
  three-window placement, Studio, theme changes, pause and cleanup.
- `FOCUS_QUALITY=metal .venv/bin/python -B mac/check_live.py` also checks
  that Phi delivers actual presentation times in all three windows.
- An isolated real Codex CLI launch without submitting a turn reached 23.4 fps on
  the main pane with 95% of gaps within 64 ms. Balanced guided replay measurements
  varied from about 20 to 23 fps. These are Kitty acknowledgments, not measurements
  of physical display refresh or keystroke latency. Performance varies with load.
- The direct CLI path uses macOS process ownership, process creation time and
  open writer descriptors. If a CLI changes its subprocess structure, use the
  explicit read-only session or transcript picker. A separate interactive Codex test completed a read-only gallery check.
- The Mac backend uses the primary display. A private, locally signed copy of
  Kitty hosts the three separate windows in one Agent Canvas Focus workspace.
  AppKit attaches both companion windows to the main window. Use Command-H
  to hide the group. Add `--gallery` before `--program` to open the Guide grid.
  Run `./mac/build.sh` again after upgrading Kitty to refresh the local copy.
  The Linux legacy director-state bridge is not exposed in the Mac launcher.

### Native Phi measurements

On the 1.1 GHz Intel Core i3 Air on battery, the installed build drew the
main view at 1740 × 1702, Activity at 1068 × 840 and Inside at 1068 × 838.
The table uses displayed frames per second. The 120-frame batches exclude
any incomplete batch at the end of each collection window.

| Collection window | CLI | Activity | Inside |
| --- | ---: | ---: | ---: |
| 30 seconds including a live Codex turn | 57.38 | 57.53 | 57.60 |
| 23 seconds including a Focus test run with Codex open | 56.73 | 56.68 | 56.93 |
| 61 seconds including three Focus test runs with Codex open | 53.09 | 53.55 | 53.56 |
| 20 seconds of scripted scrolling with a Focus test run | 41.32 | 41.60 | 41.58 |

In the longer sample, the CLI delivered 45.24 fps over the 25.95 seconds
occupied by the three test runs and 58.97 fps over the remaining time.
The independent display callbacks averaged 59.87 Hz. The main pane's
95th-percentile wait after kernel submission was 37.24 ms and its
95th-percentile GPU execution time was 1.19 ms. A separate GPU probe
also ran late during 44 of 65 main-pane gaps longer than 50 ms.

The system drew a 2880 × 1800 backing image for its built-in 2560 × 1600
display. The test kept the existing Mac display setting, all three windows
and all Phi geometry. The terminal now uses its solid background color
beneath Metal. Beam and Checkers skip transparent margins, and the shader
computes polar coordinates only where the curves need them.

Longer samples still dropped frames. During the live turn, 11 of 12 main
window gaps over 50 ms coincided with a delayed submission in a separate
Metal process. The scrolling run showed 53 of 66. On that run the main
window's 95th percentile wait after kernel submission was 82 ms, while GPU
execution took 1.5 ms at the 95th percentile. These are separate distributions.
The comparison points to shared delays in GPU scheduling. It cannot establish
which process or hardware constraint caused them.

For a repeatable timing check with a visible workspace, use
`.venv/bin/python -B mac/check_rails.py /private/tmp/acv-… --seconds 60 --probe`.
The optional probe builds a temporary, windowless helper before sampling.
It observes Core Video callbacks and submits one 4 KiB Metal fill at a time
at up to 15 Hz. It counts a coincidence when a wait longer than 16.67 ms
overlaps a presentation gap longer than 50 ms by at least 4 ms. Measurements
are session-local and never contain terminal content. Different runs can
vary with load and window visibility. The probe itself adds a small workload.

To inspect the artwork separately, build the preview tool from the project
root after generating the atlas. The preview uses an artificial 60 Hz clock
and never opens or records terminal windows. It cannot measure display speed.

```sh
mkdir -p build
.venv/bin/python -B mac/letters.py
clang -O3 -fobjc-arc -framework Cocoa -framework QuartzCore -framework Metal mac/preview.m -o build/Preview
build/Preview 420 3 0 | ffmpeg -f rawvideo -pixel_format bgra -framerate 60 -video_size 1740x1702 -i - -pix_fmt yuv420p -c:v libx264 -crf 13 build/Phi.mp4
```

## Microphone access

Open Agent Canvas Focus from Applications and click **Microphone…**. Choose
**Allow** in the macOS dialog. If access was denied, the same button opens
Privacy & Security → Microphone. Return to Focus and click it again to refresh.
The signed launcher stays running as the parent of the terminal workspace.
Its permission check queries authorization and input device availability
without recording. Voice input is handled by the CLI you launch. The Finder
launcher and direct shell launches can have different macOS permissions.
