"""Download pinned public artifacts into a staging directory."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fetch(url, digest, target):
    if target.exists():
        if sha256(target) == digest:
            return target
        raise ValueError(f"Unexpected contents in {target}. Move this file aside and retry.")
    print(f"Downloading {target.name}", flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        partial = Path(folder) / "download"
        if shutil.which("curl"):
            subprocess.run(["curl", "-fsSL", "--retry", "3", "--connect-timeout", "20",
                            "--max-time", "600", "-o", str(partial), url], check=True)
        else:
            with urllib.request.urlopen(url, timeout=90) as response, partial.open("wb") as out:
                shutil.copyfileobj(response, out)
        if sha256(partial) != digest:
            raise ValueError(f"SHA-256 mismatch for {target.name}")
        partial.replace(target)
    return target
