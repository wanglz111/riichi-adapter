"""Stateless Akagi MJAI inference using pxr-mahjong 1.0.1 and pxr_7M_v1.2."""
import hashlib
import json

import riichienv
import torch
from pxr_mahjong.game.actions import KAN0, RIICHI0, discard_of, env_actions
from pxr_mahjong.play.engine import batch_tensors
from pxr_mahjong.play.player import PxrPlayer

class Policy(PxrPlayer):
    # The official player returns only the selected action. Keep the legal
    # distribution too, including the discard encoded in each reach index.
    def _choose(self, counts):
        x = batch_tensors(self.buf, counts)
        logits = self.run(self.run.stage(x, self.mirror))
        masked = logits.float().masked_fill(~x["legal"].bool(), -torch.inf)
        self.probs = masked[0].softmax(0)
        return masked.argmax(1).numpy()


def reaction(action, obs, last):
    reply = json.loads(action.to_mjai())
    kind = reply["type"]
    if kind in ("none", "pass"):
        return {"type": "none"}
    reply["actor"] = obs.player_id
    if kind == "dahai":
        reply["tsumogiri"] = obs.drawn_tile is not None and action.tile == obs.drawn_tile
    elif kind in ("chi", "pon", "daiminkan", "hora"):
        reply.update(target=last["actor"], pai=last["pai"])
    return reply


def action_label(action):
    event = json.loads(action.to_mjai())
    label = event["type"]
    if label == "dahai":
        return label + ":" + event["pai"]
    if label in ("ankan", "kakan", "daiminkan"):
        return "kan"
    if label == "chi":
        position = sum(tile // 4 < action.tile // 4 for tile in action.consume_tiles)
        return ("chi_low", "chi_mid", "chi_high")[position]
    if label in ("none", "pass"):
        return "none"
    return label


def candidates(obs, probs, after_reach, chosen):
    if probs is None:
        return []
    scores = {}
    for i, prob in enumerate(probs.tolist()):
        if not prob:
            continue
        if after_reach:
            if not RIICHI0 <= i < KAN0:
                continue
            action = discard_of(obs.legal_actions(), i - RIICHI0, obs.drawn_tile)
        else:
            action, _ = env_actions(obs, i)
        label = action_label(action)
        scores[label] = scores.get(label, 0.0) + prob
    total = sum(scores.values())
    ranked = [{"action": label, "prob": prob / total}
              for label, prob in sorted(scores.items(), key=lambda pair: -pair[1])]
    ranked.sort(key=lambda item: item["action"] != chosen)
    return ranked


def load(path):
    from weights import PXR_12
    with path.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != PXR_12:
            raise ValueError("PXR checkpoint changed")
    player = Policy(ckpt=path, device="cpu",
                    sample="deterministic", threads=1)

    def react(seat: int, events: list[dict]) -> tuple[dict, list[dict]]:
        last = events[-1]
        after_reach = last["type"] == "reach" and last["actor"] == seat
        history = events[:-1] if after_reach else events
        env = riichienv.RiichiEnv(rule=riichienv.GameRule.default_tenhou())
        # RiichiEnv 0.4.8 takes the seat separately and parses start_game.id
        # as a string. Only the hand events are needed by the rules engine.
        for event in history[1:]:
            obs = env.observe_event(event, seat)
        if obs is None:
            return {"type": "none"}, []

        lines = [json.dumps(e, separators=(",", ":")) for e in history]
        player.probs = None
        try:
            action = player._act([(0, seat, obs, lines)])[0]
            probs = player.probs
        finally:
            player.end_game(0)
        if after_reach and probs is not None:
            # Recompute the joint choice even if the first request hit another worker.
            slot = int(probs[RIICHI0:KAN0].argmax())
            action = discard_of(obs.legal_actions(), slot, obs.drawn_tile)
        return (reaction(action, obs, history[-1]),
                candidates(obs, probs, after_reach, action))

    return react
