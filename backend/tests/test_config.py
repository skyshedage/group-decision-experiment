import pytest

from app.config import Config, load_config


def test_load_from_yaml(tmp_path):
    p = tmp_path / "c.yml"
    p.write_text("humans: 2\nais: 1\nrounds: 3\n")
    c = load_config(str(p))
    assert (c.humans, c.ais, c.rounds, c.round_seconds) == (2, 1, 3, 60)


def test_group_size_must_be_three():
    with pytest.raises(ValueError):
        Config(humans=2, ais=2)


def test_needs_at_least_one_human():
    with pytest.raises(ValueError):
        Config(humans=0, ais=3)


def test_config_rejects_non_integers(tmp_path):
    p = tmp_path / "c.yml"
    p.write_text("humans: true\nais: 2\n")
    with pytest.raises(ValueError):
        load_config(str(p))


def test_early_vote_must_be_bool(tmp_path):
    p = tmp_path / "c.yml"
    p.write_text("humans: 3\nais: 0\nearly_vote: 1\n")
    with pytest.raises(ValueError):
        load_config(str(p))
