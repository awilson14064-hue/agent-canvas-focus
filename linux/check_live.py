"""Exercise a private three-pane demo with a self-closing Bash terminal."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
from native import request


def until(read, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(0.1)
    raise RuntimeError("The workspace did not reach the expected state")


def check(folder):
    settings = folder / "settings.json"
    env = dict(os.environ, XDG_RUNTIME_DIR=str(folder), AGENT_CANVAS_SETTINGS=str(settings))
    # The shell writes only its own terminal dimensions. No input is injected.
    script = """
        test -t 0 && test -t 1 || exit 1
        echo 'Focus local terminal check'
        for ((i=0; i<450; ++i)); do
            test -e "$1/finish" && exit 0
            stty size >> "$1/sizes"
            sleep 0.1
        done
        exit 1
    """
    (folder / "fixture.sh").write_text(script)
    proc = subprocess.Popen([
        str(ROOT / "scripts/agent-canvas-focus"), "--demo", "--hold", "--style", "phi",
        "--cwd", str(folder), "--program", "/bin/bash", "--noprofile", "--norc",
        str(folder / "fixture.sh"), str(folder),
    ], env=env)
    try:
        path = until(lambda: next(folder.glob("acv-*/events.sock"), None))

        def send(key="", pane="main"):
            return request(path, pane + ":" + key)

        def running():
            times = send("cadence")
            return all(len(times.get(role, [])) >= 15 for role in ("main", "activity", "progress"))

        until(running)
        until(lambda: len(send()["frames"]) >= 2)
        time.sleep(3)
        data = send()
        print(data["performance"], flush=True)
        if os.environ.get("FOCUS_QUALITY") == "gl" and not data["openGL"]:
            raise RuntimeError("OpenGL was requested but the workspace fell back to CPU")
        seq = data["frames"][0]["seq"]
        send(f"review/{seq}")
        for pane in ("activity", "progress"):
            if send(pane=pane)["review"]["seq"] != seq:
                raise RuntimeError("Companion did not follow the selected event")
        send("x")
        if not send(" ")["paused"] or send(" ")["paused"]:
            raise RuntimeError("Pause or resume failed")
        for key, theme in enumerate(("relay", "orbit", "thread", "phi"), 1):
            if send(str(key))["style"] != theme:
                raise RuntimeError("Theme switch failed")
        if json.loads(settings.read_text())["style"] != "phi":
            raise RuntimeError("Theme did not persist")
        sizes = folder / "sizes"
        columns = lambda: int(sizes.read_text().splitlines()[-1].split()[1])
        before = columns()
        send("n")
        until(lambda: columns() > before)
        time.sleep(0.5)
        send("n")
        until(lambda: columns() == before)
        until(running)
    finally:
        (folder / "finish").touch()
        if proc.wait(timeout=15):
            raise RuntimeError("Focus launcher failed")
    if path.exists():
        raise RuntimeError("Controller socket still exists after exit")
    print("PASS: terminal, linked review, themes, pause, settings, resize and exit")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="focus-", dir="/tmp") as temp:
        check(Path(temp))
