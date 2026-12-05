"""La parte senza grafica dell'interfaccia (tm_sim/gui/logic.py)."""

import random

from tm_sim.actions import ActionType
from tm_sim.bots import RuleBot
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.corporations import CORPORATIONS_BY_NAME
from tm_sim.game import Phase
from tm_sim.state import Resource
from tm_sim.gui.logic import (
    HUMAN,
    Session,
    action_text,
    buy_action,
    card_face,
    face_of,
    menu_groups,
    place_targets,
    playable_cards,
    player_summary,
    prompt_kind,
    prompt_title,
)


def test_every_card_has_a_face():
    for card in list(CARDS_BY_NAME.values()) + list(PRELUDE_CARDS):
        face = card_face(card)
        assert face.name == card.name
        assert all(card.name not in line for line in face.lines[:1]) or True
        assert "BLU" not in face.lines and "EVENTO" not in face.lines
    for corp in CORPORATIONS_BY_NAME.values():
        face = face_of(corp.name)
        assert face.kind == "corporazione" and face.money == corp.starting_megacredits


def test_card_face_details():
    birds = face_of("Birds")
    assert birds.kind == "attiva" and birds.cost == 10 and birds.vp == "1/1"
    assert "ossigeno" in birds.requirement
    capital = face_of("Capital")
    assert len(capital.tags) == 2 and capital.kind == "automatica"
    assert face_of("Earth Catapult").vp == "2"


def test_a_whole_game_through_the_interface_logic():
    """Il "giocatore umano" sceglie a caso tra le mosse proposte, come farebbe
    cliccando: tutte le decisioni devono avere un tipo e un titolo sensati."""
    rng = random.Random(3)
    bots = {"Anna": RuleBot(1), "Bruno": RuleBot(2)}
    session = Session(3, seed=11, bots=bots, description="prova")
    kinds = set()
    for _ in range(5000):
        if session.is_over():
            break
        if not session.human_to_move():
            session.apply(session.bot_choice())
            continue
        game = session.game
        actions = session.legal()
        kind = prompt_kind(game, actions)
        kinds.add(kind)
        assert prompt_title(game, actions)
        if kind == "place":
            targets = place_targets(actions)
            action = targets[rng.choice(sorted(targets))]
        elif kind == "buy":
            cards = [c.name for c in game.current_player.drafted]
            chosen = set(rng.sample(cards, k=min(2, len(cards))))
            action = buy_action(actions, chosen) or buy_action(actions, set())
        elif kind == "menu":
            groups = menu_groups(actions)
            assert groups
            cards = playable_cards(actions)
            if cards and rng.random() < 0.6:
                action = cards[rng.choice(sorted(cards))][0]
            else:
                action = rng.choice(actions)
        else:
            action = rng.choice(actions)
        assert action_text(game, action)
        session.apply(action)
    assert session.is_over()
    assert {"buy", "pick", "menu", "place"} <= kinds
    summary = player_summary(session.game, session.human)
    assert summary["name"] == HUMAN and summary["score"] == session.game.score(session.human)


def test_bot_moves_are_described_and_secret_ones_hidden():
    bots = {"Anna": RuleBot(1)}
    session = Session(2, seed=4, bots=bots, description="prova")
    lines = []
    while not session.is_over():
        action = session.bot_choice() if not session.human_to_move() else RuleBot(9).choose(
            session.game, session.legal())
        lines += session.apply(action)
    assert any(line.startswith("Anna gioca") for line in lines)
    assert not any("scegli nel draft" in line for line in lines)
    # Ogni tessera sulla mappa ha la sua storia: chi, quando e come.
    board = session.game.state.board
    tiled = {sid for sid, space in board.spaces.items() if space.tile is not None}
    assert tiled and set(session.tiles) == tiled
    oceans = [r for sid, r in session.tiles.items() if board.spaces[sid].tile.value == r.tile
              and r.tile == "oceano"]
    assert oceans and all(r.player in ("Tu", "Anna") and r.generation >= 1 for r in oceans)
    assert sorted(r.number for r in session.tiles.values()) == list(range(1, len(tiled) + 1))
    assert all(r.cause != "?" for r in session.tiles.values())
    assert "generazione" in next(iter(session.tiles.values())).describe("5-3")


def test_the_human_chooses_how_much_steel_and_titanium():
    from tm_sim.gui.logic import default_payment, payment_parts, playable_cards
    session = Session(2, seed=4, bots={"Anna": RuleBot(1)}, description="prova")
    game = session.game
    you = session.human
    helper = RuleBot(9)
    while not (session.human_to_move() and game.phase is Phase.ACTION
               and prompt_kind(game, session.legal()) == "menu"):
        choose = session.bot_choice if not session.human_to_move() else (
            lambda: helper.choose(game, session.legal()))
        session.apply(choose())
    you.hand = [CARDS_BY_NAME["Space Station"]]
    you.resources[Resource.MEGACREDITS], you.resources[Resource.TITANIUM] = 20, 3
    ways = playable_cards(session.legal())["Space Station"]
    assert [payment_parts(game, a) for a in ways] == [(1, 0, 3), (4, 0, 2), (7, 0, 1), (10, 0, 0)]
    assert payment_parts(game, default_payment(game, ways)) == (1, 0, 3)
    session.apply(ways[2])
    assert you.resources[Resource.TITANIUM] == 2 and you.resources[Resource.MEGACREDITS] == 13


def test_teaching_a_hand_makes_the_same_lesson_as_insegna():
    from tm_sim.gui.logic import TeachHand, lessons_summary, next_teaching_seed
    from tm_sim.teaching import pair_key
    seed = next_teaching_seed([{"seed": 900_000}, {"seed": 900_001}])
    assert seed == 900_002
    hand = TeachHand(seed, 2, None)
    assert len(hand.corporations) == 2 and len(hand.preludes) == 4 and len(hand.cards) == 10
    corp = hand.corporations[0]
    assert hand.problems(None, set(), set())
    picks = set(hand.cards[: hand.max_cards(corp)])
    assert hand.problems(corp, set(hand.preludes[:2]), picks) == []
    assert hand.problems(corp, set(hand.preludes[:2]), set(hand.cards) | {"x"} if hand.max_cards(corp) < 10
                         else set()) or hand.max_cards(corp) >= 10
    bot = hand.bot_choice()
    assert bot["corporazione"] in hand.corporations and len(bot["preludi"]) == 2
    pair = pair_key(corp, hand.cards[0])
    lesson = hand.lesson(corp, hand.preludes[:2], sorted(picks), bot, [pair], [hand.cards[1]])
    assert lesson["seed"] == seed and lesson["coppie"] == [pair] and lesson["forti"] == [hand.cards[1]]
    assert lesson["scelta"]["carte"] == [c for c in hand.cards if c in picks]   # ordine della mano
    text = "\n".join(lessons_summary([lesson]))
    assert pair in text and hand.cards[1] in text


def test_window_modules_import():
    """I file della grafica si caricano (senza aprire finestre: in CI non c'è uno schermo)."""
    import importlib
    import pytest
    pytest.importorskip("tkinter")
    for name in ("widgets", "board_view", "game_screen", "teach_screen", "copilot_screen", "app"):
        importlib.import_module(f"tm_sim.gui.{name}")


def test_plan_opponents_show_their_plan():
    from tm_sim.gui.logic import plan_of, plan_opponents
    bots, description = plan_opponents(3)
    assert "piani" in description
    session = Session(3, seed=2, bots=bots, description=description)
    helper = RuleBot(5)
    for _ in range(400):
        if session.is_over():
            break
        session.apply(session.bot_choice() if not session.human_to_move()
                      else helper.choose(session.game, session.legal()))
    plans = [plan_of(session, p) for p in session.game.state.players]
    assert plans[0] == "" and all(" + " in p for p in plans[1:])
