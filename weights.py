"""Opt-in model downloads from upstream publishers."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from fetch import fetch, sha256

MIKIRI = "https://github.com/nanomena/mikiri/releases/download/v2613/"
EPSILON = "https://github.com/KoutaChan/Epsilon/releases/download/epsilon-prism-v760/"
PXR_12 = "4a1245db306cc0b650e9608cbb4c304ef03dde72ecaa6dfb708b65a0fb747924"
DOWNLOADS = {
    "miai": ("miai-2613-c.safetensors", MIKIRI + "riichi-4p-2613.safetensors",
             "18fcb4e40aab77cb4d652614c27719f87ad446c97b5a6a218fa3cb1c30ef6a69"),
    "miai-h": ("miai-2613-h.safetensors", MIKIRI + "riichi-4p-H-2613.safetensors",
               "cc3edb79e24d804e14a33300029aba920b00d701b7e6d000c56cbc04f65d90d1"),
    "mortal": ("mortal-582500.pth", "https://huggingface.co/Yuchen1457/mortal-582500/"
               "resolve/7386c9f5c751a3ea75efea99737cef5a5ef950f1/mortal_582500.pth",
               "738e0d6e3c0ce9671629554ad39abd147d2ffbac676e80b194c83f2acc0fea20"),
    "pxr": ("pxr-v1.2.pt", "https://github.com/ShintaroMinami/pxr-mahjong/releases/"
            "download/models/pxr_7M_v1.2.pt", PXR_12),
}


def epsilon(folder):
    weights = folder / "epsilon-prism-v760.safetensors"
    meta = weights.with_suffix(".json")
    if weights.exists() and meta.exists():
        info = json.loads(meta.read_text(encoding="utf-8"))
        if sha256(weights) != info["safetensors"]["sha256"]:
            raise ValueError("Epsilon sidecar does not match weights")
        return
    if weights.exists() or meta.exists():
        raise ValueError("Move the incomplete Epsilon pair aside before installing")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp)
        archive = fetch(EPSILON + "epsilon-prism-v760.zip",
                        "d1c269fbbd4153ec4840fe3950cbd62fd14874bbdd263ebd377c7ae38cc48239",
                        stage / "epsilon.zip")
        jar = "epsilon-prism-1.0-SNAPSHOT-all.jar"
        fetch(EPSILON + jar, "d2e67af6946631890db3b088feb48cc5bf85f0ca8d29c1f680cdb6986893a34b",
              stage / jar)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(stage)
        converter = Path(__file__).resolve().parent / "runtime/convert_weights.py"
        subprocess.run([sys.executable, str(converter), "--model-dir", "epsilon-prism-v760",
                        "--jar", jar, "--out-dir", "."], cwd=stage, check=True)
        (stage / meta.name).rename(meta)
        try:
            (stage / weights.name).rename(weights)
        except OSError:
            meta.unlink()
            raise


def install(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    empty = not any(p.suffix in {".safetensors", ".pt", ".pth"} for p in folder.iterdir())
    if not names and empty:
        print("Installing the default Miai Mahjong by nanomena model (https://riichi.miai.moe/)")
        names = ["miai"]
    for name in names:
        if name == "epsilon":
            epsilon(folder)
            continue
        if name.startswith("miai"):
            fetch(MIKIRI + "MODEL-LICENSE.txt",
                  "b11e4bdff0567412fb02aa0825bf3b4ffed9e3bde3f2703544c394a20b8e2f3b",
                  folder / "MIAI-MODEL-LICENSE.txt")
        file, url, digest = DOWNLOADS[name]
        fetch(url, digest, folder / file)
