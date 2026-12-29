"""Build the four CPU backends using public sources. Requires CPython 3.12."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

from fetch import fetch

MORTAL = ("Equim-chan/Mortal", "0cff2b52982be5b1163aa9a62fb01f03ce91e0d2",
          "225cfdcec1c041d2a31fa619c7f36e1f1ff691f4c87783761724013082dbb070")
MIKIRI = ("nanomena/mikiri", "5437f90729039208f87f6202024e7c02d82fdf59",
          "aa632bc51e4f83d98ae4b83ad5b728ac3bbb515da0d40e5ea29055ffd050b9a2")
AGENTS = ("Sevoii/MahjongAgents", "ececdf7e776df2e53ac9e61ea766def5637026ae",
          "cf8c43bbac3f292494fd098684314724ee9511fa7190ced1aae8455002162f00")
PXR = ("ShintaroMinami/pxr-mahjong", "v1.0.1",
       "112c150759af648cd88da81f2d19c853b5923dace3a26756baecc7a49ffa73fe")
SYSTEM = platform.system()
RUST_EXT = {"Darwin": ".dylib", "Windows": ".dll", "Linux": ".so"}[SYSTEM]
PY_EXT = ".pyd" if SYSTEM == "Windows" else ".so"
PREFIX = "" if SYSTEM == "Windows" else "lib"


def source(pin, build):
    repo, rev, digest = pin
    name = repo.split("/")[-1]
    archive = fetch(f"https://codeload.github.com/{repo}/zip/{rev}", digest, build / (name + ".zip"))
    with zipfile.ZipFile(archive) as z:
        z.extractall(build)
        return build / z.namelist()[0]


def extension(folder, name, dest, *args):
    env = dict(os.environ, PYO3_PYTHON=sys.executable, RUSTUP_TOOLCHAIN="stable")
    if SYSTEM == "Darwin":
        env["RUSTFLAGS"] = "-C link-arg=-undefined -C link-arg=dynamic_lookup"
    subprocess.run(["cargo", "build", "--lib", "--release", "--locked", "--quiet",
                    "--target-dir", str(folder / "target"), *args], cwd=folder, env=env, check=True)
    binary = folder / "target/release" / (PREFIX + name + RUST_EXT)
    module = "libriichi" if name == "riichi" else name
    shutil.copyfile(binary, dest / (module + PY_EXT))


def build_mortal(build, out):
    root = source(MORTAL, build)
    extension(root / "libriichi", "riichi", out)
    (out / "mortal").mkdir()
    for name in ["engine.py", "model.py"]:
        shutil.copyfile(root / "mortal" / name, out / "mortal" / name)
    shutil.copyfile(root / "LICENSE", out / "mortal/LICENSE")


def build_mikiri(build, out):
    root = source(MIKIRI, build)
    subprocess.run(["cmake", "-S", ".", "-B", "build", "-DCMAKE_BUILD_TYPE=Release",
                    "-DMIKIRI_BUILD_CLI=OFF"], cwd=root, check=True)
    subprocess.run(["cmake", "--build", "build", "--config", "Release", "--target",
                    "mikiri_c", "--parallel", "3"], cwd=root, check=True)
    library = next((root / "build").rglob(PREFIX + "mikiri_c" + RUST_EXT))
    shutil.copyfile(library, out / library.name)
    shutil.copyfile(root / "mikiri.json", out / "mikiri.json")
    shutil.copyfile(root / "LICENSE", out / "MIKIRI-LICENSE")


def build_epsilon(build, out):
    root = source(AGENTS, build) / "agents/epsilon_prism"
    table = "epsilon-common/src/main/resources/calculate/hand-shape-v4.bin"
    fetch("https://raw.githubusercontent.com/KoutaChan/Epsilon/epsilon-prism-v760/" + table,
          "a59b5d4a5e87d60da8f8ed113f28eba4bb04430446d5abb0226235b88aa5d84c",
          root / "vendor/epsilon-v760-src" / table)
    subprocess.run([sys.executable, "scripts/extract_decomposition_table.py"], cwd=root, check=True)
    extension(root / "epsilon_rs", "epsilon_rs", out, "--features", "extension-module")
    package = root / "src/mjagents_epsilon_prism"
    (out / "epsilon").mkdir()
    for name in ["__init__.py", "service.py", "batch.py", "model.py", "encoded.py", "tables.py", "tables.json"]:
        shutil.copyfile(package / name, out / "epsilon" / name)
    # The upstream Java fallback assumes a deep source tree. Only the Rust backend is packaged.
    service = out / "epsilon/service.py"
    code = service.read_text(encoding="utf-8").replace("ROOT.parents[2]", "ROOT")
    service.write_text(code, encoding="utf-8")
    shutil.copyfile(root / "LICENSE", out / "epsilon/LICENSE")
    shutil.copyfile(root / "scripts/convert_weights.py", out / "convert_weights.py")


def build_pxr(build, out):
    root = source(PXR, build)
    shutil.copytree(root / "src/pxr_mahjong", out / "pxr_mahjong")
    extension(root / "native/pxr_rs", "pxr_rs", out / "pxr_mahjong", "--features", "extension-module")
    shutil.copyfile(root / "LICENSE", out / "pxr_mahjong/LICENSE")


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("Build with CPython 3.12")
    dest = Path("runtime").resolve()
    if dest.exists():
        sys.exit("Move the existing runtime directory aside before rebuilding.")
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        build = Path(work)
        out = build / "runtime"
        out.mkdir()
        for builder in (build_mortal, build_mikiri, build_epsilon, build_pxr):
            print("Building", builder.__name__, flush=True)
            builder(build, out)
        out.rename(dest)


if __name__ == "__main__":
    main()
