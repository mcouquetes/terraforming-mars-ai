"""Test della potenza delle carte (regressione) e delle correzioni del bot."""

import json
import random

from tm_sim.actions import Action, ActionType
from tm_sim.bots import RuleBot, load_corrections
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.card_power import PlayerRecord, fit
from tm_sim.game import Game

TRUE_POWER = {"Forte": 6.0, "Media": 0.0, "Debole": -6.0}


def synthetic_records(n_games: int = 600, seed: int = 1) -> list[PlayerRecord]:
    """Partite inventate in cui conosciamo la verità: ogni carta vale TRUE_POWER punti,
    più del rumore. Le carte "Forte" le gioca più spesso chi è già avanti (contesto!)."""
    rng = random.Random(seed)
    records = []
    for g in range(n_games):
        for seat in (1, 2):
            skill = rng.gauss(0, 5)                   # bravura/fortuna: il "contesto"
            cards = [c for c in TRUE_POWER if rng.random() < 0.5]
            if skill > 3 and "Forte" not in cards:    # chi è avanti gioca più spesso Forte
                cards.append("Forte")
            score = 60 + skill + sum(TRUE_POWER[c] for c in cards) + rng.gauss(0, 3)
            expected = 3.0 if "Debole" in cards else 0.0    # il bot sopravvaluta Debole di 3
            records.append(PlayerRecord(f"g{g}", seat, "Corp", [], cards, score, expected))
    return records


def test_regression_finds_the_true_power_order():
    table = fit(synthetic_records())
    power = {e.name: e.power for e in table.entries if e.kind == "carta"}
    assert power["Forte"] > power["Media"] > power["Debole"]
    # Differenza vera tra Forte e Debole: 12 punti. La stima è un po' più alta,
    # perché Forte la gioca più spesso chi è già avanti: il contesto che resta.
    assert 10 < power["Forte"] - power["Debole"] < 16


def test_corrections_detect_an_overrated_card():
    table = fit(synthetic_records())
    correction = {e.name: e.correction for e in table.entries if e.kind == "carta"}
    assert correction["Debole"] < correction["Media"] - 1.5      # il bot la sopravvaluta


def test_rare_cards_are_shrunk_towards_average():
    records = synthetic_records(300)
    records.append(PlayerRecord("rara", 1, "Corp", [], ["Rara"], 120, 0))   # 1 sola volta, enorme
    records.append(PlayerRecord("rara", 2, "Corp", [], [], 60, 0))
    table = fit(records)
    rare = next(e for e in table.entries if e.name == "Rara")
    common = next(e for e in table.entries if e.name == "Media")
    assert rare.power < 30                                # prudente: lo scarto osservato era 60
    assert rare.margin > 2 * common.margin                # e molto più incerta


def test_save_and_load_corrections(tmp_path):
    table = fit(synthetic_records(200))
    json_path, csv_path = table.save(tmp_path)
    loaded = load_corrections(json_path)
    assert set(loaded) >= {"Forte", "Media", "Debole"}
    assert "potenza_pv" in csv_path.read_text(encoding="utf-8-sig")
    assert json.loads(json_path.read_text(encoding="utf-8"))["giocatori_registrati"] == 400


def test_bot_uses_corrections():
    game = Game(["Alice", "Bob"], cards=[])
    alice = game.state.players[0]
    alice.hand = [CARDS_BY_NAME["Mine"]]
    alice.resources[next(iter(alice.resources))] = 50
    action = Action(ActionType.PLAY_CARD, "Mine")
    base = RuleBot(1).base_score(game, alice, action)
    boosted = RuleBot(1, card_power={"Mine": 2.0}).base_score(game, alice, action)
    halved = RuleBot(1, card_power={"Mine": 2.0}, power_weight=0.5).base_score(game, alice, action)
    assert boosted > halved > base


def test_learning_game_records_expectations():
    from learn import play_learning_game
    from tm_sim.game import Setup
    records = play_learning_game(1, seed=3, n_players=2, setup=Setup.PRELUDE, corrections={})
    assert len(records) == 2
    assert all(r.corporation and r.cards for r in records)
    assert any(r.expected != 0 for r in records)


# --- Ripartire da ciò che si è imparato ---------------------------------------

def test_prior_keeps_old_knowledge_when_new_data_is_scarce():
    few = synthetic_records(5)                       # pochissimi dati nuovi
    prior = {"Debole": -5.0, "Forte": 4.0, "Media": 0.0}
    with_prior = {e.name: e.correction for e in fit(few, prior=prior).entries}
    without = {e.name: e.correction for e in fit(few).entries}
    assert with_prior["Debole"] < without["Debole"]  # resta vicino a ciò che sapevamo


def test_find_corrections_prefers_progress_then_shipped_then_nearest(tmp_path, monkeypatch):
    from tm_sim import card_power
    shipped = tmp_path / "dati"
    shipped.mkdir()
    monkeypatch.setattr(card_power, "SHIPPED_FOLDER", shipped)
    learned = tmp_path / "apprendimento"
    learned.mkdir()
    assert card_power.find_corrections(2, learned) is None
    (shipped / "correzioni_2_giocatori.json").write_text('{"correzioni": {}}')
    assert card_power.find_corrections(2, learned).parent == shipped
    card_power.latest_file(2, learned).write_text('{"correzioni": {}}')
    assert card_power.find_corrections(2, learned).parent == learned       # i progressi vincono
    assert card_power.find_corrections(4, learned) is None
    assert card_power.find_nearest_corrections(4, learned) == card_power.latest_file(2, learned)


def test_phases_find_a_card_that_is_good_early_and_bad_late():
    """Dati finti: A vale +6 giocata all'inizio e -6 alla fine; B vale +2 sempre."""
    import random
    from tm_sim.card_power import PHASE_NAMES, PlayerRecord, fit, phase_of
    rng = random.Random(1)
    records = []
    for g in range(3000):
        for seat in (1, 2):
            cards, phases, score = [], [], 50 + rng.gauss(0, 3)
            for name in ("A", "B", "C", "D"):
                if rng.random() < 0.5:
                    k = rng.randrange(len(PHASE_NAMES))
                    cards.append(name)
                    phases.append(k)
                    score += {"A": (6, 2, -2, -6)[k], "B": 2}.get(name, 0)
            records.append(PlayerRecord(f"g{g}", seat, "", [], cards, score, phases=phases))
    table = fit(records)
    corrections = table.corrections()
    by_phase = table.phase_corrections()
    a = [corrections["A"] + d for d in by_phase["A"]]
    b = [corrections["B"] + d for d in by_phase["B"]]
    assert a[0] - a[3] > 8 and a[0] > a[1] > a[2] > a[3]       # (la regressione è prudente)
    assert max(b) - min(b) < 1.0
    assert abs(sum(by_phase["A"])) < 0.5          # il valore generale è la media delle fasi
    assert phase_of(1) == 0 and phase_of(3) == 1 and phase_of(5) == 2 and phase_of(9) == 3


def test_phases_are_saved_and_used_by_the_bot(tmp_path):
    from tm_sim.bots import RuleBot, load_phase_corrections
    from tm_sim.card_power import PlayerRecord, fit
    from tm_sim.game import Game, Setup
    records = [PlayerRecord(f"g{g}", s, "", [], ["Fish"], 50.0 + s + g % 3, phases=[g % 4])
               for g in range(40) for s in (1, 2)]
    table = fit(records)
    paths = table.save(tmp_path)
    assert any(p.name == "potenza_carte_per_fase.csv" for p in paths)
    phases = load_phase_corrections(paths[0])
    assert len(phases["Fish"]) == 4
    game = Game(["A", "B"], seed=1, setup=Setup.STANDARD)
    bot = RuleBot(1, phase_power={"Fish": [3.0, 0.0, 0.0, -3.0]})
    assert bot.correction(game, "Fish") > 0                  # generazione 1: inizio
    game.state.generation = 7
    assert bot.correction(game, "Fish") < 0                  # generazione 7: fine
    assert RuleBot(1).correction(game, "Fish") == 0.0


def test_phase_weight_zero_switches_phases_off():
    from tm_sim.bots import RuleBot
    from tm_sim.game import Game, Setup
    game = Game(["A", "B"], seed=1, setup=Setup.STANDARD)
    assert RuleBot(1, phase_power={"Fish": [3.0, 0, 0, 0]}, phase_weight=0).correction(game, "Fish") == 0.0
    assert RuleBot(1, phase_power={"Fish": [3.0, 0, 0, 0]}).correction(game, "Fish") > 0.0


def test_latest_corrections_are_the_newest_file(tmp_path):
    """"ultime" = il file salvato per ultimo, a mani forzate o in partite normali."""
    import os
    from tm_sim.card_power import FORCED_FOLDER, latest_file, newest_learned
    forced = latest_file(5, tmp_path / FORCED_FOLDER / "draft")
    normal = latest_file(5, tmp_path / "draft")
    for path in (forced, normal):
        path.parent.mkdir(parents=True)
        path.write_text("{}", encoding="utf-8")
    os.utime(forced, (1000, 1000))
    os.utime(normal, (2000, 2000))
    assert newest_learned(5, True, tmp_path) == normal
    os.utime(forced, (3000, 3000))
    assert newest_learned(5, True, tmp_path) == forced
    assert newest_learned(4, True, tmp_path) is None


def test_corporation_margins_compare_them_with_each_other():
    """Ognuno ha sempre una corporazione: il margine non deve gonfiarsi per questo."""
    import random
    from tm_sim.card_power import PlayerRecord, fit
    rng = random.Random(8)
    corps = ["K1", "K2", "K3", "K4"]
    records = []
    for g in range(3000):
        for seat in (1, 2):
            corp = rng.choice(corps)
            score = 50 + rng.gauss(0, 3) + (2.0 if corp == "K1" else 0.0)
            records.append(PlayerRecord(f"g{g}", seat, corp, [], [], score, 50.0))
    entries = {e.name: e for e in fit(records).entries}
    k1, k2 = entries["K1"], entries["K2"]
    assert k1.margin < 0.4 and k1.power - k2.power > 1.0    # ~3000 partite per corporazione
