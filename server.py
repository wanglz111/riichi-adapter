"""Local four-player inference for Akagi and MahjongCopilot."""
import argparse
import hmac
import json
import logging
import multiprocessing
import os
import platform
import secrets
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic

from catalog import discover, register_plugin
from weights import DOWNLOADS, install
from mjapi import BadRequest, Session
from policies import LABELS, action_index, load_model

MAX_BYTES = 512 * 1024
IDLE_SECONDS = 300
LOG_FORMAT = "%(asctime)s %(message)s"


def parse_hand(body):
    if not isinstance(body, dict):
        raise BadRequest("expected a JSON object")
    seat, events = body.get("player_id"), body.get("events")
    if type(seat) is not int or not 0 <= seat <= 3:
        raise BadRequest("invalid player_id")
    if not isinstance(events, list) or not 2 <= len(events) <= 512:
        raise BadRequest("expected 2 to 512 events")
    if not all(isinstance(e, dict) and isinstance(e.get("type"), str) for e in events):
        raise BadRequest("invalid MJAI event")
    game, hand = events[:2]
    if game["type"] != "start_game" or hand["type"] != "start_kyoku":
        raise BadRequest("expected start_game followed by start_kyoku")
    if any(e["type"] in {"start_game", "start_kyoku", "end_game", "end_kyoku", "kita"} for e in events[2:]):
        raise BadRequest("expected a single four-player hand")
    if not all(isinstance(hand.get(k), list) and len(hand[k]) == 4 for k in ("scores", "tehais")):
        raise BadRequest("expected four players")
    if not all(isinstance(tiles, list) and len(tiles) == 13 for tiles in hand["tehais"]):
        raise BadRequest("expected four initial hands")
    if game.get("num_players", 4) != 4 or not isinstance(game.get("names", []), list):
        raise BadRequest("invalid four-player game")
    if "names" in game and len(game["names"]) != 4:
        raise BadRequest("expected four player names")
    if hand["scores"][3] == 0 and game.get("names", [""] * 4)[3] == "":
        raise BadRequest("only four-player models are available")
    game["id"] = seat
    return seat, events


@cache
def policy(model):
    # Each worker serves one model. Process exit also frees native model memory.
    return load_model(model)


def infer(model, spec, seat, events):
    from libriichi.state import PlayerState

    hand = events[1]
    state = PlayerState(seat)
    try:
        for event in events:
            choices = state.update(json.dumps(event))
    except RuntimeError as exc:
        raise BadRequest("invalid MJAI hand") from exc
    if "?" in hand["tehais"][seat]:
        raise BadRequest("missing player's hand")
    if not choices.can_act:
        return {"model": model, "reaction": None, "candidates": []}
    reply, candidates = policy(spec)(seat, events)
    state.validate_reaction(json.dumps(reply))
    _, mask = state.encode_obs(4, False)
    index = action_index(reply)
    if not mask[index]:
        raise ValueError(f"{model} returned a masked action")
    if candidates and candidates[0]["action"] != LABELS[index]:
        raise ValueError(f"{model} candidate and reaction disagree")
    return {"model": model, "reaction": reply, "candidates": candidates[:8]}


class Server(ThreadingHTTPServer):
    def __init__(self, address, key, models, worker_context=None):
        self.auth = ("Bearer " + key).encode()
        self.models = models
        self.worker_context = worker_context or multiprocessing.get_context("spawn")
        self.sessions = {}
        self.sessions_lock = threading.Lock()
        self.worker = None
        self.model = None
        self.last_used = 0
        self.busy = threading.Lock()
        super().__init__(address, Handler)

    def unload(self):
        if self.worker is not None:
            self.worker.shutdown()
            logging.info("Released %s", self.model)
            self.worker = None
            self.model = None

    def service_actions(self):
        with self.sessions_lock:
            expired = [token for token, session in self.sessions.items()
                       if monotonic() - session.touched > 3600]
            for token in expired:
                del self.sessions[token]
        if self.busy.acquire(blocking=False):
            try:
                if monotonic() - self.last_used >= IDLE_SECONDS:
                    self.unload()
            finally:
                self.busy.release()

    def react(self, body):
        seat, events = parse_hand(body)
        model = body.get("model", next(iter(self.models)))
        if not isinstance(model, str) or model not in self.models:
            raise BadRequest("unknown model")
        start = monotonic()
        if not self.busy.acquire(timeout=1.5):
            raise TimeoutError("inference queue full")
        try:
            if self.model != model:
                self.unload()
                logging.info("Starting %s", model)
                self.worker = ProcessPoolExecutor(max_workers=1, mp_context=self.worker_context)
                self.model = model
            response = self.worker.submit(infer, model, self.models[model], seat, events).result()
        except BrokenProcessPool:
            self.unload()
            raise
        finally:
            self.last_used = monotonic()
            self.busy.release()
        logging.info("%s %d events %.1f ms", model, len(events), (monotonic() - start) * 1000)
        return response


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, fmt, *args):
        pass  # Do not log raw request URLs, keys or hands.

    def send_json(self, status, body):
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        provided = self.headers.get("Authorization", "").encode()
        if hmac.compare_digest(self.server.auth, provided):
            return True
        self.send_json(401, {"error": "invalid key"})
        return False

    def do_GET(self):
        if self.path == "/healthz":
            self.send_json(200, {"status": "ok", "workers_alive": True,
                                 "queue_depth": int(self.server.busy.locked())})
        elif self.path.startswith("/mjai/"):
            self.dispatch(None)
        elif self.authorized():
            if self.path == "/v3/models":
                self.send_json(200, {"models": [
                    {"id": name, "game": "4p", "desc": model.desc}
                    for name, model in self.server.models.items()
                ]})
            elif self.path == "/v3/key":
                self.send_json(200, {"plan": "local", "topk": 8})
            else:
                self.send_json(404, {"error": "unknown route"})

    def do_POST(self):
        length = self.headers.get("Content-Length", "0")
        if not length.isascii() or not length.isdecimal() or len(length) > 6 or int(length) > MAX_BYTES:
            self.send_json(400, {"error": "invalid body length"})
            return
        try:
            body = json.loads(self.rfile.read(int(length))) if int(length) else None
        except (ValueError, RecursionError):
            self.send_json(400, {"error": "invalid JSON"})
            return
        self.dispatch(body)

    def dispatch(self, body):
        try:
            if self.path == "/v3/react":
                if not self.authorized():
                    return
                response = self.server.react(body)
            elif self.path == "/user/login":
                secret = body.get("secret") if isinstance(body, dict) else None
                if not isinstance(secret, str) or not hmac.compare_digest(
                        ("Bearer " + secret).encode(), self.server.auth):
                    self.send_json(401, {"error": "invalid secret"})
                    return
                token = secrets.token_hex(16)
                with self.server.sessions_lock:
                    if len(self.server.sessions) >= 64:
                        raise TimeoutError("too many sessions")
                    self.server.sessions["Bearer " + token] = Session()
                response = {"id": token}
            else:
                auth = self.headers.get("Authorization")
                with self.server.sessions_lock:
                    session = self.server.sessions.get(auth)
                    if session:
                        session.touched = monotonic()
                        if self.path == "/user/logout":
                            del self.server.sessions[auth]
                if session is None:
                    self.send_json(401, {"error": "login with the service key as MJAPI secret"})
                    return
                with session.lock:
                    response = self.mjapi(session, body)
        except BadRequest as exc:
            self.send_json(400, {"error": str(exc)})
        except TimeoutError:
            self.send_json(503, {"error": "service busy"})
        except Exception:
            logging.exception("Inference failed")
            self.send_json(500, {"error": "inference failed"})
        else:
            self.send_json(200, response)

    def mjapi(self, session, body):
        route = self.command, self.path
        if route == ("GET", "/mjai/list"):
            return {"models": list(self.server.models)}
        if route == ("GET", "/mjai/usage"):
            return {"used": session.used}
        if route == ("POST", "/mjai/start"):
            session.start(body, self.server.models)
        elif route == ("POST", "/mjai/act"):
            return session.advance([body], self.server.react)
        elif route == ("POST", "/mjai/batch"):
            return session.advance(body, self.server.react)
        elif route in {("POST", "/mjai/stop"), ("POST", "/user/logout")}:
            session.model = None
        else:
            raise BadRequest("unknown endpoint")
        return {}


def scan_models(folder):
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    return discover(folder) if folder.is_dir() else {}


def main():
    parser = argparse.ArgumentParser(description="Four-player MJAI adapter")
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--plugin", help="trusted Python module providing MODELS and load(name)")
    parser.add_argument("--preload-torch", action="store_true",
                        help="share the PyTorch runtime across fresh CPU workers on Linux")
    parser.add_argument("--default-model", help="model ID to use when a request omits the model")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--key-file", type=Path, default=Path("api-key"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--download", choices=[*DOWNLOADS, "epsilon"], nargs="+", default=[],
                        help="install selected upstream weights before starting")
    args = parser.parse_args()
    if args.preload_torch and sys.platform != "linux":
        parser.error("--preload-torch requires Linux")
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    runtime = Path(__file__).resolve().parent / "runtime"
    if not runtime.is_dir():
        parser.error("missing native runtime; use the launcher or build_runtime.py")
    sys.path.insert(0, str(runtime))
    library = {"Windows": "mikiri_c.dll", "Linux": "libmikiri_c.so",
               "Darwin": "libmikiri_c.dylib"}[platform.system()]
    os.environ["MIKIRI_LIB"] = str(runtime / library)
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")
    if args.download or (not args.check and not args.plugin):
        install(args.models, args.download)
    if not args.models.is_dir() and (not args.plugin or args.models.exists()):
        parser.error("missing models directory")
    context = None
    if args.preload_torch:
        # Keep only the CPU runtime in a dedicated, single-threaded fork server.
        # Scan in a disposable child so the HTTP process never imports torch.
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        context = multiprocessing.get_context("forkserver")
        context.set_forkserver_preload(["torch"])
        with ProcessPoolExecutor(max_workers=1, mp_context=context) as scanner:
            models = scanner.submit(scan_models, args.models.absolute()).result()
    else:
        models = scan_models(args.models.absolute())
    if args.plugin:
        register_plugin(models, args.plugin)
    if args.default_model is not None:
        if args.default_model not in models:
            parser.error(f"unknown default model: {args.default_model}")
        models = {args.default_model: models[args.default_model], **models}
    if not models:
        parser.error("no supported models with installed runtimes")
    if args.check:
        return
    args.key_file.parent.mkdir(parents=True, exist_ok=True)
    if not args.key_file.exists():
        with os.fdopen(os.open(args.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as key:
            key.write(secrets.token_hex(16))
    key = args.key_file.read_text().strip()
    if len(key) != 32 or not key.isascii() or not key.isalnum():
        parser.error("expected a 32-character ASCII alphanumeric API key")
    logging.info("Client key file: %s", args.key_file.absolute())
    with Server((args.host, args.port), key, models, context) as server:
        logging.info("Serving %d models at %s", len(models), server.server_address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.unload()


if __name__ == "__main__":
    main()
