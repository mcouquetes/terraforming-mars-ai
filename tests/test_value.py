"""Funzione di valore: fotografia, modello veloce, bot valore, partite registrate."""

import numpy as np
import pytest

pytest.importorskip("sklearn")

from tm_sim.bots import RuleBot
from tm_sim.features import FEATURE_NAMES, N_FEATURES, features
from tm_sim.game import Game, Phase, Setup
from tm_sim.value import FastForest, ValueBot, play_recorded_game, train, worth_thinking


def mid_game(n=3, seed=4, generation=3):
    game = Game([f"P{i}" for i in range(n)], seed=seed, setup=Setup.PRELUDE, draft=True)
    bots = {p.name: RuleBot(i) for i, p in enumerate(game.state.players)}
    while not (game.phase is Phase.ACTION and game.state.generation == generation):
        game.apply(bots[game.current_player.name].choose(game, game.legal_actions()), check=False)
    return game


def small_model():
    make = lambda seed: RuleBot(seed, random_corporation=True)
    xs, ys, gs = [], [], []
    for seed in range(4):
        x, y, _ = play_recorded_game(seed, 3, make, probability=0.3)
        xs += x
        ys += y
        gs += [seed] * len(y)
    x = np.asarray(xs, dtype=np.float32)
    model, report = train(x, np.asarray(ys, dtype=np.float32), np.asarray(gs), threads=1)
    return model, x, report


def test_features_have_a_fixed_length_and_names():
    game = mid_game()
    for player in game.state.players:
        row = features(game, player)
        assert len(row) == N_FEATURES == len(FEATURE_NAMES)
        assert all(isinstance(v, (int, float)) for v in row)
    a, b = game.state.players[:2]
    fa, fb = features(game, a), features(game, b)
    i = FEATURE_NAMES.index("diff_punti_max")
    assert fa[i] == game.score(a) - max(game.score(p) for p in game.state.players if p is not a)
    assert fa != fb


def test_recorded_game_covers_every_player_and_passed_states():
    make = lambda seed: RuleBot(seed, random_corporation=True)
    x, y, seats = play_recorded_game(1, 3, make, probability=0.5)
    assert len(x) == len(y) == len(seats) > 0
    assert set(seats) == {0, 1, 2}
    passed = FEATURE_NAMES.index("ho_passato")
    assert any(row[passed] == 1.0 for row in x)          # anche situazioni dopo "passa"
    assert abs(sum(y) / len(y)) < 30


def test_fast_forest_predicts_exactly_like_sklearn():
    model, x, report = small_model()
    fast = FastForest(model)
    assert fast.ok
    assert np.allclose(fast.predict(x[:50]), model.predict(x[:50]), atol=1e-9)
    assert "fotografie" in report and report["partite"] == 4


def test_value_bot_chooses_a_legal_move_without_touching_the_game():
    model, _, _ = small_model()
    game = mid_game()
    bot = ValueBot(1, model={"model": model})
    actions = game.legal_actions()
    before = (game.move_count, [p.resources.copy() for p in game.state.players])
    choice = bot.choose(game, actions)
    assert choice in actions
    assert (game.move_count, [p.resources.copy() for p in game.state.players]) == before


def test_value_bot_plays_a_whole_game():
    from simulate import play_game
    model, _, _ = small_model()
    data = {"model": model}
    game = play_game({"V": ValueBot(2, model=data), "R": RuleBot(3)}, seed=9)
    assert game.is_over()


def test_saved_model_round_trip(tmp_path):
    from tm_sim.value import load_model, save_model
    model, x, _ = small_model()
    path = tmp_path / "m.pkl"
    save_model(model, path, {"ciclo": 1})
    loaded = load_model(path)
    assert loaded["ciclo"] == 1 and loaded["features"] == FEATURE_NAMES
    assert np.allclose(loaded["model"].predict(x[:5]), model.predict(x[:5]))


# ---------------------------------------------------------------------------
# MCTS con la funzione di valore
# ---------------------------------------------------------------------------

_CACHED = {}


def cached_model() -> dict:
    if "data" not in _CACHED:
        _CACHED["data"] = {"model": small_model()[0]}
    return _CACHED["data"]


def test_mcts_with_model_chooses_a_legal_move_without_touching_the_game():
    from tm_sim.mcts import MCTSBot
    game = mid_game()
    bot = MCTSBot(1, simulations=6, candidates=3, model=cached_model(), rule_weight=0.5)
    actions = game.legal_actions()
    before = (game.move_count, game.state.generation, [p.resources.copy() for p in game.state.players])
    assert bot.choose(game, actions) in actions
    assert (game.move_count, game.state.generation,
            [p.resources.copy() for p in game.state.players]) == before


def test_mcts_with_model_batches_exactly_like_one_at_a_time():
    """Le previsioni in blocco danno gli stessi numeri delle simulazioni una per una."""
    from tm_sim.mcts import MCTSBot
    game = mid_game()
    player = game.current_player
    action = game.legal_actions()[0]
    bot = MCTSBot(1, model=cached_model())
    seeds = [11, 22, 33, 44]
    together = bot._simulate_many(game, player, action, seeds)
    alone = [bot._simulate(game, player, action, s) for s in seeds]
    assert np.allclose(together, alone)


def test_mcts_rollout_stops_after_depth_decisions_at_a_real_decision():
    from tm_sim.mcts import MCTSBot
    game = mid_game()
    player = game.current_player
    action = game.legal_actions()[0]
    for depth in (0, 3):
        sim, _ = MCTSBot(1, model=cached_model(), depth=depth)._rollout(game, player, action, 5)
        assert sim.is_over() or worth_thinking(sim)
        assert sim.move_count > game.move_count


def test_mcts_with_model_counts_the_true_result_when_the_game_ends():
    from tm_sim.mcts import MCTSBot, final_margin
    game = mid_game(generation=1)
    while not game.is_over():
        bots = RuleBot(0)
        game.apply(bots.choose(game, game.legal_actions()), check=False)
    p = game.state.players[0]
    others = [game.score(q) for q in game.state.players[1:]]
    assert final_margin(game, p) == game.score(p) - sum(others) / len(others)


def test_mcts_with_model_plays_a_whole_game():
    from simulate import play_game
    from tm_sim.mcts import MCTSBot
    bots = {"M": MCTSBot(2, simulations=4, candidates=2, model=cached_model()), "R": RuleBot(3)}
    assert play_game(bots, seed=9).is_over()


# ---------------------------------------------------------------------------
# Obiettivo alla MuZero: TD(λ) con le previsioni del campione
# ---------------------------------------------------------------------------

def test_td_targets_mix_next_prediction_and_final_result():
    from tm_sim.value import td_targets
    # una partita, 2 giocatori, 3 momenti; risultato finale +4 / -4
    g = np.zeros(6, dtype=np.int64)
    m = np.array([0, 0, 1, 1, 2, 2])
    s = np.array([0, 1, 0, 1, 0, 1])
    y = np.array([4, -4, 4, -4, 4, -4], dtype=np.float32)
    v = np.array([0, 0, 2, -2, 6, -6], dtype=np.float64)
    half = td_targets(None, y, g, m, s, None, 0.5, values=v)
    assert np.allclose(half, [3.5, -3.5, 5, -5, 4, -4])        # G = ½ V(dopo) + ½ G(dopo)
    assert np.allclose(td_targets(None, y, g, m, s, None, 1.0, values=v), y)   # λ=1: come prima
    assert np.allclose(td_targets(None, y, g, m, s, None, 0.0, values=v), [2, -2, 6, -6, 4, -4])


def test_td_targets_keep_games_and_players_apart_in_any_order():
    from tm_sim.value import td_targets
    rng = np.random.default_rng(1)
    g = np.repeat([7, 9], 6)
    m = np.tile([0, 0, 1, 1, 2, 2], 2)
    s = np.tile([0, 1], 6)
    y = np.where(s == 0, 3.0, -3.0).astype(np.float32)
    v = rng.normal(size=12)
    v[m == 2] = 100.0                      # l'ultima fotografia non deve mai usare V(dopo)
    ordered = td_targets(None, y, g, m, s, None, 0.5, values=v)
    perm = rng.permutation(12)
    shuffled = td_targets(None, y[perm], g[perm], m[perm], s[perm], None, 0.5, values=v[perm])
    assert np.allclose(shuffled, ordered[perm])
    assert np.allclose(ordered[m == 2], y[m == 2])


def test_collection_records_moment_and_seat():
    from tm_sim.value import collect_chunk
    x, y, g, m, s = collect_chunk(([3], 2, True, "regole", None, None, 0.0))
    assert len(x) == len(y) == len(g) == len(m) == len(s)
    assert (s[::2] == 0).all() and (s[1::2] == 1).all()          # una fotografia per posto
    assert (np.diff(m) >= 0).all() and (m[::2] == m[1::2]).all()  # momenti in ordine


def test_models_from_another_sklearn_version_still_load(tmp_path):
    """Un modello salvato con un'altra versione di scikit-learn: si leggono gli alberi."""
    import io
    import pickle
    import sys
    import types
    from tm_sim.value import FastForest, _TolerantUnpickler
    model = small_model()[0]
    gone = types.ModuleType("_modulo_sparito")

    class HalfSquaredError:            # come una classe interna che non esiste più
        pass
    HalfSquaredError.__module__ = "_modulo_sparito"
    HalfSquaredError.__qualname__ = "HalfSquaredError"
    gone.HalfSquaredError = HalfSquaredError
    sys.modules["_modulo_sparito"] = gone
    try:
        model._loss = HalfSquaredError()
        raw = pickle.dumps({"model": model})
    finally:
        del sys.modules["_modulo_sparito"]
    data = _TolerantUnpickler(io.BytesIO(raw)).load()
    fast = FastForest(data["model"])
    assert fast.ok
    x = np.random.default_rng(0).normal(size=(5, N_FEATURES))
    assert np.allclose(fast.predict(x), FastForest(model).predict(x))
