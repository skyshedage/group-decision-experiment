"""Pure voting logic (no I/O) so it is trivially testable.

Election rule (Decision Maker):
  1. most votes in the FINAL round wins;
  2. tie -> highest sum of votes over ALL rounds;
  3. still tied -> lowest player id (slot; Player A = 0 < B = 1 < C = 2).
Self-votes count like any other vote. Missing votes (abstentions) count for nobody.
"""
from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence


def count_votes(votes: Mapping[int, int], players: Sequence[int]) -> dict[int, int]:
    """votes: voter -> candidate. Returns candidate -> count (zeros included, unknown candidates ignored)."""
    c = Counter(votes.values())
    return {p: c.get(p, 0) for p in players}


@dataclass(frozen=True)
class Election:
    winner: int
    final_counts: dict[int, int]
    totals: dict[int, int]


def elect(votes_by_round: Mapping[int, Mapping[int, int]], players: Sequence[int]) -> Election:
    per_round = {r: count_votes(v, players) for r, v in votes_by_round.items()}
    final = per_round[max(per_round)] if per_round else {p: 0 for p in players}
    totals = {p: sum(c[p] for c in per_round.values()) for p in players}
    winner = min(players, key=lambda p: (-final[p], -totals[p], p))
    return Election(winner, final, totals)
