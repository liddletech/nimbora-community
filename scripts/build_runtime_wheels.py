"""Build image-only wheel variants from hash-verified upstream releases."""

import subprocess
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

OUTPUT = Path("/wheels")


def replace(path: Path, old: str, new: str) -> None:
    data = path.read_text()
    if old not in data:
        raise ValueError(f"Unexpected upstream content in {path}: missing {old}")
    path.write_text(data.replace(old, new))


def refresh_pkg_resources(vendor: Path) -> None:
    # Follow pip's vendoring layout. Use its bundled dependencies rather than
    # adding setuptools' vendor directory to sys.path.
    with ZipFile(next(Path.cwd().glob("setuptools-*.whl"))) as wheel:
        source = wheel.read("pkg_resources/__init__.py").decode()
    start = source.index("sys.path.extend(((vendor_path")
    end = source.index("# capture these", start)
    source = source[:start] + source[end:]
    source = source.replace("import packaging.", "import pip._vendor.packaging.")
    source = source.replace(
        "import pip._vendor.packaging.markers",
        "from pip._vendor import packaging\nimport pip._vendor.packaging.markers",
    )
    source = source.replace(
        "from jaraco.text import", "from pip._internal.utils._jaraco_text import"
    )
    source = source.replace("from platformdirs import", "from pip._vendor.platformdirs import")
    (vendor / "pkg_resources/__init__.py").write_text(source)
    for name in ("vendor.txt", "bom.cdx.json"):
        replace(vendor / name, "70.3.0", "78.1.1")


def rebuild(wheel: Path) -> None:
    name, version, *_ = wheel.name.split("-")
    root = Path(f"{name}-{version}")
    subprocess.run(["wheel", "unpack", str(wheel)], check=True)
    info = root / f"{root}.dist-info"
    metadata = info / "METADATA"
    if name == "awscli":
        replace(
            metadata, "Requires-Dist: docutils (<=0.19,>=0.18.1)", "Requires-Dist: docutils==0.23.2"
        )
    else:
        refresh_pkg_resources(root / "pip/_vendor")
    # Keep downstream builds distinguishable and let wheel regenerate RECORD.
    local = f"{root}+nimbora.1"
    replace(metadata, f"\nVersion: {version}\n", f"\nVersion: {version}+nimbora.1\n")
    for suffix in ("dist-info", "data"):
        directory = root / f"{root}.{suffix}"
        if directory.exists():
            directory.rename(root / f"{local}.{suffix}")
    subprocess.run(["wheel", "pack", str(root), "-d", str(OUTPUT)], check=True)


if __name__ == "__main__":
    OUTPUT.mkdir()
    for pattern in ("awscli-*.whl", "pip-*.whl"):
        for path in Path.cwd().glob(pattern):
            rebuild(path)
    docutils = next(Path.cwd().glob("docutils-*.whl"))
    copyfile(docutils, OUTPUT / docutils.name)
