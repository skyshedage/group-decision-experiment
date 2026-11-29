from app.voting import count_votes, elect

P = [0, 1, 2]


def test_count_includes_zeros_and_ignores_unknown_candidates():
    assert count_votes({0: 1, 1: 1, 2: 7}, P) == {0: 0, 1: 2, 2: 0}


def test_clear_winner_in_final_round():
    e = elect({1: {0: 0, 1: 0, 2: 0}, 2: {0: 1, 1: 1, 2: 2}}, P)
    assert e.winner == 1
    assert e.final_counts == {0: 0, 1: 2, 2: 1}


def test_final_round_beats_earlier_leader():
    # Player A led round 1 (3 votes) but Player B wins round 2 -> B, even though A has more total? (3 vs 2)
    e = elect({1: {0: 0, 1: 0, 2: 0}, 2: {0: 1, 1: 1, 2: 2}}, P)
    assert e.totals[0] == 3 and e.totals[1] == 2
    assert e.winner == 1


def test_tie_in_final_round_broken_by_total_over_rounds():
    e = elect({1: {0: 2, 1: 2, 2: 2}, 2: {0: 1, 1: 2, 2: 0}}, P)
    assert e.final_counts == {0: 1, 1: 1, 2: 1}
    assert e.totals == {0: 1, 1: 1, 2: 4}
    assert e.winner == 2


def test_tie_on_final_and_total_broken_by_lowest_id():
    # final: 1 and 2 tied (1 each), A has 0; totals: 1 and 2 tied (2 each)
    e = elect({1: {0: 2, 1: 1}, 2: {0: 1, 1: 2}}, P)

    assert e.final_counts == {0: 0, 1: 1, 2: 1}
    assert e.totals == {0: 0, 1: 2, 2: 2}
    assert e.winner == 1


def test_self_votes_count():
    assert elect({1: {0: 0, 1: 0, 2: 0}}, P).winner == 0


def test_abstentions_and_no_votes_fall_back_to_lowest_id():
    assert elect({1: {}, 2: {}}, P).winner == 0
    assert elect({1: {}, 2: {2: 2}}, P).winner == 2  # one real vote wins


def test_single_round():
    assert elect({1: {0: 2, 1: 2, 2: 1}}, P).winner == 2
