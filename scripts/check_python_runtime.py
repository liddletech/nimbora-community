"""Exercise both CLI environments and pip's default and legacy metadata paths offline."""

import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pip._vendor import pkg_resources


def main() -> None:
    aws = Path(sys.executable).with_name("aws")
    subprocess.run([aws, "s3api", "list-buckets", "--generate-cli-skeleton"], check=True)
    if version("docutils") != "0.23.2":
        raise RuntimeError("Expected patched docutils")
    help_text = subprocess.check_output(
        [aws, "s3api", "list-buckets", "help"],
        env={**os.environ, "PAGER": "cat", "AWS_PAGER": "cat"},
    )
    if b"list-buckets" not in help_text:
        raise RuntimeError("CLI manpage rendering failed")
    vendor = Path(pkg_resources.__file__).parents[1]
    if "setuptools==78.1.1" not in (vendor / "vendor.txt").read_text().splitlines():
        raise RuntimeError("Unexpected pip vendor inventory")
    pkg_resources.require("docutils==0.23.2")
    with TemporaryDirectory() as tmp:
        wheel = Path(tmp) / "probe-1-py3-none-any.whl"
        with ZipFile(wheel, "w") as archive:
            archive.writestr("probe.py", "value = 42")
            archive.writestr(
                "probe-1.dist-info/METADATA", "Metadata-Version: 2.1\nName: probe\nVersion: 1\n"
            )
            archive.writestr(
                "probe-1.dist-info/WHEEL",
                "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
            )
            archive.writestr("probe-1.dist-info/RECORD", "probe.py,,\n")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-index", "--target", tmp, str(wheel)],
            check=True,
        )
        subprocess.run(
            [sys.executable, "-c", "import probe; print(probe.value)"], cwd=tmp, check=True
        )


if __name__ == "__main__":
    main()
