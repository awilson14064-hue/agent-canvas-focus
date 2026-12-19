"""Compare a port's fixed-clock RGB frames with the Metal reference."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

REFERENCE = Path(__file__).resolve().parent / "metal"


def errors(reference, candidate, gutter):
    if reference.size != candidate.size:
        raise ValueError(f"expected {reference.size}, got {candidate.size}")
    diff = np.abs(np.asarray(reference.convert("RGB"), dtype=np.int16)
                  - np.asarray(candidate.convert("RGB"), dtype=np.int16))
    center = diff[gutter:-gutter, gutter:-gutter]
    border_mean = (diff.sum() - center.sum()) / (diff.size - center.size)
    return border_mean, center.mean(), diff.max()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--max-mean", type=float, default=0,
                        help="allowed mean absolute error per region, 0 to 255")
    args = parser.parse_args()
    if not 0 <= args.max_mean <= 255:
        parser.error("--max-mean must be between 0 and 255")
    failed = False
    for name, params in json.loads((REFERENCE / "frames.json").read_text()).items():
        try:
            with Image.open(REFERENCE / name) as expected, Image.open(args.directory / name) as actual:
                border, center, peak = errors(expected, actual, int(params[21]))
        except (OSError, ValueError) as error:
            print(name, error)
            failed = True
            continue
        ok = max(border, center) <= args.max_mean
        failed |= not ok
        print(f"{'PASS' if ok else 'FAIL'} {name} border={border:.6f} center={center:.6f} peak={peak}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
