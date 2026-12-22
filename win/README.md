# Agent Canvas on Windows

See your agent’s actions in live diagrams.

This source preview runs on Windows 11 x64. The left window hosts one interactive terminal or a read-only timeline. Activity and Inside are read-only. The three panes share the Mac and Linux session, preferences, replay, hit targets and artwork clocks.

## First launch

1. Install [uv](https://docs.astral.sh/uv/) or 64-bit Python 3.12 with `py.exe`.
2. Put the source checkout in a writable folder. Double-click **AgentCanvas.cmd** at the top level. Keep the folder in place after setup.
3. Choose **Watch guided replay** to explore without an account. Choose **Open local shell** for Windows PowerShell. Use **Start Codex** or **Start Claude Code** for a new CLI session in the selected project. Install and sign in to those CLIs separately.

The first run needs internet access. The launcher prepares a local Python 3.12 environment, downloads two pinned xterm.js packages with SHA-512 checks and builds the veRn atlas from the repository artwork. The frontend loads locally, without a web server. After a source update, close Agent Canvas and run `.\AgentCanvas.cmd --prepare` to refresh the environment. You can rerun the prepared demo offline.

## Start menu and taskbar

Run `.\AgentCanvas.cmd --install` in PowerShell from the project root. This uses the Windows .NET Framework compiler to build `build\windows\Agent Canvas.exe` and adds **Agent Canvas** to your Start menu. Launch it, right-click its taskbar icon and choose **Pin to taskbar**.

Keep the checkout and its build folder in place. Rerun the install command to refresh the icon or launcher. To remove the shortcut, unpin the app and delete **Agent Canvas** from your Start menu programs folder.

## Command line

From PowerShell at the project root, run any one of these examples.

```powershell
.\AgentCanvas.cmd
.\AgentCanvas.cmd --watch --demo --hold --style phi
.\AgentCanvas.cmd --watch --demo --hold --gallery --quality balanced
.\AgentCanvas.cmd --hold --cwd "$PWD" --program codex.exe
.\AgentCanvas.cmd --hold --cwd "$PWD" --program claude.exe
.\AgentCanvas.cmd --hold --cwd "$PWD" --program powershell.exe -NoProfile
```

Put options for Agent Canvas before `--program`. Everything after the executable goes to the CLI. Use a native executable. Shell scripts, WSL programs and npm command wrappers do not provide the same process identity.

## Use the workspace

- Click a pane to use it. In a display pane, press **4** for Phi, **W** for veRn, **O** for settings, **S** for Studio, **N** to toggle both views and **Space** to pause. In the CLI hold **Ctrl+Shift** with the same keys. Ordinary text belongs to the CLI.
- Click a timeline row to hold a call in both views. Press **X** to return to live. In the lower pane, use **Tab** for the next view, **/** for the Guide grid and **Enter** for the flow diagram. At +00:40 in replay, Web fetch shows a sample page label. The wheel over Details moves between calls.
- Drag a lower-right corner to resize the group. Drag a border to move a smaller group. Double-click an edge to fit the primary display again. Agent Canvas reserves the taskbar even with auto-hide enabled. It rechecks the display bounds while running. This preview keeps the group on the primary monitor.
- **Q** closes a display pane. Exit the CLI normally to close its workspace. Closing an interactive workspace with **Alt+F4** asks before stopping the CLI.
- Settings use the shared JSON format in `%USERPROFILE%\.config\agent-canvas\focus.json` by default. Set `AGENT_CANVAS_SETTINGS` to override the path. The selected folder is saved separately. **Microphone settings** opens Windows privacy settings. The CLI handles voice features.

## How linking works

The main window uses ConPTY and a local xterm.js page. The other panes use the shared event readers. They never receive terminal bytes. PowerShell alone has no linked agent.

For Codex, Agent Canvas requests `--no-daemon` when supported. It checks the launched process and a single matching chain of Codex app-server children for open rollout writers. Only an unambiguous root thread matching the local index can link. If the CLI has yet to create a log, closes it, uses a different process model or exposes no reliable writer information, the view can stay unlinked. Use **Follow Codex** with the exact ID from `/status` in that case. Filtered commentary is opt-in.

For a new direct Claude Code launch, Agent Canvas passes a fresh `--session-id` and checks for a unique matching transcript while that CLI is alive. Use **Claude transcript** to follow an existing JSONL file. Reparse points at the transcript filename are rejected. See the [shared source boundaries](../README.md#source-boundaries) for the visible event fields.

## Rendering and verification

OpenGL 3.3 draws the shared [shaders](../shaders/) directly into Qt windows at display resolution. The target is 60 updates per second. Studio reports Qt frame swaps on the main window, which can differ from physical display refresh. For unsupported drivers, packs and textured borders the shared CPU renderer is available. Select **Balanced** or use `--quality balanced` to force it. CPU resolution choices also include `1x` and `native`, subject to the shared renderer's size limits.

Run the following from the checkout after setup. The two live checks open temporary windows. The replay test accelerates Phi to 2× with Busy motion, checks for repeated animation positions and reports frame rate and 95th-percentile frame intervals separately for each pane. The ConPTY test uses the Windows .NET Framework compiler to create a temporary synthetic CLI, with an isolated index, an unrelated rollout and temporary preferences. It submits no provider requests.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -B -X utf8 -m unittest discover -s win
& $python -B -X utf8 -m unittest discover -s app/focus
& $python -B -X utf8 -m unittest discover -s tests
& $python -B win/check_live.py --demo
& $python -B win/check_live.py
& $python -B linux/check_frames.py build/windows-frames
& $python -B parity/compare.py build/windows-frames --max-mean 0.1
```

The frame capture script under `linux/` uses the shared renderer with the Windows OpenGL backend here. The [comparison](../parity/) measures artwork separately from terminal text, native input and window placement. The Windows suite skips POSIX-only tests and skips the symlink test if the account cannot create symlinks.
