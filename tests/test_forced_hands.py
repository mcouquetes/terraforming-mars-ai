"""Mani forzate: mano iniziale imposta, comprata tutta, giocata il più possibile."""

from tm_sim.bots import RuleBot
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.game import Game, Phase, Setup, StartingHand

HAND = StartingHand("EcoLine", ("Donation", "Biofuels"),
                    ("Fish", "Birds", "Lichen", "Heather", "Comet", "Asteroid", "Mine",
                     "Research", "Satellites", "Pets"))


def forced_game(seed=3, hands=None, n=5, bonus=10.0):
    game = Game([f"P{i}" for i in range(n)], seed=seed, setup=Setup.PRELUDE, draft=True,
                forced_start=True, hands=hands)
    bots = {p.name: RuleBot(i, starting_hand_bonus=bonus) for i, p in enumerate(game.state.players)}
    return game, bots


def finish_setup(game, bots):
    while game.phase is Phase.SETUP:
        game.apply(bots[game.current_player.name].choose(game, game.legal_actions()))


def test_every_player_gets_one_corporation_two_preludes_ten_cards():
    game, _ = forced_game()
    for player in game.state.players:
        assert len(player.corporation_choices) == 1
        assert len(player.prelude_choices) == 2
        assert len(player.drafted) == 10


def test_imposed_hand_goes_to_its_seat_and_nothing_is_duplicated():
    game, bots = forced_game(hands={2: HAND})
    seat = game.state.players[2]
    assert seat.corporation_choices[0].name == "EcoLine"
    assert sorted(p.name for p in seat.prelude_choices) == ["Biofuels", "Donation"]
    assert [c.name for c in seat.drafted] == list(HAND.cards)
    others = [c.name for p in game.state.players if p is not seat for c in p.drafted]
    assert not set(others) & set(HAND.cards)
    assert not any(c.name in HAND.cards for c in game.deck)
    finish_setup(game, bots)
    assert seat.starting_hand == HAND.cards
    assert sorted(seat.starting_preludes) == ["Biofuels", "Donation"]


def test_everyone_buys_all_the_cards_they_can_afford():
    for seed in range(6):
        game, bots = forced_game(seed)
        finish_setup(game, bots)
        for player in game.state.players:
            expected = min(10, player.corporation.starting_megacredits // 3)
            assert len(player.starting_hand) == expected
            assert len(player.hand) >= expected


def test_the_only_choice_is_buying_everything():
    game, bots = forced_game()
    while game.phase is Phase.SETUP:
        actions = game.legal_actions()
        if actions[0].cards or len(game.current_player.drafted):
            if game.current_player.corporation is not None and not game.current_player.prelude_choices:
                sizes = {len(a.cards) for a in actions}
                assert len(sizes) == 1                      # nessuna scelta su quante
        game.apply(bots[game.current_player.name].choose(game, actions))


def test_bot_gets_a_bonus_for_starting_cards():
    from tm_sim.actions import Action, ActionType
    game, bots = forced_game(hands={0: HAND}, n=2)
    finish_setup(game, bots)
    player = game.state.players[0]
    action = Action(ActionType.PLAY_CARD, "Mine")
    plain = RuleBot(1).score(game, player, action)
    pushed = RuleBot(1, starting_hand_bonus=10.0).score(game, player, action)
    assert abs(pushed - plain - 10.0) < 1e-6


def test_starting_cards_are_not_sold_while_still_playable():
    from tm_sim import heuristics as h
    game, bots = forced_game(hands={0: HAND}, n=2)
    finish_setup(game, bots)
    player = game.state.players[0]
    plan = h._compute_sell_plan(game, player)
    sold = set(plan[0]) if plan else set()
    for name in sold & set(player.starting_hand):
        assert h.keep_value(game, player, CARDS_BY_NAME[name]) == 0


def test_normal_games_are_unchanged():
    game = Game(["A", "B"], seed=1, setup=Setup.PRELUDE, draft=True)
    assert all(len(p.corporation_choices) == 2 and len(p.prelude_choices) == 4
               for p in game.state.players)


def test_champion_test_games_rotate_the_seat():
    from mani_campione import test_games
    results = test_games(([100, 101], 100, HAND, 5, True,
                          {"random_corporation": True, "starting_hand_bonus": 10.0}))
    assert len(results) == 2
    for win, diff, position in results:
        assert 0.0 <= win <= 1.0 and 1 <= position <= 5


def test_forced_learning_records_the_starting_hand():
    from learn import play_learning_game
    hands = []
    played = play_learning_game(1, 7, 3, Setup.PRELUDE, {}, True, forced=True, hand_bonus=10.0,
                                hand_out=hands)
    assert len(played) == 3 and len(hands) == 3
    for hand, record in zip(hands, played):
        assert len(hand.preludes) == 2 and 7 <= len(hand.cards) <= 10
        assert hand.expected != 0.0
        assert hand.corporation == record.corporation and hand.score == record.score


def test_minimum_initial_buy():
    """Partite normali con "almeno 3 carte all'inizio": niente acquisti più piccoli,
    e il bot rispetta la regola anche se le carte non gli piacciono."""
    from tm_sim.bots import RuleBot
    from tm_sim.game import ActionType, Game, Phase, Setup
    for seed in range(4):
        game = Game(["A", "B", "C"], seed=seed, setup=Setup.PRELUDE, draft=True, min_start_cards=3)
        bot = RuleBot(seed)
        while game.phase is Phase.SETUP:
            actions = game.legal_actions()
            if actions[0].type is ActionType.BUY_CARDS:
                assert min(len(a.cards) for a in actions) == 3
                choice = bot.choose(game, actions)
                assert len(choice.cards) >= 3
            else:
                choice = bot.choose(game, actions)
            game.apply(choice)
        assert all(len(p.hand) >= 3 for p in game.state.players)
        # dopo l'inizio la regola non vale più: nella ricerca si può comprare 0 carte
        while game.phase is not Phase.RESEARCH or game.drafting:
            game.apply(bot.choose(game, game.legal_actions()))
            if game.is_over():
                break


def test_minimum_is_refused_when_breaking_it():
    import pytest
    from tm_sim.bots import RuleBot
    from tm_sim.game import Action, ActionType, Game, Setup
    game = Game(["A", "B"], seed=2, setup=Setup.PRELUDE, min_start_cards=3)
    bot = RuleBot(1)
    while game.legal_actions()[0].type is not ActionType.BUY_CARDS:
        game.apply(bot.choose(game, game.legal_actions()))
    with pytest.raises(ValueError):
        game.apply(Action(ActionType.BUY_CARDS, cards=()))
