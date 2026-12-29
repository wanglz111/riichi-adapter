"""Stateless Akagi MJAI inference for Epsilon-Prism v760 on CPU.

The Rust encoder and PyTorch network are from Sevoii/MahjongAgents;
weights are the MIT-licensed official KoutaChan/Epsilon v760 snapshot.
"""
from pathlib import Path

import torch

from epsilon.batch import collate
from epsilon.model import EpsilonPrism
from epsilon.service import EpsilonService, StepItem

_NONE = {"type": "none"}
_KAN_TYPES = {"ankan", "kakan", "daiminkan"}


def _tile_rank(tile: str) -> int:
    """Numeric rank of a suited MJAI tile, ignoring the red-five suffix."""
    return int(tile[0])


def _label(move: dict) -> str:
    kind = move["type"]
    if kind == "dahai":
        return f"dahai:{move['pai']}"
    if kind in _KAN_TYPES:
        return "kan"
    if kind == "chi":
        called_rank = _tile_rank(move["pai"])
        position = sum(_tile_rank(tile) < called_rank for tile in move["consumed"])
        return ("chi_low", "chi_mid", "chi_high")[position]
    if kind in ("none", "pass"):
        return "none"
    return kind


def _reaction(move: dict) -> dict:
    return _NONE.copy() if move["type"] == "none" else move.copy()


def _candidates(moves: list[dict], scores: torch.Tensor) -> list[dict]:
    """Aggregate the model's softmax over actions into MJAI candidate labels."""
    probabilities = scores.float().softmax(0).tolist()
    totals = {}
    for move, probability in zip(moves, probabilities, strict=True):
        if probability > 0.0:
            label = _label(move)
            totals[label] = totals.get(label, 0.0) + probability
    return [{"action": label, "prob": probability}
            for label, probability in sorted(totals.items(), key=lambda item: -item[1])]


def _chosen(label: str, candidates: list[dict]) -> list[dict]:
    """Put the reaction's candidate first, preserving the model order elsewhere."""
    return ([item for item in candidates if item["action"] == label]
            + [item for item in candidates if item["action"] != label])


def load(path: Path):
    model = EpsilonPrism.load(path, device="cpu")
    model.eval()

    def react(seat: int, events: list[dict]) -> tuple[dict, list[dict]]:
        if type(seat) is not int or not 0 <= seat <= 3:
            raise ValueError("seat must be an integer from 0 to 3")
        if not events:
            raise ValueError("events must not be empty")

        last = events[-1]
        after_reach = last["type"] == "reach" and last.get("actor") == seat
        history = events[:-1] if after_reach else events
        if not history:
            raise ValueError("events must contain a decision history")

        service = EpsilonService(backend="rust")
        service.open("akagi", seat)
        try:
            reply = service.step_all(StepItem("akagi", history))[-1]
        finally:
            service.close()

        if reply.kind == "error":
            raise RuntimeError(f"epsilon_rs: {reply.error}")
        if reply.kind == "none":
            if after_reach:
                raise ValueError("riichi echo has no preceding declaration decision")
            return _NONE.copy(), []

        legal = reply.legal
        if after_reach:
            # A fresh worker replaying a riichi echo does not have the first worker's
            # pending discard. Re-evaluate the pre-reach turn and choose among the
            # declaration discards, then return the discard requested by the echo.
            indices = [i for i, entry in enumerate(legal) if entry.followup is not None]
            if not indices:
                raise ValueError("riichi echo follows a decision with no riichi discard")
            if reply.kind == "forced":
                return _reaction(legal[indices[0]].followup), []
            with torch.inference_mode():
                scores = reply_scores(model, reply)[indices]
            moves = [legal[i].followup for i in indices]
            best = int(scores.argmax())
            reaction = _reaction(moves[best])
            candidates = _chosen(_label(reaction), _candidates(moves, scores))
            return reaction, candidates

        if reply.kind == "forced":
            return _reaction(legal[0].mjai), []

        # reply.kind == "decision": the Rust encoder produced one decision block.
        with torch.inference_mode():
            scores = reply_scores(model, reply)
        best = int(scores.argmax())
        moves = [entry.mjai for entry in legal]
        reaction = _reaction(moves[best])
        candidates = _chosen(_label(reaction), _candidates(moves, scores))
        return reaction, candidates

    return react


def reply_scores(model: EpsilonPrism, reply) -> torch.Tensor:
    """Run the network on the decision block and return its raw action scores."""
    batch = collate([reply.decision])
    scores = model(batch)["scores_ragged"][0]
    return torch.as_tensor(scores, dtype=torch.float32).detach().cpu().reshape(-1)
