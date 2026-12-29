"""Create a native release using only the allowlisted public files and built runtime."""
import importlib.metadata
from pathlib import Path
import shutil
import sys
import tempfile

name = "riichi-adapter-" + sys.argv[1]
windows = sys.platform == "win32"
out = Path("dist")
out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as work:
    package = Path(work) / name
    package.mkdir()
    files = ["server.py", "build_runtime.py", "catalog.py", "mjapi.py", "policies.py",
             "epsilon_adapter.py", "pxr_adapter.py", "weights.py", "fetch.py",
             "requirements.txt", "README.md", "README.zh-CN.md", "LICENSE", "NOTICE.md",
             "start.cmd" if windows else "start.sh"]
    for file in files:
        shutil.copy2(file, package / file)
    if sys.platform == "darwin":
        shutil.copy2("start.sh", package / "Start.command")
    for folder in ["runtime", "tests"]:
        shutil.copytree(folder, package / folder, ignore=shutil.ignore_patterns("__pycache__"))
    uv = importlib.metadata.distribution("uv")
    shutil.copy2(shutil.which("uv"), package / ("uv.exe" if windows else "uv"))
    notices = [f for f in uv.files if f.name.startswith("LICENSE")]
    if not notices:
        raise RuntimeError("uv license missing")
    for file in notices:
        shutil.copy2(uv.locate_file(file), package / ("uv-" + file.name))
    archive = shutil.make_archive(str(out / name), "zip" if windows else "gztar", work, name)
    print(archive)
