import os
from dataclasses import dataclass

import yaml

PLAYERS = 3  # fixed group size


@dataclass(frozen=True)
class Config:
    humans: int = 3
    ais: int = 0
    rounds: int = 2
    round_seconds: int = 60
    vote_seconds: int = 20
    results_seconds: int = 8
    early_vote: bool = False  # true: all humans can agree to end a discussion round early

    def __post_init__(self):
        for name, value in self.__dict__.items():
            if name == "early_vote":
                if type(value) is not bool:
                    raise ValueError("config 'early_vote' must be true or false")
            elif type(value) is not int:  # also rejects YAML true/false
                raise ValueError(f"config '{name}' must be an integer, got {value!r}")
        if self.humans < 1 or self.ais < 0 or self.humans + self.ais != PLAYERS:
            raise ValueError(f"need humans >= 1 and humans + ais == {PLAYERS}")
        if self.rounds < 1 or self.round_seconds < 1 or self.vote_seconds < 1 or self.results_seconds < 0:
            raise ValueError("rounds, round_seconds and vote_seconds must be >= 1")


def load_config(path: str | None = None) -> Config:
    path = path or os.environ.get("CONFIG_PATH", "config.yml")
    with open(path) as f:
        return Config(**(yaml.safe_load(f) or {}))
