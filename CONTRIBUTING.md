# Working across Linux, macOS and Windows

[The project home](README.md) shows what you can run today. [Issue #2](https://github.com/awilson14064-hue/agent-canvas-focus/issues/2) tracks the remaining differences between desktops.

## How changes reach everyone

1. Start a branch from the current `main` for one change. Use a short name such as `windows/terminal-resize`, `linux/window-grouping`, `macos/display-scale` or `shared/replay`.
2. If other people are working on the same feature, post the branch and affected files in the issue. Keep reusable changes in their own commits so another platform can test them early.
3. Open a pull request into `main`. Explain what changed, what you ran and what still needs a real device. Use a draft while the change is incomplete.
4. Check the combined changes before merging. Keep the original commits when another branch builds on them. After the merge, bring the updated `main` into ongoing work.

A merge updates the source in GitHub. An installed app changes when you update or rebuild it. A release is a separate, named snapshot with its own downloads. One release can have a different package for each supported system.

For a complete example, see [one logo on three desktops](assets/branding/README.md).

## Where changes belong

| Area | Start here |
| --- | --- |
| Shared activity, replay and settings | [Focus modules](app/focus/), [layout](layout.py) and [public feed](public_feed.py) |
| Linux | [Desktop launcher](scripts/agent-canvas-focus), [chooser](app/focus/chooser.py) and [portable runtime](portable/) |
| macOS | [AppKit and Metal](mac/), [chooser](app/focus/mac_ui.py) and [window management](app/focus/mac_views.py) |
| Windows port | [Port coordination](https://github.com/awilson14064-hue/agent-canvas-focus/issues/2) for the native terminal and window host |
| Graphics | [Shared OpenGL shaders](shaders/), [Metal source](mac/) and [reference frames](parity/) |

Keep terminal input, window APIs and packaging local to each platform. Share the event model, artwork inputs and behavior wherever possible. A useful example is the same 36 values driving the Metal and OpenGL artwork.

## What to check

Run the [offline tests](README.md#offline-checks) for shared behavior and the [image comparison](parity/) for rendering changes. For desktop changes, start a guided replay, select an event and check both companion panes. Exercise resizing, pause, resume, shortcuts and closing. In a local shell, confirm that input reaches only the main terminal.

Report anything you could not test. A matching image says nothing about keyboard focus or animation speed. Use synthetic data in examples and leave local settings, session files and credentials out of Git.
