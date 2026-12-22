"""Install pinned terminal assets locally. No npm, runtime CDN or web server."""

import base64
import hashlib
import subprocess
import sys
import tarfile
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(sys.prefix) / "focus-xterm"
PACKAGES = [
    (
        "xterm-6.0.0",
        "TQwDdQGtwwDt+2cgKDLn0IRaSxYu1tSUjgKarSDkUM0ZNiSRXFpjxEsvc/Zgc5kq5omJ+V0a8/kIM2WD3sMOYg==",
        ["lib/xterm.js", "css/xterm.css"],
    ),
    (
        "addon-fit-0.11.0",
        "jYcgT6xtVYhnhgxh3QgYDnnNMYTcf8ElbxxFzX0IZo+vabQqSPAjC3c1wJrKB5E19VwQei89QCiZZP86DCPF7g==",
        ["lib/addon-fit.js"],
    ),
]


def prepare():
    ASSETS.mkdir(exist_ok=True)
    for package, integrity, files in PACKAGES:
        name = package.rsplit("-", 1)[0]
        url = f"https://registry.npmjs.org/@xterm/{name}/-/{package}.tgz"
        with urlopen(url, timeout=60) as stream:
            data = stream.read(8 << 20)
        if hashlib.sha512(data).digest() != base64.b64decode(integrity):
            raise ValueError(f"Unexpected contents for {package}")
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
            for member in [*files, "LICENSE"]:
                item = archive.getmember("package/" + member)
                if not item.isfile() or item.size > 4 << 20:
                    raise ValueError("Expected a small regular file")
                filename = f"{name}-LICENSE" if member == "LICENSE" else Path(member).name
                (ASSETS / filename).write_bytes(archive.extractfile(item).read())
    subprocess.run([sys.executable, "-B", ROOT / "mac/letters.py"], check=True)
    (ASSETS / "ready").write_text("1\n")


if __name__ == "__main__":
    prepare()
