"""Il bot a piani: legge i temi, sceglie un piano coerente con la mano, gioca."""

from simulate import play_game
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.game import Game, Setup
from tm_sim.plans import PlanBot, load_themes


def test_themes_file_is_complete():
    themes, pairs = load_themes()
    assert {"scienza", "giove", "terra", "piante", "città", "calore", "animali", "spazio",
            "edifici", "terraformazione"} <= set(themes)
    assert themes["terra"]["Point Luna"] == 3.0 and pairs[("giove", "spazio")] == 2
    assert all(a in themes and b in themes for a, b in pairs)


def test_the_plan_follows_the_hand_and_point_luna_loves_earth_cards():
    game = Game(["A", "B"], seed=3, setup=Setup.PRELUDE, draft=True)
    me = game.state.players[0]
    bot = PlanBot(1)
    earth = ["Earth Catapult", "Pets", "Imported Hydrogen", "Sponsors", "Earth Office", "Cartel"]
    me.drafted = [CARDS_BY_NAME[n] for n in earth] + me.drafted[len(earth):]
    assert "terra" in bot.plan_of(game, me)
    with_earth = bot.corporation_bonus(me, "Point Luna")
    me.drafted = [CARDS_BY_NAME[n] for n in ("Mine", "Strip Mine", "Algae", "Moss")]
    assert with_earth > bot.corporation_bonus(me, "Point Luna") >= 0


def test_plan_bots_play_whole_games():
    bots = {f"P{i}": PlanBot(i, plan_strength=0.5) for i in range(4)}
    game = play_game(bots, seed=8)
    assert game.is_over()
    plans = {bots[p.name].describe_plan(game, p) for p in game.state.players}
    assert all(" + " in p for p in plans)


def test_learning_inside_plans_gives_card_theme_values():
    import learn_piani
    from tm_sim.card_power import fit
    from tm_sim.plans import plan_cards, plan_prior
    general = ({}, {}, {})
    records = []
    for seed in range(3):
        records += learn_piani.play_plan_game(seed, 4, general, {}, 0, 0.0)
    assert all(len(r.card_plans) == len(r.cards) and len(r.plan) == 2 for r in records)
    table = fit(records, plan_cards=plan_cards(), plan_prior=plan_prior())
    learned = table.plan_corrections()
    assert learned and all("|" in k for k in learned)
    assert any(e.kind == "tema" for e in table.entries)


def test_learned_plan_values_replace_the_stars():
    game = Game(["A", "B"], seed=5, setup=Setup.PRELUDE, draft=True)
    me = game.state.players[0]
    plain = PlanBot(2, plan="scienza+città")
    taught = PlanBot(2, plan="scienza+città", plan_power={"Research Outpost|scienza": 4.0})
    assert taught.plan_bonus(game, me, "Research Outpost") > plain.plan_bonus(game, me, "Research Outpost")


def test_built_production_supports_a_theme_and_pace_follows_the_lead():
    from tm_sim.actions import Action, ActionType
    from tm_sim.plans import built_support, global_steps
    from tm_sim.state import Resource
    game = Game(["A", "B"], seed=6, setup=Setup.PRELUDE, draft=True)
    me, other = game.state.players
    me.production[Resource.STEEL] = 4
    assert built_support(me, game.state.board)["edifici"] == 6.0
    asteroid = Action(ActionType.ASTEROID)
    assert global_steps(game, me, asteroid) == 1
    bot = PlanBot(3, pace=1.0)
    game.state.generation = 5
    other.terraform_rating += 15           # lui è molto avanti: io rallento
    assert bot.pace_bonus(game, me, asteroid) < 0
    assert bot.pace_bonus(game, other, asteroid) > 0
