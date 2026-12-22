<p align="center"><img src="assets/branding/agent-canvas.png" width="128" alt="Agent Canvas"></p>

# Agent Canvas Focus

Agent Canvas Focus shows one agent conversation from several angles. When you start Codex or Claude Code, the left window is the real CLI. Activity on the right draws the latest action and explains what that kind of tool does. Below it, Inside breaks that action into pictures. Side windows never submit a prompt or start a second agent.

| Platform | Availability | Get started |
| --- | --- | --- |
| Linux x86-64 | Portable download and OpenGL source preview | [Install and run](#quick-start-on-linux) · [OpenGL setup](linux/) |
| macOS 14+ | Source preview | [Build the Mac app](#build-on-macos-preview) |
| Windows 11 x64 | Source preview | [Run on Windows](#run-on-windows-preview) |

All three platforms share one project. The default branch, `main`, contains the integrated source. [Releases](https://github.com/awilson14064-hue/agent-canvas-focus/releases) list packaged downloads. See [how the platforms fit together](CONTRIBUTING.md) or [compare the artwork](parity/).

![Guided replay showing a file read in the timeline, the Learn illustration and the three steps in Inside](docs/guided-replay.png)

## Run on Windows (preview)

Install [uv](https://docs.astral.sh/uv/) or 64-bit Python 3.12 with the Windows Python launcher. In a writable checkout, double-click **AgentCanvas.cmd**. The first run downloads the local runtime and terminal assets. For an offline replay after setup, run this from PowerShell.

```powershell
.\AgentCanvas.cmd --watch --demo --hold --style phi
```

The Windows host uses ConPTY for the interactive CLI, three linked Qt windows and the same OpenGL artwork as Linux. **Ctrl+Shift+4** selects Phi from the CLI. See the [Windows guide](win/) for setup, session linking, taskbar placement and tests.

## Build on macOS (preview)

Use the source checkout on macOS 14 or later with the Xcode Command Line Tools, Python 3.11+ as `python3`, and Kitty 0.50+ in `/Applications` or `~/Applications`. From the project root, run

```sh
./mac/build.sh
open "$HOME/Applications/Agent Canvas Focus.app"
```

Choose **Watch guided replay** to try all three windows without an agent account. **Ctrl+Shift+4** selects Phi. The preview uses a locally signed launcher and a private copy of Kitty. See the [Mac setup and measurements](mac/README.md) for microphone access, display options and current performance limits. The Linux download below is a separate build.

## Quick start on Linux

[Download Agent Canvas Focus for Linux x86-64](https://github.com/awilson14064-hue/agent-canvas-focus/releases/latest/download/Agent-Canvas-Focus-linux-x86_64.tar.gz). Open a terminal in the download folder and run these commands.

```sh
tar -xzf Agent-Canvas-Focus-linux-x86_64.tar.gz
cd Agent-Canvas-Focus
./AgentCanvas
```

On first launch, Focus downloads and verifies about 113 MB from Debian and Kitty. Everything needed for the app goes into the local `runtime/` folder. No administrator access or separate Python or Kitty installation is required. Run `./AgentCanvas` again to reopen the app.

Use an x86-64 Linux desktop with glibc 2.36 or newer, X11 or Xwayland, a working graphics driver and at least 690 × 415 pixels of usable screen area. Allow 650 MB free during setup. The launcher uses Bash and common Linux utilities including GNU coreutils and getconf. First setup also uses GNU tar, xz, xargs and either curl or GNU wget. Extract to a writable Linux filesystem that allows executable files and symbolic links.

**Try the artwork first.** Run `./AgentCanvas --watch --demo --hold` to watch a guided replay. Click a step on the left to explore it on the right. Press **G** to change the border and **W** to change the veRn animation. The replay works offline after setup.

**Prefer a click?** Put the folder where you plan to keep it and run `./AgentCanvas --shortcuts`. This adds an Applications menu entry and a shortcut on desktops with a Desktop folder. If prompted, choose **Allow Launching**. Existing shortcuts are left alone.

**Take it to another computer.** Run `./AgentCanvas --prepare` once while online. Copy the whole prepared folder, including `runtime/`, to a compatible machine. Use an archive to preserve permissions and links when transferring on a USB drive. [Portable runtime notes](portable/README.md) cover offline transfer, verification and troubleshooting.

## Follow a live conversation

Install and sign in to Codex or Claude Code on the target computer. Focus looks on `PATH` and in `~/.local/bin`. The download includes no accounts, credentials or chat histories.

Choose a project folder and click **Start Codex** or **Start Claude Code**. Type in the terminal on the left. It is a new interactive session. Input and any voice features belong to the CLI. Focus does not connect a microphone or relay another chat. The launcher keeps Activity and Progress beside the CLI by default. Clear that checkbox to use your saved layout.

**Read-only timeline · Artwork** lets you follow an explicit Codex session ID, a Claude Code transcript or a running Agent Canvas director that already has an active binding. You can also load a local artwork pack. The guided replay works without an account.

<details>
<summary>Use system packages instead of downloading the portable runtime</summary>

In a fresh source checkout without a `runtime/` folder, run `./scripts/agent-canvas-focus`. This path uses `/usr/bin/python3` (3.11 or newer), PyGObject with GTK 3, NumPy, Pillow, python-xlib, DejaVu Sans Mono and a recent Kitty with custom remote control policies and background images. On Debian-style systems the Python packages are available as python3-gi, gir1.2-gtk-3.0, python3-numpy, python3-pil and python3-xlib. Install Kitty under `~/.local/kitty.app` or on PATH.

</details>

## Follow a fast task

The top-right pane has three clickable tabs. A dot marks the current view.

- **Status** shows what is happening to the turn. A moving gear means the agent is working. A clock means waiting, and a bell calls for attention. The latest observed action and its time appear beside the picture.
- **Learn** illustrates the current tool or event and explains what it does. For example, a search looks for a match and a read opens the contents. During rapid calls the illustration can stay up for 1.6 seconds while the recent steps below it keep changing. A change in task state takes priority.
- **Details** lets you inspect a single action. Click a row or scroll over the pane to step through the calls, including repeated ones. The picture identifies the tool. Beside it you can see the duration, exit code, reported outcome or route between agents when recorded. The duration is the provider’s reported value for the selected call and may be shorter than the time you saw on screen. It is never a sum of the grouped calls. Scroll forward to the newest event or press **X** to follow live activity again.

Click a step in the timeline or the History view. The upper right pane holds that step while new actions arrive. In Learn you can also see an example when space permits. The task and timeline continue. Use **Older**, **Newer** and **Back to live** to move between actions. The example is illustrative. It does not reveal the original command. Repeated actions are grouped and the timeline retains up to 32 events from the turn.

## Explore a call through pictures

In the guided replay, select **Read** at **+00:08**. Inside shows `panel.py`, a code symbol and the requested lines 18–42. Select **Edit** at **+00:16** to find the earlier read by filename. Equal filenames can come from different directories. At **+00:40**, open **Guide** and press **Enter** to see the web host, fetch operation and page together. Scroll to explore other cards.

During a live turn, drawings use the reported target when available. A Python read explains that opening the source does not run it. A Git status check shows pending changes, while Git log shows commits. Line ranges describe the request, not proof of what was returned. When a provider withholds a destination, the card can show **Target unavailable**.

Try selecting a test. The top pane shows a flask. **Inside** shows the test, the checks and their result. The pictures explain what a tool does. The app does not observe the internal stages of a command. A success badge requires a reported outcome. When a turn ends, Inside holds the last action and labels it as such.

Click a tab in the bottom pane or press **Tab** there to cycle them. On a narrow screen, Tab reveals views that do not fit on one line.

| View | What you can do |
| --- | --- |
| Inside | See the input, operation and output. Scroll to review nearby calls. Use **X** to return to the live action. |
| Map | Follow the arrows through recorded calls. Click an icon to open its illustration and select the same event above. |
| Guide | Select a timeline step to see its tool, time and available target. Browse another card to see the latest matching call in this turn. Select **All icons** or press **/** to browse by picture. Click an icon for an example, then press **Enter** to switch between the card and its flow. Use the wheel or brackets to move through entries or pages. |
| Summary | Compare recent lookups, edits, tests, actions, helper events and updates. The most frequent groups fit first. |
| History | Revisit recent events and select an earlier step. |

The guide works without a live feed. Its 15 tool cards cover Shell, Read, Search, Edit, List files, View image, Tool call, Message, Delegate, Helper finished, Git, Test, Python, Web search and Web fetch. Eleven more cover chat and task events. Browsing examples does not execute a command or change the live timeline.

## Shortcuts

Use the clickable footer or type a shortcut in a display pane. In the CLI, use **Ctrl+Shift** with the indicated letter. Plain letters in the CLI are always shell input.

| Action | Display pane | CLI |
| --- | --- | --- |
| Open Settings | O | Ctrl+Shift+O |
| Open Studio | S | Ctrl+Shift+S |
| Cycle the border theme | G or 1–4 | Ctrl+Shift+G or Ctrl+Shift+1–4 |
| Cycle Ambient, Balanced and Busy | U | Ctrl+Shift+U |
| Switch Single, Tiles and Drift | K | Ctrl+Shift+K |
| Change the veRn scene | W | Ctrl+Shift+W |
| Change the veRn glyph style | Y or comma and period | Ctrl+Shift+Y |
| Change the border glyph style | J | Ctrl+Shift+J |
| Cycle Circuit, Comet, Ripple and Off | Z | Ctrl+Shift+Z |
| Show or hide both views | N | Ctrl+Shift+N |
| Pin both views or return to Auto | F | Ctrl+Shift+F |
| Cycle Status, Learn and Details | L | Ctrl+Shift+L |
| Toggle the bottom pane’s History view | H | Ctrl+Shift+H |
| Turn motion off or on | M | Ctrl+Shift+M |
| Pause the display while work continues | Space | Ctrl+Shift+Space |
| Review older or newer actions | [ and ] | Use a display pane |
| Return to the live action | X | Use a display pane |
| Show the shortcut guide | ? | Use a display pane |

Click any pane to bring the connected windows to the front together. The clicked pane keeps keyboard focus. On supported X11 and Xwayland desktops, returning to the group also restores minimized panes on this desktop. Closed panes, views hidden in the app and windows on other desktops stay out of the way.

**Q** closes a display pane. Closing the main read-only timeline closes its companions. Exit a directly launched CLI normally to close its workspace. A guided replay is labeled Demo. Press R in a display pane to restart it. D switches between replay and the linked source if there is one.

## Appearance and layout

- **Auto** opens companion windows as tools and updates arrive. It folds them away after an explicitly completed turn. **Keep open** holds them alongside the main view. **Focus** leaves the main view on its own.
- **Relay**, **Orbit**, **Thread** and **Phi** have distinct edge animations. Phi folds diamond shapes between hinges spaced in a Fibonacci sequence. In Flow mode, intersecting circles open and close behind the border. The inner pattern, outer line and branch connections share one clock. **Border motion** sets the pace and brightness for each theme. Ambient slows the lights and dims them. Balanced is the default. Busy brings the highlights closer together in time. A short pulse travels toward Activity for new tool events and toward Progress for updates. Studio lets you switch off these pulses separately.
- **Working light** runs around the main edge, visits Activity, returns to the main window and visits Progress. It skips closed panes. Two subtle waves cross within the trail. The bright stripe appears only during confirmed work. It disappears on completion, while waiting, during a pause or if the source loses its connection. The softer border motion is independent. Command frequency and helper count have no effect on speed.
- **Beam** sweeps light through the original veRn lettering. **Halo** wraps it in orbiting lights. **Matrix** rebuilds the text as illuminated cells. **Turn** rotates solid letters with a front, back and side walls. **Checkers** opens a moving grid of square apertures. **Tide** moves waves of light across the letters. **Tilt** rocks the 3D lettering around several axes. **Off** hides the wordmark.
- **veRn layout** in Studio can show a single mark, repeat the scene in alternating tiles or let the tiles drift. Narrow panels fall back to a single mark. **veRn placement** chooses the main window or all windows.
- **Glyph style** changes how the same moving lettering is drawn, from Smooth to ASCII, Letters, Edges, Shade, Half blocks, Quadrants, Sextants, Braille, Octants, Sharp 32, Fine and Fine Sharp. These are native background renderings. Text size and the CLI input surface stay unchanged. Choose a separate border style or **Match veRn** to carry the same texture through the edges.
- **Studio** changes the inner pattern, wordmark placement, edge line, palette, monochrome, animation speed, glow and fold delay. Use **Reset this theme** to restore its artwork settings. The workspace layout, frame limit, fold delay, motion switch and activity view apply across themes.

## Motion on slower machines

For CPU artwork, Studio offers a **CPU frame limit** of 15, 24 or 30 frames per second. Start at 24. If the machine has little headroom, try 15 or turn motion off. The performance display measures Kitty acknowledgments for the main window. It reports the average delivery rate and the gap that covers 95% of recent frames. For 24 fps the target interval is about 42 ms. Monitor refresh, desktop compositing and background throttling can affect what you see.

Rendering workers keep at most one frame in flight per window. The companion windows share a render when they have the same size and timing. The initial surface is a PNG. When supported, subsequent frames use private RGBA files in the runtime directory. Each window can fall back to PNG independently.

## Saved choices

Settings save per theme in `$XDG_CONFIG_HOME/agent-canvas/focus.json`, normally under `~/.config`. To keep preferences on another drive, set `AGENT_CANVAS_SETTINGS` to the desired JSON file path. The project picker saves the chosen folder in a separate file beside it. Animation settings do not store session IDs or event text.

## Source boundaries

For local Codex launches, Focus adds `--no-daemon` when the installed CLI advertises it, so a writer can be identified for that terminal. Automatic binding looks for the directly launched CLI process and its own session evidence. The reader does not choose the newest log. When identity is ambiguous, it stays unlinked. An unlinked or unavailable source cannot establish that work finished. Completion describes a turn and helpers may continue.

Guide, Inside and Activity can show a short filename, a web host and short page name, a repository and issue or PR number, or a recognized Git operation. For example, selecting Web fetch can show `WebFetch · docs.example.org/…/install`. Guide labels the selected step or the latest matching call. Replay examples are synthetic. If no detail is available, a card can still show a labeled teaching example. URL credentials, query strings, fragments, full local paths and search terms are omitted. Filenames and domains may identify a project, so check the screen before sharing it.

The views use recognized public events. They omit private reasoning, raw tool output, prompts and arbitrary command arguments. A recognized command can show a single label such as **Search**, **Read** or **Test**. A command without reliable evidence remains **Shell**. Some calls appear only when the provider reports their completion. To display filtered public Codex commentary, check **Include filtered public updates from Codex** or pass `--public-updates` before `--program`. Claude Code pairs recognized tool calls with results by ID and skips result bodies. Provider formats and process wrappers can change. In those cases choose an explicit session or transcript.

## Launch options

```sh
./scripts/agent-canvas-focus --watch --demo --hold
./scripts/agent-canvas-focus --cwd "$PWD" --program codex
./scripts/agent-canvas-focus --watch --codex "$SESSION_ID" --public-updates
./scripts/agent-canvas-focus --watch --claude "$TRANSCRIPT"
./scripts/agent-canvas-focus --watch --demo --pack ./pack.json
```

Place any options before `--program`. A pack is a local JSON manifest such as `{"version":1,"frames":["frame1.png","frame2.png"],"fps":4}`. It supports one to 32 PNG, JPEG or WebP frames in the pack directory or its subdirectories. It loads images only. Turn the wordmark off if you want an unobstructed image layer.

## Build your own panel

Start with `app/focus/step_map.py`. It demonstrates a complete clickable view. A smaller example draws one dot per retained event and makes the dots clickable. Save this as `app/focus/dots.py` in a development copy.

```python
def hits(snap, w, h):
    if snap["health"] != "connected" or w < 1 or h < 1:
        return {}
    events = snap["frames"][-((w + 1) // 2):]
    return {(i * 2, h // 2): event["seq"] for i, event in enumerate(events)}


def render(put, snap, w, h, phase):
    selected = (snap["review"] or snap["lesson"] or {}).get("seq")
    for (x, y), seq in hits(snap, w, h).items():
        put(x, y, "●" if seq == selected else "○", "accent")
```

In `panels.py`, add `dots` to both local import forms alongside `step_map`. Add `"Dots": (dots.render, dots.hits),` to `PANELS`. Use `None` instead of a hit function for a read-only panel. Restart Focus, run a replay and use Tab in the bottom pane to find the new view.

The drawing area starts at column and row zero. The available color roles are `accent`, `ink`, `dim`, `peer`, `success` and `warn`. Keep text within the supplied width and height. Phase is a display clock, never evidence that work has progressed. Use the provided snapshot for event data. It has up to 32 frames, a selected review or held lesson when present, a connection status and a demo flag. It omits commentary, paths, prompts, command arguments and raw output. A hit must refer to a recorded event. Source modules run as normal Python code, so review them before adding them. Artwork packs load images only.

To extend the visual vocabulary, start with the fixed labels and examples in `native_content.py`, the flows in `action_diagram.py` and the example selectors in `tool_gallery.py`. Keep provider recognition in the source adapters. Add a synthetic test for the new event, missing fields and an unknown tool.

## Offline checks

Use `./runtime/bin/python` on Linux or `./.venv/bin/python` on macOS in place of `python3` to test with the prepared runtime.

```sh
python3 -B -m unittest discover -s app/focus -p 'test_*.py'
python3 -B -m unittest discover -s tests -p 'test_*.py'
```

The unit tests use synthetic events and do not open a live workspace. Actual placement, focus, animation and display scaling depend on the desktop environment.

## License

The original code and built-in artwork are available under the [MIT license](LICENSE). [Attribution and third-party software](NOTICE.md) lists what is downloaded separately.
