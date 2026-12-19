"""Measure actual Focus presentations. No screen capture or terminal contents."""

import argparse
import csv
import json
import math
import subprocess
import tempfile
import time
from itertools import pairwise
from pathlib import Path


def percentile(values, fraction=0.95):
    if not values:
        return None
    return sorted(values)[math.ceil(fraction * len(values)) - 1]


def overlaps(gaps, waits):
    """Count gaps sharing at least 4 ms with a separate slow GPU submission."""
    waits = iter(waits)
    current = next(waits, None)
    count = 0
    for start, end in gaps:
        while current and current[1] < start + 0.004:
            current = next(waits, None)
        if current and min(end, current[1]) - max(start, current[0]) >= 0.004:
            count += 1
    return count


def collect(folder, duration):
    paths = [folder, *sorted(folder.glob("[0-9]*"))]
    samples = {p: [] for p in paths if (p / "window.json").is_file()}
    start = time.monotonic()
    end = start + duration
    while time.monotonic() < end:
        for path, previous in samples.items():
            try:
                points = json.loads((path / "presented.json").read_text())
            except (OSError, ValueError):
                continue
            cutoff = previous[-1] if previous else start
            previous.extend(t for t in points if cutoff < t <= end)
        time.sleep(0.25)
    return samples


def report(samples, probe=None):
    for path, stamps in samples.items():
        if len(stamps) < 2:
            raise RuntimeError(
                f"No new Metal timing data for {path}. Check visibility and motion."
            )
        role = (path / "role").read_text() if (path / "role").exists() else "main"
        size = json.loads((path / "window.json").read_text())["framebuffer"]
        elapsed = stamps[-1] - stamps[0]
        gaps = [1000 * (b - a) for a, b in pairwise(stamps)]
        print(
            role,
            size,
            len(stamps),
            "frames in",
            round(elapsed, 2),
            "s",
            round(len(gaps) / elapsed, 2),
            "fps",
            "p95",
            round(percentile(gaps), 2),
            "ms",
            "max",
            round(max(gaps), 2),
            "ms",
            sum(v > 25 for v in gaps),
            "intervals over 25 ms",
        )
        if probe:
            display, submissions = probe
            begin, end = max(stamps[0], display[0]), min(stamps[-1], display[-1])
            long_gaps = [
                (a, b)
                for a, b in pairwise(stamps)
                if begin <= a < b <= end and b - a > 0.050
            ]
            waits = [(a, b) for a, b in submissions if b - a > 1 / 60]
            print(
                " ",
                overlaps(long_gaps, waits),
                "of",
                len(long_gaps),
                "gaps over 50 ms overlapped an independent GPU wait over 16.7 ms",
            )


def load_probe(csv_path):
    display, submissions = [], []
    skipped = 0
    with csv_path.open() as stream:
        for row in csv.DictReader(stream):
            if row["kind"] == "display":
                display.append(float(row["time"]))
            elif row["status"] == "4":
                submissions.append((float(row["encoded"]), float(row["gpu_start"])))
            else:
                skipped += 1
    if len(display) < 2 or not submissions:
        raise RuntimeError("Insufficient display or Metal probe data")
    print(
        "Independent display callbacks",
        round((len(display) - 1) / (display[-1] - display[0]), 2),
        "Hz",
        "GPU wait p95",
        round(percentile([1000 * (b - a) for a, b in submissions]), 2),
        "ms",
        len(submissions),
        "completed probes",
        skipped,
        "skipped or failed",
    )
    return display, submissions


def run(folder, seconds, probe):
    if seconds < 3 or seconds > 3600:
        raise ValueError("Choose a sample of 3 to 3600 seconds")
    if not (folder / "window.json").is_file():
        raise ValueError("Expected the active controller's workspace directory")
    if not probe:
        report(collect(folder, seconds))
        return
    # Build before the interval. Write only monotonic timings to private storage.
    with tempfile.TemporaryDirectory(prefix="focus-timing-") as temp:
        exe = Path(temp) / "witness"
        output = Path(temp) / "reference.csv"
        subprocess.run(
            [
                "clang",
                "-O2",
                "-fobjc-arc",
                "-Wno-deprecated-declarations",
                "-framework",
                "Foundation",
                "-framework",
                "CoreGraphics",
                "-framework",
                "CoreVideo",
                "-framework",
                "Metal",
                str(Path(__file__).with_name("witness.m")),
                "-o",
                str(exe),
            ],
            check=True,
        )
        with subprocess.Popen([str(exe), str(seconds), str(output)]) as process:
            samples = collect(folder, seconds)
            if process.wait(timeout=5):
                raise RuntimeError("The independent Metal probe failed")
        report(samples, load_probe(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", type=int, default=32)
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Compare a separate Metal queue and display clock on this Mac",
    )
    args = parser.parse_args()
    run(args.folder, args.seconds, args.probe)
