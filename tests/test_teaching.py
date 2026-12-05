"""Le lezioni dell'umano: accoppiate, mani "truccate", regressione e bonus del bot."""

import random

from tm_sim.bots import RuleBot, load_pairs
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.card_power import PlayerRecord, fit
from tm_sim.game import Game, Setup
from tm_sim.teaching import (
    EXPLICIT_HINT,
    INFERRED_HINT,
    hypotheses,
    load_lessons,
    make_lesson,
    pair_key,
    plant_pair,
    save_lessons,
    split_pair,
)


def test_pair_key_is_order_independent():
    assert pair_key("Fish", "Large Convoy") == pair_key("Large Convoy", "Fish") == "Fish + Large Convoy"
    assert split_pair("Fish + Large Convoy") == ("Fish", "Large Convoy")


def test_lessons_become_hypotheses(tmp_path):
    offer = {"corporazioni": [], "preludi": [], "carte": []}
    explicit = make_lesson(1, offer, {"corporazione": "EcoLine", "preludi": [], "carte": ["Fish"]},
                           {"corporazione": "EcoLine", "preludi": [], "carte": []},
                           [pair_key("Fish", "Large Convoy")])
    inferred = make_lesson(2, offer, {"corporazione": "EcoLine", "preludi": [], "carte": ["Lichen", "Fish"]},
                           {"corporazione": "EcoLine", "preludi": [], "carte": ["Fish"]}, [])
    assert inferred["coppie_dedotte"] == [pair_key("EcoLine", "Lichen")]   # solo quella "mia"
    path = tmp_path / "lezioni.json"
    save_lessons([explicit, inferred], path)
    hints = hypotheses(load_lessons(path))
    assert hints == {"Fish + Large Convoy": EXPLICIT_HINT, "EcoLine + Lichen": INFERRED_HINT}


def test_repeated_pairs_get_more_trust_but_capped():
    lesson = {"coppie": ["Fish + Large Convoy"], "coppie_dedotte": []}
    assert hypotheses([lesson] * 2)["Fish + Large Convoy"] == EXPLICIT_HINT * 1.25
    assert hypotheses([lesson] * 20)["Fish + Large Convoy"] == 2 * EXPLICIT_HINT


def all_names(game):
    names = [c.name for c in game.deck + game.discard_pile]
    for p in game.state.players:
        names += [c.name for c in p.drafted + p.hand]
    return sorted(names)


def test_planting_puts_the_pair_in_the_offer_without_losing_cards():
    for seed in range(5):
        game = Game(["A", "B"], seed=seed, setup=Setup.PRELUDE, draft=True)
        before = all_names(game)
        corps_before = sorted(c.name for c in game.corporation_deck) + sorted(
            c.name for p in game.state.players for c in p.corporation_choices)
        player = game.state.players[1]
        assert plant_pair(game, player, pair_key("EcoLine", "Arctic Algae"), random.Random(seed))
        assert [c.name for c in player.corporation_choices] == ["EcoLine"]   # unica scelta
        assert "Arctic Algae" in [c.name for c in player.drafted]
        assert len(player.drafted) == 10
        assert all_names(game) == before                                     # niente perso
        corps_after = sorted(c.name for c in game.corporation_deck) + sorted(
            c.name for p in game.state.players for c in p.corporation_choices)
        assert sorted(corps_after) == sorted(corps_before)


def test_planting_two_cards_keeps_both():
    game = Game(["A", "B"], seed=3, setup=Setup.PRELUDE, draft=True)
    player = game.state.players[0]
    plant_pair(game, player, pair_key("Fish", "Large Convoy"), random.Random(1))
    names = [c.name for c in player.drafted]
    assert "Fish" in names and "Large Convoy" in names


def test_regression_finds_a_real_synergy():
    """Dati finti: chi gioca A e B insieme fa 6 punti in più; A e B da sole niente."""
    rng = random.Random(0)
    records = []
    for g in range(1500):
        for seat in (1, 2):
            cards = [c for c in ("A", "B", "C", "D") if rng.random() < 0.5]
            score = 50 + rng.gauss(0, 3) + (6 if "A" in cards and "B" in cards else 0)
            records.append(PlayerRecord(f"g{g}", seat, "", [], cards, score))
    table = fit(records, pairs={"A + B": 0.0, "C + D": 0.0})
    pairs = {e.name: e for e in table.entries if e.kind == "coppia"}
    # La regressione è prudente (ridge): sottostima un po', ma la sinergia è chiara.
    assert 4.0 < pairs["A + B"].power < 7.0 and pairs["A + B"].power > pairs["A + B"].margin
    assert abs(pairs["C + D"].power) < pairs["C + D"].margin
    assert 4.0 < table.pair_corrections()["A + B"] < 7.0


def test_untested_pairs_keep_their_starting_value():
    records = [PlayerRecord("g", s, "", [], ["A"], 50.0 + s) for s in (1, 2)]
    table = fit(records, pairs={"X + Y": 2.5})
    assert table.pair_corrections() == {"X + Y": 2.5}


def test_bot_pair_bonus_full_if_played_half_if_in_hand():
    game = Game(["A", "B"], seed=1, setup=Setup.STANDARD)
    player = game.state.players[0]
    bot = RuleBot(1, pair_power={"Fish + Large Convoy": 2.0})
    assert bot.pair_bonus(game, player, "Fish") == 0.0
    player.hand.append(CARDS_BY_NAME["Large Convoy"])
    half = bot.pair_bonus(game, player, "Fish")
    player.hand.pop()
    player.played.append(CARDS_BY_NAME["Large Convoy"])
    full = bot.pair_bonus(game, player, "Fish")
    assert half > 0 and abs(full - 2 * half) < 1e-9
    assert bot.correction(game, "Fish", player) == full          # entra nelle valutazioni
    assert bot.correction(game, "Fish") == 0.0                   # senza giocatore: niente


def test_pairs_are_saved_and_loaded(tmp_path):
    records = [PlayerRecord("g", s, "", [], ["A", "B"], 50.0 + s) for s in (1, 2)]
    table = fit(records, pairs={"A + B": 1.0})
    json_path, _ = table.save(tmp_path)
    assert "A + B" in load_pairs(json_path)
    bot = RuleBot(1, card_power=str(json_path))
    assert bot.pairs["A"][0][0] == "B" or not bot.pairs     # (0 = nessun bonus: non serve)


def test_learning_game_with_planted_pairs_runs():
    from learn import play_learning_game
    records = play_learning_game(1, 5, 2, Setup.PRELUDE, {}, True, 0.0,
                                 {"EcoLine + Arctic Algae": 3.0}, ["EcoLine + Arctic Algae"], 1.0)
    # Una corporazione esiste in una copia sola: la riceve uno dei due giocatori.
    assert [r.corporation for r in records].count("EcoLine") == 1


def test_choices_become_pushes():
    from tm_sim.teaching import SINGLE_HINT, choice_hints
    lesson = {"scelta": {"corporazione": "EcoLine", "preludi": ["Donation", "Biofuels"],
                         "carte": ["Fish", "Lichen"]},
              "bot": {"corporazione": "Helion", "preludi": ["Donation", "Mohole"],
                      "carte": ["Fish", "Comet"]}}
    hints = choice_hints([lesson])
    assert hints["Lichen"] == SINGLE_HINT and hints["Comet"] == -SINGLE_HINT
    assert hints["EcoLine"] == SINGLE_HINT and hints["Helion"] == -SINGLE_HINT
    assert hints["Biofuels"] == SINGLE_HINT and hints["Mohole"] == -SINGLE_HINT
    assert "Fish" not in hints and "Donation" not in hints


def test_lessons_weigh_as_much_as_the_data_then_fade():
    rng = random.Random(0)

    def records(n, start=0):
        out = []
        for g in range(start, start + n):
            for seat in (1, 2):
                cards = [c for c in "ABCDEFGH" if rng.random() < 0.5]
                out.append(PlayerRecord(f"g{g}", seat, "", [], cards, 50 + rng.gauss(0, 3), 50.0))
        return out
    first = records(800)
    t1 = fit(first, lessons={"A": 4.0})
    weight = t1.lesson_weights["A"]
    assert weight > 0
    a1 = t1.corrections()["A"]
    assert 1.0 < a1 < 3.0                                  # a metà strada tra dati (0) e lezione (4)
    t2 = fit(first + records(2400, 800), lessons={"A": 4.0}, lesson_weights={"A": weight})
    assert 0.0 < t2.corrections()["A"] < a1                # con più dati, la lezione conta meno


def test_strong_alone_items_become_pushes():
    from tm_sim.teaching import MAX_STRONG_HINT, STRONG_HINT, choice_hints, strong_items
    same = {"corporazione": "EcoLine", "preludi": ["Donation", "Biofuels"], "carte": ["Fish"]}
    lesson = make_lesson(1, {}, same, same, [], ["Fish", "Donation", "EcoLine"])
    assert lesson["forti"] == ["Donation", "EcoLine", "Fish"]
    assert lesson["coppie_dedotte"] == []            # hai spiegato tu: niente deduzioni
    hints = choice_hints([lesson])
    assert hints == {"Fish": STRONG_HINT, "Donation": STRONG_HINT, "EcoLine": STRONG_HINT}
    many = choice_hints([lesson] * 5)
    assert many["Fish"] == MAX_STRONG_HINT
    assert strong_items([lesson] * 2)["Fish"] == 2
    # le lezioni vecchie (senza "forti") continuano a funzionare
    assert choice_hints([{"scelta": same, "bot": same}]) == {}


def test_insegna_reads_pairs_and_single_items():
    from insegna import parse_reasons
    labels = {"C1": "EcoLine", "P2": "Donation", "3": "Fish", "7": "Large Convoy"}
    assert parse_reasons("C1+3 3+7 7 P2", labels) == (
        [pair_key("EcoLine", "Fish"), pair_key("Fish", "Large Convoy")], ["Large Convoy", "Donation"])
    assert parse_reasons("c1", labels) == ([], ["EcoLine"])
    assert parse_reasons("", labels) == ([], [])
    assert parse_reasons("9", labels) is None and parse_reasons("3+3", labels) is None


def test_unplayed_items_keep_their_correction_or_your_lesson():
    records = [PlayerRecord("g", s, "", [], ["A"], 50.0 + s) for s in (1, 2)]
    table = fit(records, prior={"A": 1.0, "Z": -4.8}, lessons={"Y": 3.0})
    corrections = table.corrections()
    assert corrections["Z"] == -4.8          # mai giocata: resta com'era (non torna a zero)
    assert corrections["Y"] == 3.0           # mai giocata ma insegnata: vale la lezione


def test_a_lesson_on_a_snubbed_card_still_weighs():
    """Carta giocata pochissimo (il bot la snobba): la lezione pesa almeno LESSON_MIN_WEIGHT."""
    from tm_sim.card_power import LESSON_MIN_WEIGHT
    rng = random.Random(3)
    records = []
    for g in range(400):
        for seat in (1, 2):
            cards = [c for c in "ABCD" if rng.random() < 0.5] + (["Z"] if g < 3 and seat == 1 else [])
            records.append(PlayerRecord(f"g{g}", seat, "", [], cards, 50 + rng.gauss(0, 3), 50.0))
    table = fit(records, prior={"Z": -4.8}, lessons={"Z": 3.0})
    assert table.lesson_weights["Z"] == LESSON_MIN_WEIGHT
    assert table.corrections()["Z"] > 0                   # la lezione batte il "no" di prima


def test_direct_lessons_without_a_hand(tmp_path):
    from tm_sim.teaching import STRONG_HINT, choice_hints, direct_lesson, find_name
    assert find_name("earth catapult") == ("Earth Catapult", [])
    name, similar = find_name("catapulta")
    assert name is None and "Earth Catapult" in similar
    lessons = []
    lessons.append(direct_lesson(lessons, ["Earth Catapult"], [pair_key("Earth Catapult", "Point Luna")]))
    lessons.append(direct_lesson(lessons, ["Earth Catapult"], []))
    assert [x["seed"] for x in lessons] == ["diretta-1", "diretta-2"]
    assert choice_hints(lessons) == {"Earth Catapult": 2 * STRONG_HINT}
    assert hypotheses(lessons) == {"Earth Catapult + Point Luna": EXPLICIT_HINT}
    path = tmp_path / "lezioni.json"
    save_lessons(lessons + [{"seed": 900000, "scelta": {}, "bot": {}}], path)
    assert sorted({x["seed"] for x in load_lessons(path)}, key=str)     # semi misti: si ordinano


def test_lessons_move_corrections_not_the_measured_power():
    rng = random.Random(5)
    records = []
    for g in range(600):
        for seat in (1, 2):
            cards = [c for c in "ABCD" if rng.random() < 0.5]
            records.append(PlayerRecord(f"g{g}", seat, "", [], cards, 50 + rng.gauss(0, 3), 50.0))
    plain = {e.name: e for e in fit(records).entries}
    taught_table = fit(records, lessons={"A": 4.0})
    taught = {e.name: e for e in taught_table.entries}
    assert abs(taught["A"].power - plain["A"].power) < 1e-9       # la potenza misurata non cambia
    assert abs(taught["A"].margin - plain["A"].margin) < 1e-9     # e nemmeno il suo margine
    assert taught["A"].correction > plain["A"].correction + 1.0   # la correzione del bot sì


def test_card_margin_is_not_inflated_by_the_phases():
    from tm_sim.card_power import PHASE_NAMES
    rng = random.Random(6)
    with_phases, without = [], []
    for g in range(1500):
        for seat in (1, 2):
            cards = [c for c in "ABCD" if rng.random() < 0.5]
            phases = [rng.randrange(len(PHASE_NAMES)) for _ in cards]
            score = 50 + rng.gauss(0, 3)
            with_phases.append(PlayerRecord(f"g{g}", seat, "", [], cards, score, 50.0, phases=phases))
            without.append(PlayerRecord(f"g{g}", seat, "", [], cards, score, 50.0))
    a = {e.name: e for e in fit(with_phases).entries}["A"]
    b = {e.name: e for e in fit(without).entries}["A"]
    assert a.margin < 1.3 * b.margin
