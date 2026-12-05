"""Il copilota segue una partita "vera" (un'altra partita del simulatore, giocata dai bot)
conoscendo SOLO ciò che si vede al tavolo: alla fine le due partite devono coincidere."""


import pytest

from tm_sim.actions import ActionType
from tm_sim.bots import RuleBot
from tm_sim.copilot import Copilot, CopilotError, normalize, search
from tm_sim.game import Game, Phase, Setup
from tm_sim.gui.logic import HUMAN
from tm_sim.state import Resource

NAMES = ["Rosso", HUMAN, "Verde", "Blu", "Nero"]
ME = 1


def zone_cards(game: Game, zone: str, owner: int):
    if zone == "revealed":
        return game.revealed
    return getattr(game.state.players[owner], zone)


def tell_my_cards(copilot: Copilot, real: Game) -> None:
    """Quello che vedi tu: le carte nelle tue zone (anche in un altro ordine)."""
    unknown = copilot.unknown_cards()
    if not unknown:
        return
    answer = {}
    for zone in dict.fromkeys(z for z, _, _ in unknown):
        slots = [(z, o, s) for z, o, s in unknown if z == zone]
        real_names = [c.name for c in zone_cards(real, zone, ME)]
        known = {c.name for i, c in enumerate(zone_cards(copilot.game, zone, ME))
                 if (zone, ME, i) not in slots}
        missing = [n for n in real_names if n not in known]
        assert len(missing) == len(slots), (zone, real_names, known)
        answer.update(zip(slots, missing))
    copilot.reveal(answer)
    assert not copilot.unknown_cards()


def play_mirrored(seed: int, me_bot=None, check_every_step: bool = True):
    real = Game(NAMES, seed=seed, setup=Setup.PRELUDE, draft=True)
    real.current = ME
    bots = {i: RuleBot(seed * 10 + i) for i in range(len(NAMES))}
    if me_bot is not None:
        bots[ME] = me_bot
    copilot = Copilot(NAMES, ME, seed=seed + 1000)
    steps = 0
    while not real.is_over():
        steps += 1
        assert steps < 5000
        who = real.current
        assert copilot.game.current == who, (steps, real.phase, copilot.game.phase)
        if who == ME:
            tell_my_cards(copilot, real)
            action = bots[ME].choose(real, real.legal_actions())
            apply_both(real, copilot, action, copilot.apply)
            continue
        need = copilot.opponent_needs()
        action = bots[who].choose(real, real.legal_actions())
        if need == "segreta":
            real.apply(action)
            copilot.secret_step()
        elif need == "inizio":
            real.apply(action)
            bought = 0
            while real.current == who and real.phase is Phase.SETUP:
                more = bots[who].choose(real, real.legal_actions())
                if more.type is ActionType.BUY_CARDS:
                    bought = len(more.cards)
                real.apply(more)
            copilot.opponent_start(action.card, bought)
        elif need == "compra":
            real.apply(action)
            copilot.opponent_buys(len(action.cards))
        elif need == "pesca":
            real.apply(action)
            copilot.opponent_draw_choice(action.type is ActionType.BUY_CARD)
        elif need == "vende":
            sold = 0
            while real.selling and real.current == who:
                if action.type is ActionType.SELL_CARD:
                    sold += 1
                real.apply(action)
                if real.selling and real.current == who:
                    action = bots[who].choose(real, real.legal_actions())
            copilot.opponent_sells(sold)
        elif need == "preludio":
            real.apply(action)
            options = copilot.prelude_options(action.card)
            assert action in options, (action, options)
            copilot.opponent_prelude(action)
        elif action.type is ActionType.PLAY_CARD:
            real.apply(action)
            options = [a for a, _ in copilot.card_options(action.card)]
            assert action in options, (action, options, copilot.why_not(action.card))
            copilot.opponent_plays(action)
        else:
            apply_both(real, copilot, action, copilot.apply_like)
        if check_every_step:
            assert_same_public_state(real, copilot.game)
    return real, copilot


def apply_both(real, copilot, action, apply) -> None:
    if copilot.needs_reveal_result(action):
        player = real.current_player
        before = player.card_resources.get(action.card, 0)
        real.apply(action)
        copilot.apply_revealing(action, player.card_resources.get(action.card, 0) > before)
    else:
        real.apply(action)
        apply(action)


def assert_same_public_state(real: Game, mirror: Game) -> None:
    assert real.state.generation == mirror.state.generation
    assert real.phase == mirror.phase
    planet, other = real.state.planet, mirror.state.planet
    assert (planet.temperature, planet.oxygen, planet.oceans) == (
        other.temperature, other.oxygen, other.oceans)
    for a, b in zip(real.state.players, mirror.state.players):
        assert a.terraform_rating == b.terraform_rating, (a.name, real.move_count)
        assert a.resources == b.resources, (a.name, a.resources, b.resources)
        assert a.production == b.production, (a.name, a.production, b.production)
        assert [c.name for c in a.played] == [c.name for c in b.played], (a.name, [c.name for c in a.played][-3:], [c.name for c in b.played][-3:])
        assert len(a.hand) == len(b.hand), (a.name, len(a.hand), len(b.hand))
        assert a.card_resources == b.card_resources, (a.name, a.card_resources, b.card_resources)
    for sid, space in real.state.board.spaces.items():
        assert space.tile == mirror.state.board.spaces[sid].tile, sid


@pytest.mark.parametrize("seed", [1, 2])
def test_copilot_follows_a_whole_game_from_what_is_visible(seed):
    real, copilot = play_mirrored(seed)
    assert copilot.is_over()
    assert_same_public_state(real, copilot.game)
    assert [p.final_score() if hasattr(p, "final_score") else None for p in real.state.players] != None
    assert real.scores() == copilot.game.scores()
    # La mia mano, alla fine, è proprio quella vera.
    assert sorted(c.name for c in real.state.players[ME].hand) == sorted(
        c.name for c in copilot.human.hand)
    # Le tessere hanno la loro storia.
    assert copilot.tiles


def test_undo_and_save_rebuild_the_same_game(tmp_path):
    real = Game(NAMES, seed=5, setup=Setup.PRELUDE, draft=True)
    copilot = Copilot(NAMES, ME, seed=77, save_path=tmp_path / "p.json")
    tell_my_cards(copilot, real)
    assert copilot.human.corporation_choices[0].name == real.state.players[ME].corporation_choices[0].name
    before = [c.name for c in copilot.human.drafted]
    first = copilot.game.legal_actions()[0]
    copilot.apply(first)
    assert copilot.human.corporation is not None
    copilot.undo()
    assert copilot.human.corporation is None
    assert [c.name for c in copilot.human.drafted] == before      # le carte dette restano
    copilot.apply(first)
    again = Copilot.load(tmp_path / "p.json")
    assert again.human.corporation.name == copilot.human.corporation.name
    assert [c.name for c in again.human.drafted] == before


def test_wrong_inputs_are_explained_and_change_nothing():
    copilot = Copilot(NAMES, ME, seed=3)
    real = Game(NAMES, seed=4, setup=Setup.PRELUDE, draft=True)
    tell_my_cards(copilot, real)
    mine = copilot.human.drafted[0].name
    slots = len(copilot.steps)
    with pytest.raises(CopilotError):
        copilot.reveal({("hand", ME, 0): "Carta che non esiste"})
    with pytest.raises(CopilotError):          # una corporazione al posto di una carta
        copilot.reveal({("drafted", ME, 0): "Tharsis Republic"})
    assert len(copilot.steps) == slots and copilot.human.drafted[0].name == mine


def test_fixing_numbers():
    copilot = Copilot(NAMES, ME, seed=3)
    copilot.fix(0, "risorsa", "PLANTS", 7)
    copilot.fix(0, "produzione", "HEAT", 3)
    copilot.fix(0, "tr", "", 25)
    p = copilot.game.state.players[0]
    assert p.resources[Resource.PLANTS] == 7 and p.production[Resource.HEAT] == 3
    assert p.terraform_rating == 25
    copilot.undo()          # annulla l'ultima correzione (il TR)
    assert copilot.game.state.players[0].terraform_rating == 20
    assert copilot.game.state.players[0].resources[Resource.PLANTS] == 7


def test_search_and_names():
    assert normalize("  arctic   ALGAE ") == "Arctic Algae"
    assert search("earth cat", ["Earth Catapult", "Earth Office", "Catapult Earth"])[:1] == ["Earth Catapult"]
    assert search("", ["A", "B"]) == ["A", "B"]


def test_the_ai_suggests_a_legal_move():
    copilot = Copilot(NAMES, ME, seed=9, simulations=20)
    real = Game(NAMES, seed=10, setup=Setup.PRELUDE, draft=True)
    tell_my_cards(copilot, real)
    suggestion = copilot.suggest()
    assert suggestion in copilot.game.legal_actions()


def test_fixing_an_opponents_hand_size(tmp_path):
    other = (ME + 1) % len(NAMES)
    copilot = Copilot(NAMES, ME, seed=3)
    copilot.save_path = tmp_path / "p.json"
    copilot.fix(other, "mano", "", 5)
    assert len(copilot.game.state.players[other].hand) == 5
    copilot.fix(other, "mano", "", 2)
    assert len(copilot.game.state.players[other].hand) == 2
    copilot.save()
    again = Copilot.load(copilot.save_path)
    assert [c.name for c in again.game.state.players[other].hand] == \
        [c.name for c in copilot.game.state.players[other].hand]
    with pytest.raises(CopilotError):
        copilot.fix(ME, "mano", "", 3)


def test_the_public_copy_has_no_way_to_play_a_full_game(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("prepara_github", "tools/prepara_github.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.export(tmp_path / "pub")
    pub = tmp_path / "pub"
    assert not (pub / "play.py").exists() and not (pub / "tm_sim/gui/play_box.py").exists()
    assert not (pub / "risultati").exists()
    readme = (pub / "README.md").read_text(encoding="utf-8")
    assert "python play.py" not in readme and "Gioca contro l'IA**" not in readme
    assert '"play"' not in (pub / "pyproject.toml").read_text(encoding="utf-8")
    assert (pub / "tm_sim/describe.py").exists() and (pub / "tm_sim/copilot.py").exists()


def test_the_public_copy_keeps_the_git_folder(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("prepara_github", "tools/prepara_github.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    (tmp_path / "pub" / ".git").mkdir(parents=True)
    (tmp_path / "pub" / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (tmp_path / "pub" / "play.py").write_text("vecchio")
    tool.export(tmp_path / "pub")
    assert (tmp_path / "pub" / ".git" / "HEAD").exists()
    assert not (tmp_path / "pub" / "play.py").exists()
