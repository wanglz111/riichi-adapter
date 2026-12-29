"""Four-player MJAI adapters. Import each runtime only in its model worker."""
import ctypes
from importlib import import_module
import json
import os

from catalog import PluginModel

TILES = [f'{n}{s}' for s in 'mps' for n in range(1, 10)] + list('ESWNPFC')
INDEX = {t: i for i, t in enumerate(TILES)} | {'5mr': 34, '5pr': 35, '5sr': 36}
NAMES = {v: k for k, v in INDEX.items()}
PASS = 45


def plain(tile):
    return tile[:-1] if tile.endswith('r') else tile


def action_index(event):
    """libriichi's 46-way action index of an MJAI reaction (0-36 discards, 37 riichi, 38-40 chi, 41 pon,
    42 any kan, 43 hora, 44 ryukyoku, 45 pass)."""
    kind = event.get('type')
    if kind == 'dahai':
        return INDEX[event['pai']]
    if kind == 'chi':
        tile = INDEX[plain(event['pai'])]
        low, high = sorted(INDEX[plain(t)] for t in event['consumed'])
        return 38 if tile < low else 39 if tile < high else 40
    return {'reach': 37, 'pon': 41, 'daiminkan': 42, 'ankan': 42, 'kakan': 42, 'hora': 43,
            'ryukyoku': 44, 'none': PASS}[kind]


class MikiriLibrary:
    """Mikiri's C ABI (src/mikiri/riichi/session_c_api.h at tag v2613): load once, one session per seat."""

    def __init__(self, model, *, bot, lib):
        self.bot = bot.encode()
        self.lib = ctypes.CDLL(lib)  # CDLL: calls release the GIL
        vp = ctypes.c_void_p
        f = self.lib
        f.mikiri_last_error.restype = ctypes.c_char_p
        f.mikiri_model_load_file.argtypes = [ctypes.c_char_p]
        f.mikiri_model_load_file.restype = vp
        f.mikiri_session_create_v2.argtypes = [vp, ctypes.c_int32, ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32]
        f.mikiri_session_create_v2.restype = vp
        f.mikiri_session_feed_json.argtypes = [vp, ctypes.c_char_p, ctypes.c_int32]
        f.mikiri_session_feed_json.restype = ctypes.c_char_p  # thread-local; copied to bytes in this thread
        f.mikiri_session_destroy.argtypes = [vp]
        f.mikiri_session_destroy.restype = None
        self.model = f.mikiri_model_load_file(str(model).encode())
        if not self.model:
            raise RuntimeError(f'mikiri: cannot load {model}: {self.error()}')

    def error(self):
        return (self.lib.mikiri_last_error() or b'').decode()

    def close(self, session):
        self.lib.mikiri_session_destroy(session)


LABELS = [f"dahai:{NAMES[i]}" for i in range(37)] + [
    "reach", "chi_low", "chi_mid", "chi_high", "pon", "kan", "hora", "ryukyoku", "none"
]


def score_candidates(meta):
    import torch

    # libriichi packs scores only for set mask bits, in ascending action order.
    if "q_values" not in meta:
        return []
    labels = [label for i, label in enumerate(LABELS) if meta["mask_bits"] & (1 << i)]
    probs = torch.tensor(meta["q_values"]).softmax(0).tolist()
    ranked = sorted(zip(labels, probs, strict=True), key=lambda pair: -pair[1])
    return [{"action": name, "prob": prob} for name, prob in ranked[:8]]


def mortal_engine(path):
    import torch
    from mortal.engine import MortalEngine
    from mortal.model import Brain, DQN

    state = torch.load(path, map_location='cpu', weights_only=True)
    version = state.get('config', {}).get('control', {}).get('version', 4)
    channels = state['mortal']['encoder.net.0.weight'].shape[0]
    blocks = len({k.split('.')[2] for k in state['mortal'] if k.startswith('encoder.net.') and '.res_unit.' in k})
    brain, dqn = Brain(conv_channels=channels, num_blocks=blocks, version=version), DQN(version=version)
    brain.load_state_dict(state['mortal'])
    dqn.load_state_dict(state['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=version,
                        device=torch.device("cpu"), enable_quick_eval=False)


def load_model(model):
    if isinstance(model, PluginModel):
        return import_module(model.module).load(model.name)
    if model.backend == "pxr":
        import pxr_adapter
        return pxr_adapter.load(model.path)
    if model.backend == "epsilon":
        import epsilon_adapter
        return epsilon_adapter.load(model.path)
    if model.backend.startswith("miai-"):
        return load_miai(model.path, model.backend[-1])
    if model.backend == "mortal":
        from libriichi.mjai import Bot
        engine = mortal_engine(model.path)
    else:
        raise ValueError("unsupported model")

    def react(seat, events):
        bot = Bot(engine, seat)
        for i, event in enumerate(events):
            result = bot.react(json.dumps(event), can_act=i == len(events) - 1)
        reply = json.loads(result) if result else {"type": "none"}
        return reply, score_candidates(reply.pop("meta", {}))

    return react


def load_miai(path, style):
    runtime = MikiriLibrary(path, bot=style, lib=os.environ["MIKIRI_LIB"])
    lib = runtime.lib
    if lib.mikiri_load_bots() != 0:
        raise RuntimeError(runtime.error())

    def feed(session, events):
        raw = lib.mikiri_session_feed_json(session, json.dumps(events).encode(), 0)
        if not raw:
            raise RuntimeError(runtime.error())
        return json.loads(raw)

    session = None
    prefix = []
    step = None

    def react(seat, events):
        # One cache per model. start_game includes the seat and start_kyoku the
        # private hand. Rebuild on rewind, a changed event or a different player.
        nonlocal session, prefix, step
        if session and events[:len(prefix)] != prefix:
            runtime.close(session)
            session = None
        if not session:
            session = lib.mikiri_session_create_v2(runtime.model, seat, 0, runtime.bot, 8)
            if not session:
                raise RuntimeError(runtime.error())
            prefix = []
        delta = events[len(prefix):]
        try:
            # The cached riichi discard is released on a separate echo of our reach.
            last = events[-1]
            if len(delta) > 1 and last["type"] == "reach" and last["actor"] == seat:
                feed(session, delta[:-1])
                delta = [last]
            if delta:
                step = feed(session, delta)
                prefix = list(events)
        except Exception:
            runtime.close(session)
            session = None
            raise
        candidates = []
        for item in step["top_k"]:
            move = item["mjai"]
            label = "reach" if move["type"] == "reach_dahai" else LABELS[action_index(move)]
            candidates.append({"action": label, "prob": item["prob"]})
        return step["reply"] or {"type": "none"}, candidates

    return react
