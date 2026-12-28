"""Build a deterministic, source-only trial Lambda archive from the repository root."""
from hashlib import sha256
from pathlib import Path
from sys import argv
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

FILES = ("correlate/__init__.py", "correlate/scope.py", "correlate/store.py",
         "correlate/investigate.py", "perceive/observations.py", "ops/publisher_lab/controller.py")


def package(path):
    with ZipFile(path, "x") as archive:
        for src in FILES:
            entry = ZipInfo("controller.py" if src.endswith("/controller.py") else src)
            entry.external_attr = 0o100644 << 16
            data = Path(src).read_bytes()
            compile(data, src, "exec")
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    return "releases/consumer-" + sha256(Path(path).read_bytes()).hexdigest() + ".zip"


if __name__ == "__main__":
    print(package(argv[1]))
