"""Test della scelta del pagamento, dei riconoscimenti da difendere e della vendita di brevetti."""

from tm_sim import heuristics as h
from tm_sim.actions import (
    PAY_NO_METALS,
    Action,
    ActionType,
    exact_metals,
    parse_metals,
)
from tm_sim.bots import RuleBot
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.game import Game
from tm_sim.milestones import points_from_scores
from tm_sim.state import MAX_OXYGEN, MAX_TEMPERATURE, Resource

MC, STEEL, TITANIUM, HEAT = (Resource.MEGACREDITS, Resource.STEEL, Resource.TITANIUM,
                             Resource.HEAT)


def new_game(hand: tuple[str, ...] = (), in_play: tuple[str, ...] = (), players: int = 2):
    game = Game(["Alice", "Bob", "Carla"][:players], cards=[])
    alice = game.state.players[0]
    alice.hand = [CARDS_BY_NAME[c] for c in hand]
    alice.played = [CARDS_BY_NAME[c] for c in in_play]
    return game, alice


def plays(game: Game, card: str) -> list[Action]:
    return [a for a in game.legal_actions() if a.type is ActionType.PLAY_CARD and a.card == card]


def near_the_end(game: Game) -> None:
    """Manca un solo oceano: è l'ultima generazione (secondo le stime del bot)."""
    planet = game.state.planet
    planet.temperature, planet.oxygen, planet.oceans = MAX_TEMPERATURE, MAX_OXYGEN, 8


# --- Scelta del pagamento ---------------------------------------------------

def test_building_card_can_be_paid_with_any_amount_of_steel():
    game, alice = new_game(hand=("Mine",))
    alice.resources[MC], alice.resources[STEEL] = 10, 2
    # Mine costa 4: 2 acciaio (il solito), 1 acciaio + 2 M€, oppure 4 M€.
    assert [a.payment for a in plays(game, "Mine")] == [None, exact_metals(1, 0),
                                                         exact_metals(0, 0)]
    game.apply(Action(ActionType.PLAY_CARD, "Mine", payment=exact_metals(0, 0)))
    assert alice.resources[STEEL] == 2 and alice.resources[MC] == 6


def test_paying_with_metals_is_still_the_default():
    game, alice = new_game(hand=("Mine",))
    alice.resources[MC], alice.resources[STEEL] = 10, 2
    game.apply(Action(ActionType.PLAY_CARD, "Mine"))
    assert alice.resources[STEEL] == 0 and alice.resources[MC] == 10


def test_no_choice_without_metals_or_without_enough_money():
    game, alice = new_game(hand=("Mine",))
    alice.resources[MC] = 10
    assert [a.payment for a in plays(game, "Mine")] == [None]          # niente acciaio
    alice.resources[MC], alice.resources[STEEL] = 1, 2
    assert [a.payment for a in plays(game, "Mine")] == [None]          # senza acciaio non basta


def test_card_with_both_tags_offers_every_combination():
    game, alice = new_game(hand=("Space Elevator",))
    alice.resources[MC], alice.resources[STEEL], alice.resources[TITANIUM] = 30, 3, 3
    payments = [a.payment for a in plays(game, "Space Elevator")]
    assert payments[0] is None and len(payments) == 16          # 4 × 4 combinazioni
    assert {exact_metals(0, 0), exact_metals(3, 0), exact_metals(0, 3)} <= set(payments)
    assert exact_metals(3, 3) not in payments                   # è già il modo solito (None)
    game.apply(Action(ActionType.PLAY_CARD, "Space Elevator", payment=exact_metals(3, 0)))
    assert alice.resources[TITANIUM] == 3 and alice.resources[STEEL] == 0


def test_card_actions_can_be_paid_with_any_amount_of_metal():
    game, alice = new_game(in_play=("Aquifer Pumping",))
    alice.resources[MC], alice.resources[STEEL] = 20, 4
    options = {a.payment for a in game.legal_actions() if a.card == "Aquifer Pumping"}
    assert options == {None, exact_metals(3, 0), exact_metals(2, 0), exact_metals(1, 0),
                       exact_metals(0, 0)}
    game.apply(Action(ActionType.CARD_ACTION, "Aquifer Pumping", target="0",
                      payment=exact_metals(0, 0)))
    assert alice.resources[STEEL] == 4 and alice.resources[MC] == 12


# --- Pagamento esatto: quanto acciaio e quanto titanio ----------------------

def options_for(game: Game, action: Action) -> list[tuple[int, int, int]]:
    """(M€, acciaio, titanio) di ogni modo di pagare."""
    return [(p.megacredits, p.steel, p.titanium) for _, p in game.metal_payment_options(action)]


def test_bots_get_every_amount_too():
    game, alice = new_game(hand=("Space Station",))
    alice.resources[MC], alice.resources[TITANIUM] = 20, 3
    assert [a.payment for a in plays(game, "Space Station")] == [
        None, exact_metals(0, 2), exact_metals(0, 1), exact_metals(0, 0)]


def test_every_amount_of_titanium_can_be_chosen():
    # Il caso del regolamento: costa 10, ho 3 titanio → 1+3, 4+2, 7+1 oppure 10.
    game, alice = new_game(hand=("Space Station",))
    alice.resources[MC], alice.resources[TITANIUM] = 20, 3
    play = Action(ActionType.PLAY_CARD, "Space Station")
    assert options_for(game, play) == [(1, 0, 3), (4, 0, 2), (7, 0, 1), (10, 0, 0)]
    game.apply(Action(ActionType.PLAY_CARD, "Space Station", payment=exact_metals(0, 1)))
    assert alice.resources[TITANIUM] == 2 and alice.resources[MC] == 13


def test_exact_payment_skips_useless_metal_and_what_you_cannot_afford():
    game, alice = new_game(hand=("Space Station",))
    alice.resources[MC], alice.resources[TITANIUM] = 2, 5
    # Con 2 M€ servono almeno 3 titanio (9 + 1 M€); 4 titanio (12) coprono tutto,
    # 5 sarebbero uno spreco: anche senza il quinto il costo è già pagato.
    assert options_for(game, Action(ActionType.PLAY_CARD, "Space Station")) == [
        (0, 0, 4), (1, 0, 3)]
    try:
        game.apply(Action(ActionType.PLAY_CARD, "Space Station", payment=exact_metals(0, 5)))
    except ValueError:
        pass
    else:
        raise AssertionError("5 titanio per una carta da 10 non è una mossa legale")


def test_steel_and_titanium_together():
    game, alice = new_game(hand=("Space Elevator",))        # 27, edificio + spazio
    alice.resources[MC], alice.resources[STEEL], alice.resources[TITANIUM] = 30, 2, 2
    options = options_for(game, Action(ActionType.PLAY_CARD, "Space Elevator"))
    assert options[0] == (17, 2, 2) and options[-1] == (27, 0, 0) and len(options) == 9
    game.apply(Action(ActionType.PLAY_CARD, "Space Elevator", payment=exact_metals(1, 2)))
    assert (alice.resources[MC], alice.resources[STEEL], alice.resources[TITANIUM]) == (11, 1, 0)


def test_exact_payment_for_card_actions():
    game, alice = new_game(in_play=("Aquifer Pumping",))     # azione: 8 M€, acciaio sì
    alice.resources[MC], alice.resources[STEEL] = 20, 4
    base = Action(ActionType.CARD_ACTION, "Aquifer Pumping", target="0")
    assert options_for(game, base) == [(0, 4, 0), (2, 3, 0), (4, 2, 0), (6, 1, 0), (8, 0, 0)]
    game.apply(Action(ActionType.CARD_ACTION, "Aquifer Pumping", target="0",
                      payment=exact_metals(1, 0)))
    assert alice.resources[STEEL] == 3 and alice.resources[MC] == 14


def test_parse_metals():
    assert parse_metals(exact_metals(2, 3)) == (2, 3)
    assert parse_metals(None) is None and parse_metals(PAY_NO_METALS) is None


# --- Riconoscimenti da difendere --------------------------------------------

def test_points_from_scores():
    assert points_from_scores({"A": 5, "B": 3}) == {"A": 5, "B": 0}
    assert points_from_scores({"A": 5, "B": 5}) == {"A": 5, "B": 5}
    assert points_from_scores({"A": 5, "B": 3, "C": 1}) == {"A": 5, "B": 2, "C": 0}


def test_award_loss_only_when_spending_costs_the_award():
    game, alice = new_game()
    bob = game.state.players[1]
    near_the_end(game)
    alice.resources[STEEL], bob.resources[STEEL] = 5, 4
    assert h.award_loss(game, alice, {STEEL: 2}) == 0       # Miner non finanziato
    game.state.funded_awards.append("Miner")
    assert h.award_loss(game, alice, {STEEL: 2}) > 0        # 3 contro 4: Bob vincerebbe
    bob.resources[STEEL] = 0
    assert h.award_loss(game, alice, {STEEL: 2}) == 0       # resto prima comunque


def test_award_is_ignored_far_from_the_end():
    game, alice = new_game()
    game.state.funded_awards.append("Miner")
    alice.resources[STEEL], game.state.players[1].resources[STEEL] = 5, 4
    assert h.award_loss(game, alice, {STEEL: 2}) == 0       # inizio partita: troppo presto


def test_bot_keeps_steel_to_win_miner():
    game, alice = new_game(hand=("Mine",))
    near_the_end(game)
    game.state.funded_awards.append("Miner")
    alice.resources[MC], alice.resources[STEEL] = 10, 2
    game.state.players[1].resources[STEEL] = 1
    bot = RuleBot(1)
    paid_with_steel = Action(ActionType.PLAY_CARD, "Mine")
    kept_steel = Action(ActionType.PLAY_CARD, "Mine", payment=exact_metals(0, 0))
    assert bot.score(game, alice, kept_steel) > bot.score(game, alice, paid_with_steel)


def test_bot_keeps_heat_to_win_thermalist():
    game, alice = new_game()
    near_the_end(game)
    game.state.planet.temperature = MAX_TEMPERATURE - 2     # c'è ancora un grado da alzare
    alice.resources[HEAT] = 10
    game.state.players[1].resources[HEAT] = 5
    bot = RuleBot(1)
    convert = Action(ActionType.CONVERT_HEAT)
    assert bot.base_score(game, alice, convert) == bot.ALWAYS_GOOD   # nessun riconoscimento
    game.state.funded_awards.append("Thermalist")
    assert bot.base_score(game, alice, convert) < 0      # 2 contro 5: perderei Thermalist


# --- Vendita di brevetti -----------------------------------------------------

def test_selling_patents_one_card_at_a_time():
    game, alice = new_game(hand=("Mine", "Lichen", "Heather"))
    alice.resources[MC] = 0
    game.apply(Action(ActionType.SELL_PATENTS))
    choices = game.legal_actions()
    assert {a.type for a in choices} == {ActionType.SELL_CARD}       # almeno una carta
    game.apply(Action(ActionType.SELL_CARD, "Lichen"))
    assert ActionType.STOP_SELLING in {a.type for a in game.legal_actions()}
    game.apply(Action(ActionType.SELL_CARD, "Heather"))
    game.apply(Action(ActionType.STOP_SELLING))
    assert [c.name for c in alice.hand] == ["Mine"]
    assert alice.resources[MC] == 2
    assert game.actions_this_turn == 1                              # una sola azione in tutto
    assert {c.name for c in game.discard_pile} == {"Lichen", "Heather"}
    assert ("Alice", "Lichen", "venduta", 1) in game.card_log


def test_selling_the_last_card_ends_the_sale():
    game, alice = new_game(hand=("Mine",))
    game.apply(Action(ActionType.SELL_PATENTS))
    game.apply(Action(ActionType.SELL_CARD, "Mine"))
    assert not game.selling and not alice.hand
    assert ActionType.END_TURN in {a.type for a in game.legal_actions()}


def test_no_selling_with_an_empty_hand():
    game, _ = new_game()
    assert ActionType.SELL_PATENTS not in {a.type for a in game.legal_actions()}


def test_bot_sells_useless_cards_to_play_a_great_one():
    # Arctic Algae vuole temperatura ≤ -12 °C, e qui fa già 0 °C: non si giocherà mai.
    game, alice = new_game(hand=("Lake Marineris", "Arctic Algae"))
    game.state.planet.temperature = 0                  # Lake Marineris (2 oceani) si può giocare
    price = game.card_cost(alice, CARDS_BY_NAME["Lake Marineris"])
    alice.resources[MC] = price - 1                     # manca 1 M€
    plan = h.sell_plan(game, alice)
    assert plan is not None and plan[0] == ["Arctic Algae"]
    bot = RuleBot(1)
    assert bot.choose(game, game.legal_actions()) == Action(ActionType.SELL_PATENTS)


def test_bot_does_not_sell_without_a_reason():
    game, alice = new_game(hand=("Arctic Algae",))
    game.state.planet.temperature = 0
    alice.resources[MC] = 5
    assert h.sell_plan(game, alice) is None             # non serve a giocare niente


def test_bot_sells_everything_in_the_last_generation():
    game, alice = new_game(hand=("Mine", "Arctic Algae"))
    planet = game.state.planet
    planet.temperature, planet.oxygen, planet.oceans = MAX_TEMPERATURE, MAX_OXYGEN, 9
    alice.resources[MC] = 0                             # non può più giocare niente
    plan = h.sell_plan(game, alice)
    assert plan is not None and set(plan[0]) == {"Mine", "Arctic Algae"}
    bot = RuleBot(1)
    assert bot.choose(game, game.legal_actions()) == Action(ActionType.SELL_PATENTS)
    game.apply(Action(ActionType.SELL_PATENTS))
    while game.selling:
        game.apply(bot.choose(game, game.legal_actions()))
    assert not alice.hand and alice.resources[MC] == 2
