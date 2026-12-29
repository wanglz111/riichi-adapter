"""Exercise both client protocols through a running server, using a synthetic hand."""
import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request

HAND = "1m 2m 3m 5m 7m 8m 1p 3p 6p 4s 7s E N".split()
EVENTS = [
    {"type": "start_game", "id": 0, "names": ["A", "B", "C", "D"]},
    {"type": "start_kyoku", "bakaze": "E", "kyoku": 1, "honba": 0, "kyotaku": 0,
     "oya": 0, "scores": [25000] * 4, "dora_marker": "9s",
     "tehais": [HAND, *[["?"] * 13 for _ in range(3)]]},
    {"type": "tsumo", "actor": 0, "pai": "8p"},
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--key-file", type=Path, default=Path("api-key"))
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    key = args.key_file.read_text().strip()

    def request(path, body=None, token=key, expected=200):
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(args.url + path, data=data, headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=45)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            result = json.load(response)
            assert response.status == expected, (path, response.status, result)
            return result

    request("/v3/key", token="invalid", expected=401)
    request("/user/login", {"secret": "invalid"}, expected=401)
    assert request("/healthz")["status"] == "ok"
    assert request("/v3/key")["topk"] == 8
    models = [entry["id"] for entry in request("/v3/models")["models"]]
    assert models
    if args.all:
        assert set(models) == {"miai-2613-c", "miai-2613-h", "mortal-582500",
                               "pxr-v1.2", "epsilon-prism-v760"}, models
    token = request("/user/login", {"name": "test", "secret": key})["id"]
    assert request("/mjai/list", token=token)["models"] == models
    for model in models:
        result = request("/v3/react", {"player_id": 0, "model": model, "events": EVENTS})
        move = result["reaction"]
        assert result["model"] == model
        assert move["type"] == "dahai" and move["pai"] in HAND + ["8p"]
        request("/mjai/start", {"id": 0, "bound": 256, "model": model}, token)
        batch = [{"seq": i, "data": event} for i, event in enumerate(EVENTS[:2])]
        assert request("/mjai/batch", batch, token)["act"] is None
        request("/mjai/act", {"seq": 3, "data": EVENTS[-1]}, token, 400)
        last = {"seq": 2, "data": EVENTS[-1]}
        action = request("/mjai/act", last, token)["act"]
        assert action["type"] == "dahai" and action["pai"] == move["pai"]
        assert request("/mjai/act", last, token)["act"] == action
        request("/mjai/stop", {}, token)
        print(model, "passed Akagi and MJAPI", flush=True)
    assert request("/mjai/usage", token=token)["used"] == len(models)
    request("/user/logout", {}, token)
    request("/mjai/list", token=token, expected=401)


if __name__ == "__main__":
    main()
