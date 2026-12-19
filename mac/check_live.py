"""Offline Mac test. Only a disposable native CLI receives the synthetic events."""

import json, os, subprocess, sys, tempfile, time, sqlite3
from pathlib import Path
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app/focus"))
import native
from layout import layout


def check(root):
    ident = "11111111-1111-1111-1111-111111111111"
    env = dict(
        os.environ, CODEX_HOME=str(root), AGENT_CANVAS_SETTINGS=str(root / "prefs.json")
    )
    (root / "sessions").mkdir()
    path = root / "sessions" / ("rollout-date-" + ident + ".jsonl")
    path.write_text(
        json.dumps(
            dict(
                type="event_msg",
                timestamp="2026-12-01T01:00:00Z",
                payload=dict(type="task_started", turn_id="fixture"),
            )
        )
        + "\n"
    )
    with sqlite3.connect(root / "state_test.sqlite") as db:
        db.execute("create table threads(id text, rollout_path text, agent_path text)")
        db.execute("create table thread_spawn_edges(child_thread_id text)")
        db.execute("insert into threads values(?,?,NULL)", (ident, str(path)))
    db.close()
    # A distinct, directly owned test executable with a writable provider file.
    code = r"""
    #include <stdio.h>
    #include <unistd.h>
    #include <string.h>
    int main(int argc,char **argv){
        if(argc!=2 || !strcmp(argv[1],"--help"))return 0;
        if(!isatty(0)||!isatty(1))return 2;
        FILE *file=fopen(argv[1],"a");
        if(!file)return 3;
        puts("Agent Canvas Focus   /   synthetic CLI test");
        for(int n=0;n<1200 && access("finish",F_OK);n++)usleep(50000);
        return fclose(file);
    }
    """
    subprocess.run(
        ["cc", "-x", "c", "-", "-o", str(root / "codex")],
        text=True,
        input=code,
        check=True,
    )
    proc = subprocess.Popen(
        [
            str(ROOT / "AgentCanvas"),
            "--hold",
            "--cwd",
            str(root),
            "--program",
            str(root / "codex"),
            str(path),
        ],
        env=env,
    )
    try:
        for _ in range(250):
            if proc.poll() != None:
                raise RuntimeError("Controller exited early")
            owned = [
                p for p in psutil.Process(proc.pid).children() if p.name() == "kitty"
            ]
            if len(owned) == 1:
                args = owned[0].cmdline()
                folder = Path(
                    args[args.index("--listen-on") + 1].removeprefix("unix:")
                ).parent
                layers = [folder, folder / "1", folder / "2"]
                if all((layer / "window.json").exists() for layer in layers):
                    break
            time.sleep(0.12)
        else:
            raise AssertionError("Expected three windows in one host")
        states = [json.loads((layer / "window.json").read_text()) for layer in layers]
        assert {s["host"] for s in states} == {owned[0].pid}
        assert len({s["cocoa"] for s in states}) == 3
        assert all(s["parent"] == states[0]["cocoa"] for s in states[1:]), states
        print("One host and two separate AppKit child windows", flush=True)

        def ask(key=""):
            return native.request(folder / "events.sock", "main:" + key)

        for _ in range(80):
            data = ask()
            if data["health"] == "connected":
                break
            time.sleep(0.2)
        if data["health"] != "connected":
            import auto_source

            print(
                [(pr.pid, pr.name(), pr.exe()) for pr in owned[0].children()],
                flush=True,
            )
            for child, _ in auto_source._children(owned[0].pid, "Codex"):
                print("writer", auto_source._codex(child, root, None), flush=True)
        print("Bound", data["source"], data["health"], flush=True)
        assert data["health"] == "connected" and not data["demo"]
        import mac_views

        bounds = layout(mac_views.workarea(), ["main", "activity", "progress"], gap=12)
        assert sorted(
            tuple(json.loads((p / "window.json").read_text())["rect"]) for p in layers
        ) == sorted(bounds.values())
        if env.get("FOCUS_QUALITY") == "metal":
            data = ask("4")
            assert data["style"] == "phi"
            for _ in range(120):
                if (folder / "rails-error").exists():
                    raise AssertionError((folder / "rails-error").read_text())
                if all((pane / "presented.json").exists() for pane in layers):
                    break
                time.sleep(0.10)
            for pane in layers:
                times = json.loads((pane / "presented.json").read_text())
                assert len(times) > 1 and all(a < b for a, b in zip(times, times[1:]))
            print("Phi presented on all three Metal surfaces", flush=True)
        ask("p")
        for _ in range(60):
            if not layers[2].exists():
                break
            time.sleep(0.1)
        assert not layers[2].exists()
        (folder / "open-gallery").touch()
        ask("p")
        for _ in range(90):
            if not (folder / "open-gallery").exists():
                break
            time.sleep(0.1)
        assert not (folder / "open-gallery").exists()
        assert (
            json.loads((folder / "3/window.json").read_text())["parent"]
            == states[0]["cocoa"]
        )
        print("Gallery reopened under the same director", flush=True)
        assert ask("g")["style"] != data["style"]
        assert ask("w")["wordmark"] != data["wordmark"]
        ask("s")
        time.sleep(4)
        assert any(
            "mac_ui.py" in " ".join(p.cmdline())
            for p in psutil.Process(proc.pid).children()
        )
        assert ask(" ")["paused"]
        assert not ask(" ")["paused"]
        print("Geometry, settings, Studio, pause and resume passed.", flush=True)
        (root / "finish").touch()
        assert proc.wait(15) == 0
        assert not folder.exists()
        print("TTY exit and runtime cleanup passed.")
    finally:
        (root / "finish").touch()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="focus-check-") as d:
        check(Path(d))
