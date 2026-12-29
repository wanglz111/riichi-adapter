"""One incremental MJAI stream per MahjongCopilot login."""
import json
import threading
from time import monotonic


class BadRequest(Exception):
    pass


class Session:
    def __init__(self):
        self.lock = threading.Lock()
        self.used = 0
        self.touched = monotonic()
        self.model = None

    def start(self, settings, models):
        if not isinstance(settings, dict):
            raise BadRequest("expected start parameters")
        seat, bound, model = (settings.get(k) for k in ("id", "bound", "model"))
        if type(seat) is not int or not 0 <= seat < 4:
            raise BadRequest("invalid player id")
        if type(bound) is not int or not 2 <= bound <= 65536:
            raise BadRequest("invalid sequence bound")
        if not isinstance(model, str) or model not in models:
            raise BadRequest("unknown model")
        self.seat, self.bound, self.model = seat, bound, model
        self.events = [{"type": "start_game", "id": seat}]
        self.next_seq = 0
        self.previous = None
        self.reply = None

    def advance(self, batch, react):
        if self.model is None:
            raise BadRequest("start a bot first")
        if not isinstance(batch, list) or not 1 <= len(batch) <= 512:
            raise BadRequest("expected a nonempty MJAI batch")
        if batch == self.previous:
            return self.reply
        # Stage the entire batch. A retry after timeout must see the same prefix.
        events = list(self.events)
        seq = self.next_seq
        for item in batch:
            if not isinstance(item, dict) or type(item.get("seq")) is not int or item["seq"] != seq:
                raise BadRequest(f"expected sequence {seq}")
            seq = (seq + 1) % self.bound
            event = item.get("data")
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise BadRequest("invalid MJAI event")
            kind = event["type"]
            if kind == "start_game":
                events = [dict(event, id=self.seat)]
            elif kind in {"end_game", "end_kyoku"}:
                events = events[:1]
            elif kind == "start_kyoku":
                events = [events[0], event]
            elif len(events) == 1:
                raise BadRequest("missing start_kyoku")
            else:
                events.append(event)
        if len(events) > 512 or len(json.dumps(events)) > 512 * 1024:
            raise BadRequest("hand too large")
        action = None
        if len(events) > 2 and events[-1].get("can_act", True):
            result = react({"model": self.model, "player_id": self.seat, "events": events})
            action = result["reaction"]
            if action and result["candidates"]:
                options = []
                for candidate in result["candidates"]:
                    label = candidate["action"].removeprefix("dahai:")
                    if label == "kan":
                        label = "kan_select"
                    options.append([label, candidate["prob"]])
                action = dict(action, meta_options=options)
            self.used += 1
        self.events, self.next_seq = events, seq
        self.previous, self.reply = batch, {"act": action}
        return self.reply
