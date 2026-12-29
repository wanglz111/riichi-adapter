"""Identify local model families without executing checkpoint code."""
from dataclasses import dataclass
import hashlib
from importlib import import_module
from importlib.util import find_spec
import json
import logging
import os
from pathlib import Path

from weights import PXR_12


@dataclass(frozen=True)
class Model:
    path: Path
    backend: str
    desc: str


@dataclass(frozen=True)
class PluginModel:
    module: str
    name: str
    desc: str


def register_plugin(models, module):
    plugin = import_module(module)
    entries = getattr(plugin, "MODELS", None)
    if not isinstance(entries, dict) or not callable(getattr(plugin, "load", None)):
        raise ValueError(f"{module} must provide MODELS and load(name)")
    for name, desc in entries.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(desc, str):
            raise ValueError(f"invalid model entry in {module}")
        if name in models:
            raise ValueError(f"duplicate model id: {name}")
        models[name] = PluginModel(module, name, desc)


def detect(path):
    if path.suffix == ".safetensors":
        with path.open("rb") as data:
            size = int.from_bytes(data.read(8), "little")
            if not 2 <= size <= min(8 * 1024**2, path.stat().st_size - 8):
                raise ValueError("bad safetensors header length")
            header = json.loads(data.read(size))
        meta = header.get("__metadata__", {})
        if "mikiri" in meta:
            spec = json.loads(meta["mikiri"])
            if spec["game"] != "riichi_4p" or spec["riichi"]["players"] != 4:
                raise ValueError("only four-player Miai is supported")
            release = spec["release"]
            styles = {"Miai-4p-2613": "C", "Miai-4p-H-2613": "H"}
            if release not in styles:
                raise ValueError(f"unsupported Mikiri release {release}")
            return Model(path, "miai-" + styles[release], release)
        if (meta.get("policyVersion") == "760"
                and meta.get("format", "").startswith("epsilon-prism-v2")
                and "01stateEmbedding_projectE" in header):
            return Model(path, "epsilon", "Epsilon-Prism v760")
        raise ValueError("unknown safetensors model")

    import torch
    state = torch.load(path, map_location="meta", weights_only=True)
    if not isinstance(state, dict):
        raise ValueError("expected a checkpoint dictionary")
    if "encoder.net.0.weight" in state.get("mortal", {}) and "current_dqn" in state:
        version = state.get("config", {}).get("control", {}).get("version", 4)
        if version == 4 and state["mortal"]["encoder.net.0.weight"].shape[1] == 1012:
            return Model(path, "mortal", "Mortal v4")
    if {"rd.k_null", "rd.v_null"} <= state.get("model", {}).keys():
        with path.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() == PXR_12:
                return Model(path, "pxr", "PXR 7M v1.2")
        raise ValueError("unverified PXR checkpoint")
    raise ValueError("unknown checkpoint structure")


def check_runtime(model):
    modules = {
        "mortal": ["torch", "mortal.model", "mortal.engine"],
        "pxr": ["torch", "riichienv", "pxr_mahjong"],
        "epsilon": ["torch", "safetensors", "epsilon_rs"],
    }
    if model.backend.startswith("miai-"):
        if not Path(os.environ.get("MIKIRI_LIB", "")).is_file():
            raise ValueError("set MIKIRI_LIB to the Mikiri v2613 library")
    if model.backend == "epsilon":
        info = json.loads(model.path.with_suffix(".json").read_text(encoding="utf-8"))
        with model.path.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != info["safetensors"]["sha256"]:
                raise ValueError("Epsilon metadata and weights do not match")
    for module in ["libriichi", *modules.get(model.backend, [])]:
        if find_spec(module) is None:
            raise ImportError(f"missing {module}")


def discover(folder):
    import pickle

    models = {}
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix not in {".safetensors", ".pth", ".pt"}:
            continue
        try:
            model = detect(path)
            logging.info("%s detected as %s", path.name, model.desc)
            check_runtime(model)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, ImportError,
                RuntimeError, OSError, EOFError, pickle.UnpicklingError) as exc:
            logging.warning("Skipping %s: %.180s", path.name, exc)
            continue
        if path.stem in models:
            raise ValueError(f"duplicate model id: {path.stem}")
        models[path.stem] = model
    return models
