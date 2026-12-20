# One logo on three desktops

<img src="agent-canvas.png" width="128" alt="One terminal connected to two smaller terminal windows">

**Edit only the [vector master](agent-canvas.svg).** Three grayscale prompts share one medium-weight frame style and two rounded, right-angle connections. GitHub, Linux and the Mac build use the [1024 px export](agent-canvas.png). The [Windows ICO](agent-canvas.ico) contains 11 sizes made from that same PNG. Files with the older `-app` suffix are retired.

## Follow a change across machines

Use one branch and one pull request for the whole logo decision. One machine edits the SVG. The others check the same commit and report their platform, revision and any differences on the pull request. Push revisions to the same branch. Keep experiments out of the final tree and squash the review commits when merging.

## Make one change

From a clean checkout, create a branch. If you have local work, commit it on its own branch or use another worktree first.

```sh
git switch main
git pull --ff-only origin main
git switch -c shared/icon-update
```

Edit the SVG using paths and shapes. Convert lettering to outlines to avoid font differences. In a Python environment for artwork, install the export tools once. App users do not need the renderer.

```sh
python -m pip install Pillow resvg-py==0.5.0
```

Run these from the project root. Use `python3` if required. The first command rebuilds both desktop formats. The tests compare the PNG pixels with the SVG and every Windows size with the PNG.

```sh
python scripts/sync_icon.py --from-svg
python -m unittest discover -s tests -p test_branding.py
git add assets/branding/agent-canvas.svg assets/branding/agent-canvas.png assets/branding/agent-canvas.ico
git diff --cached --stat
git commit -m "Update the shared terminal icon"
git push -u origin shared/icon-update
```

Open a pull request from that branch into main. Ask each desktop to check the same commit. After review, merge once. Each machine can then switch to main, run `git pull --ff-only origin main` and compare `git rev-parse --short HEAD`. A download from an older release stays on its original snapshot.

## Update each installation

| Where | What to check |
| --- | --- |
| GitHub | Refresh the repository home page. The README displays the PNG. |
| Linux | Relaunch the checkout. Check the launcher, main terminal and both side windows. Older desktop entries with an explicit `-app.png` path need to point to `agent-canvas.png`. |
| macOS | Close the app, run `./mac/build.sh` and reopen the app in Applications. The build creates the ICNS from the same PNG. |
| Windows | In a checkout containing the Windows host, run `.\AgentCanvas.cmd --install` in PowerShell. Reopen from Start and check the taskbar. |

While [the Windows host PR](https://github.com/awilson14064-hue/agent-canvas-focus/pull/7) is open, the host is on `windows/focus-preview`. Bring the reviewed main changes into that branch for a Windows test. Once merged, all three desktops can use main directly.

When the three installations look right, publish one new version with all three downloads. A Git merge alone does not update installed apps or replace existing release files.
