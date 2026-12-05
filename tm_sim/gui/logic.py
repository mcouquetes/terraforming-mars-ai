"""La parte "senza grafica" dell'interfaccia: partita, avversari, descrizioni.

Tutto quello che qui sotto si può provare senza aprire finestre (vedi
tests/test_gui_logic.py). La grafica (Tkinter) sta negli altri file di questa
cartella e chiede a questo modulo cosa mostrare e cosa succede quando clicchi.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tm_sim.actions import Action, ActionCategory, ActionType, group_by_category, parse_metals
from tm_sim.bots import RuleBot
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.card_power import resolve_corrections
from tm_sim.cards import Card, CardType, Tag
from tm_sim.corporations import CORPORATIONS_BY_NAME, Corporation
from tm_sim.game import Game, Phase, Setup
from tm_sim.state import Resource

PRELUDES_BY_NAME = {p.name: p for p in PRELUDE_CARDS}

HUMAN = "Tu"
BOT_NAMES = ["Anna", "Bruno", "Carla", "Dario"]

# Un colore per posto al tavolo: tu sei sempre il primo.
PLAYER_COLORS = ["#e8c547", "#d9534f", "#5bc0de", "#5cb85c", "#b07cd8"]

RESOURCE_ORDER = [Resource.MEGACREDITS, Resource.STEEL, Resource.TITANIUM,
                  Resource.PLANTS, Resource.ENERGY, Resource.HEAT]
RESOURCE_SHORT = {Resource.MEGACREDITS: "M€", Resource.STEEL: "Acc", Resource.TITANIUM: "Tit",
                  Resource.PLANTS: "Pia", Resource.ENERGY: "Ene", Resource.HEAT: "Cal"}
RESOURCE_NAMES = {Resource.MEGACREDITS: "M€", Resource.STEEL: "acciaio",
                  Resource.TITANIUM: "titanio", Resource.PLANTS: "piante",
                  Resource.ENERGY: "energia", Resource.HEAT: "calore"}


# ---------------------------------------------------------------------------
# Le carte, viste come "facce" da disegnare
# ---------------------------------------------------------------------------

@dataclass
class CardFace:
    """Quello che si disegna su una carta."""
    name: str
    kind: str                     # "automatica", "attiva", "evento", "preludio", "corporazione"
    cost: int | None = None       # None: preludi e corporazioni
    tags: list[Tag] = field(default_factory=list)
    requirement: str = ""
    lines: list[str] = field(default_factory=list)
    vp: str = ""                  # "2", "1/2" (per risorse), "*" (dipende), "" (niente)
    money: int | None = None      # corporazioni: M€ di partenza


def _expand_tags(tags: dict[Tag, int]) -> list[Tag]:
    return [tag for tag, n in tags.items() for _ in range(n)]


def card_face(card: Card) -> CardFace:
    """La faccia di una carta progetto o di un preludio."""
    kind = {CardType.AUTOMATED: "automatica", CardType.ACTIVE: "attiva",
            CardType.EVENT: "evento", CardType.PRELUDE: "preludio"}[card.type]
    skip_prefixes = ("richiede ", "tag: ")
    skip_exact = {"EVENTO", "BLU", f"{card.victory_points} PV"}
    parts = card.describe().split(" | ")[1:]           # il primo pezzo è il nome (e il costo)
    lines = [p for p in parts if p not in skip_exact and not p.startswith(skip_prefixes)]
    vp = ""
    if card.victory_points:
        vp = str(card.victory_points)
    elif card.resource_vp:
        each, per = card.resource_vp
        vp = f"{each}/{per}" if per > 1 else f"{each}/1"
    elif card.vp_per_tag or card.vp_per_cities or card.vp_if_any_resource:
        vp = "*"
    return CardFace(name=card.name, kind=kind,
                    cost=None if card.type is CardType.PRELUDE else card.cost,
                    tags=_expand_tags(card.tags), requirement=card.requirements.describe(),
                    lines=lines, vp=vp)


def corporation_face(corp: Corporation) -> CardFace:
    lines = []
    if corp.production:
        lines.append("produzione: " + ", ".join(f"{n:+d} {RESOURCE_NAMES.get(r, r.value)}"
                                                for r, n in corp.production.items()))
    if corp.resources:
        lines.append("subito: " + ", ".join(f"{n} {RESOURCE_NAMES.get(r, r.value)}"
                                            for r, n in corp.resources.items()))
    if corp.description:
        lines.append(corp.description)
    return CardFace(name=corp.name, kind="corporazione", tags=_expand_tags(corp.tags),
                    lines=lines, money=corp.starting_megacredits)


def face_of(name: str) -> CardFace:
    """La faccia di qualunque elemento, dal nome."""
    if name in CORPORATIONS_BY_NAME:
        return corporation_face(CORPORATIONS_BY_NAME[name])
    if name in PRELUDES_BY_NAME:
        return card_face(PRELUDES_BY_NAME[name])
    return card_face(CARDS_BY_NAME[name])


# ---------------------------------------------------------------------------
# Gli avversari: sempre l'IA più forte che c'è
# ---------------------------------------------------------------------------

def strongest_opponents(n_players: int, draft: bool = True) -> tuple[dict, str]:
    """Gli avversari più forti disponibili: il bot valore campione con le correzioni
    più recenti; se manca il modello, il bot a regole con le correzioni; se mancano
    anche quelle, il bot a regole. Restituisce (nome -> bot, descrizione)."""
    names = BOT_NAMES[:n_players - 1]
    try:
        corrections = str(resolve_corrections("ultime", n_players, draft))
    except SystemExit:
        corrections = None
    try:
        from tm_sim.value import ValueBot, resolve_model
        model = str(resolve_model("ultimo", n_players, draft))
        bots = {name: ValueBot(seed=i + 1, model=model, card_power=corrections)
                for i, name in enumerate(names)}
        return bots, f"bot valore (il campione: {model})"
    except (SystemExit, ImportError, OSError) as problem:
        note = f" — modello non disponibile: {problem}"
    bots = {name: RuleBot(i + 1, card_power=corrections) for i, name in enumerate(names)}
    if corrections:
        return bots, f"bot a regole con le correzioni ({corrections}){note}"
    return bots, f"bot a regole (nessuna correzione trovata){note}"


PLAN_PACE = 0.5     # ritmo per distacco degli avversari a piani (vedi tm_sim/plans.py)


def plan_opponents(n_players: int, draft: bool = True) -> tuple[dict, str]:
    """Avversari che seguono un PIANO ciascuno (tm_sim/plans.py): il bot valore
    campione sopra il bot a piani; senza modello, il bot a piani. Usano i valori
    imparati dentro i piani (learn_piani.py) se ci sono, altrimenti le ★ e ✓ di temi.json."""
    from tm_sim.plans import PlanBot, load_plan_power
    names = BOT_NAMES[:n_players - 1]
    try:
        corrections = str(resolve_corrections("ultime", n_players, draft))
    except SystemExit:
        corrections = None
    learned = load_plan_power("ultime", n_players)
    options = dict(card_power=corrections, plan_power=learned, random_corporation=False,
                   plan_strength=1.0 if learned else 0.5, pace=PLAN_PACE)
    what = "valori imparati nei piani" if learned else "le tue ★ e ✓"
    try:
        from tm_sim.plan_value import ValuePlanBot
        from tm_sim.value import resolve_model
        model = str(resolve_model("ultimo", n_players, draft))
        bots = {name: ValuePlanBot(seed=i + 1, model=model, **options) for i, name in enumerate(names)}
        return bots, f"bot valore a piani (campione {model}, {what})"
    except (SystemExit, ImportError, OSError):
        pass
    bots = {name: PlanBot(i + 1, **options) for i, name in enumerate(names)}
    return bots, f"bot a piani ({what})"


def plan_of(session, player) -> str:
    """Il piano di un avversario (se ne segue uno), per mostrarlo vicino al nome."""
    bot = getattr(session, "bots", {}).get(player.name)
    if bot is None or not hasattr(bot, "describe_plan"):
        return ""
    try:
        return bot.describe_plan(session.game, player)
    except Exception:          # mai bloccare la finestra per questo
        return ""


# ---------------------------------------------------------------------------
# La partita
# ---------------------------------------------------------------------------

# Scelte segrete degli avversari: non si mostrano.
HIDDEN = {ActionType.KEEP_PRELUDE, ActionType.DRAFT_CARD, ActionType.KEEP_CARD,
          ActionType.SKIP_CARD, ActionType.BUY_CARD, ActionType.STOP_SELLING}
# Mosse degli avversari che meritano una pausa per seguirle.
VISIBLE_PHASES = {Phase.PRELUDES, Phase.ACTION, Phase.FINAL_GREENERY}


class Session:
    """Una partita contro le IA: tu sei sempre il primo posto (giallo)."""

    def __init__(self, n_players: int, seed: int | None = None, draft: bool = True,
                 bots: dict | None = None, description: str = ""):
        if bots is None:
            bots, description = strongest_opponents(n_players, draft)
        self.bots = bots
        self.opponents = description
        self.game = Game([HUMAN, *bots], seed=seed, setup=Setup.PRELUDE, draft=draft)
        self.game.messages = []          # il motore racconta gli effetti a scatto
        self.colors = {p.name: PLAYER_COLORS[i] for i, p in enumerate(self.game.state.players)}
        self.last_space: str | None = None   # l'ultima casella piazzata (per evidenziarla)
        self.tiles: dict[str, TileRecord] = {}   # casella -> chi, quando e come l'ha riempita
        self._cause: dict[str, str] = {}         # giocatore -> la sua ultima mossa "che conta"
        self._placed = 0

    @property
    def human(self):
        return self.game.state.players[0]

    def is_over(self) -> bool:
        return self.game.is_over()

    def human_to_move(self) -> bool:
        return not self.game.is_over() and self.game.current_player is self.human

    def legal(self) -> list[Action]:
        """Le tue mosse, con TUTTI i modi di pagare con acciaio e titanio."""
        return with_exact_payments(self.game, self.game.legal_actions())

    def bot_choice(self) -> Action:
        """La mossa dell'avversario di turno (si può calcolare in un altro thread:
        non cambia la partita)."""
        game = self.game
        return self.bots[game.current_player.name].choose(game, game.legal_actions())

    def apply(self, action: Action) -> list[str]:
        """Esegue una mossa (tua o di un avversario) e racconta cosa è successo."""
        game = self.game
        name = game.current_player.name
        line = None if name == HUMAN else describe_bot_move(game, action)
        if action.type is ActionType.PLACE_TILE:
            self.last_space = action.space
        elif action.type not in NOT_A_CAUSE:
            self._cause[name] = cause_text(game, action)
        generation, phase = game.state.generation, game.phase
        before = {sid: space.tile for sid, space in game.state.board.spaces.items()}
        game.apply(action)
        for sid, space in game.state.board.spaces.items():
            if space.tile is not None and before[sid] is not space.tile:
                self._placed += 1
                self.tiles[sid] = TileRecord(space.tile.value, name, generation,
                                             self._cause.get(name, "?"), self._placed,
                                             phase is Phase.FINAL_GREENERY)
        lines = [line] if line else []
        lines += [f"   ✦ {m}" for m in game.messages]
        game.messages.clear()
        return lines

    def pause_after(self, action: Action, phase: Phase) -> bool:
        return action.type not in HIDDEN and phase in VISIBLE_PHASES


@dataclass
class TileRecord:
    """Chi ha messo una tessera, quando e come."""
    tile: str
    player: str
    generation: int
    cause: str
    number: int                  # la n-esima tessera posata nella partita
    final: bool = False          # durante la conversione finale delle piante

    def describe(self, space_id: str = "") -> str:
        where = f" (casella {space_id})" if space_id else ""
        when = ("nella conversione finale delle piante" if self.final
                else f"nella generazione {self.generation}")
        who = "da te" if self.player == HUMAN else f"da {self.player}"
        return (f"{self.tile.capitalize()}{where}\nPiazzata {who} {when},\n"
                f"con {self.cause}.\nÈ la tessera n° {self.number} della partita.")


# Mosse che non "causano" una tessera: la causa resta la mossa che la fa piazzare.
NOT_A_CAUSE = {ActionType.PLACE_TILE, ActionType.CHOOSE_EFFECT, ActionType.ATTACK,
               ActionType.DRAFT_CARD, ActionType.KEEP_CARD, ActionType.KEEP_PRELUDE,
               ActionType.SKIP_CARD, ActionType.BUY_CARD, ActionType.SELL_CARD,
               ActionType.STOP_SELLING}


def cause_text(game: Game, action: Action) -> str:
    """Come è nata una tessera: "la carta X", "il progetto standard Acquifero"..."""
    t = action.type
    if t is ActionType.PLAY_CARD:
        return f"la carta {action.card}"
    if t is ActionType.PLAY_PRELUDE:
        return f"il preludio {action.card}"
    if t is ActionType.CARD_ACTION:
        return f"l'azione della carta {action.card}"
    if t is ActionType.FIRST_ACTION:
        corporation = game.current_player.corporation
        return f"l'azione iniziale di {corporation.name if corporation else 'corporazione'}"
    if t is ActionType.CONVERT_PLANTS:
        return "8 piante convertite in foresta"
    if t in (ActionType.AQUIFER, ActionType.GREENERY, ActionType.CITY, ActionType.ASTEROID,
             ActionType.POWER_PLANT):
        return f"il progetto standard {t.value}"
    if t is ActionType.CONVERT_HEAT:
        return "8 calore convertiti in temperatura (bonus)"
    return t.value


def metals_note(game: Game, action: Action) -> str:
    """" (paga 4 M€ + 2 titanio)" se nel pagamento c'entrano acciaio o titanio."""
    player = game.current_player
    card = next((c for c in player.hand if c.name == action.card), None)
    if card is None or not (card.tags.get(Tag.BUILDING) or card.tags.get(Tag.SPACE)):
        return ""
    if not (player.resources[Resource.STEEL] or player.resources[Resource.TITANIUM]):
        return ""
    try:
        paid = game.card_payment(player, card, action.payment)
    except Exception:
        return ""
    if paid is None:
        return ""
    from tm_sim.describe import describe_payment
    return f" ({describe_payment(paid).replace('paghi', 'paga')})"


def describe_bot_move(game: Game, action: Action) -> str | None:
    """Una riga per il registro (prima di eseguire la mossa)."""
    from tm_sim.describe import describe_action          # le stesse descrizioni del gioco da terminale
    name = game.current_player.name
    if action.type in HIDDEN:
        return None
    if action.type is ActionType.BUY_CARDS:
        n = len(action.cards)
        return f"{name} compra {n} {'carta' if n == 1 else 'carte'}"
    if action.type is ActionType.CHOOSE_CORPORATION:
        return f"{name} sceglie la corporazione {action.card}"
    if action.type is ActionType.PLACE_TILE:
        tile = game.pending_tile
        return f"{name} piazza {tile.tile.value if tile else 'una tessera'} su {action.space}"
    if action.type in (ActionType.PASS, ActionType.END_TURN):
        return f"{name}: {action.type.value}"
    if action.type is ActionType.PLAY_CARD:
        return f"{name} gioca {action.card}{metals_note(game, action)}"
    if action.type is ActionType.PLAY_PRELUDE:
        return f"{name} gioca il preludio {action.card}"
    if action.type is ActionType.DISCARD_PRELUDE:
        return f"{name} scarta il preludio {action.card} (+15 M€)"
    if action.type is ActionType.SELL_CARD:
        return f"{name} vende un brevetto (+1 M€)"
    if action.type is ActionType.SELL_PATENTS:
        return f"{name} vende brevetti"
    if action.type is ActionType.FUND_AWARD:
        return f"{name} finanzia il riconoscimento {action.target} ({game.next_award_cost()} M€)"
    if action.type is ActionType.CLAIM_MILESTONE:
        return f"{name} reclama il traguardo {action.target} (8 M€)"
    try:
        text = describe_action(game, action)
    except Exception:                          # descrizione di riserva, mai un errore
        text = str(action)
    return f"{name}: {text}"


# ---------------------------------------------------------------------------
# Che tipo di decisione ti tocca (decide come la mostra la finestra)
# ---------------------------------------------------------------------------

CARD_PICKS = {ActionType.DRAFT_CARD, ActionType.KEEP_CARD, ActionType.KEEP_PRELUDE,
              ActionType.PLAY_PRELUDE, ActionType.CHOOSE_CORPORATION}


def prompt_kind(game: Game, actions: list[Action]) -> str:
    """"place" (clic sulla mappa), "buy" (scegli più carte insieme), "pick" (clic su
    una carta), "sell" (vendita di brevetti), "menu" (il tuo turno) o "list"."""
    first = actions[0].type
    if game.pending_tile is not None and first is ActionType.PLACE_TILE:
        return "place"
    if first is ActionType.BUY_CARDS:
        return "buy"
    if game.bonus_play:
        return "list"
    if all(a.type in CARD_PICKS for a in actions):
        return "pick"
    if all(a.type in (ActionType.SELL_CARD, ActionType.STOP_SELLING) for a in actions):
        return "sell"
    if game.phase in (Phase.ACTION, Phase.FINAL_GREENERY) and any(
            a.category in (ActionCategory.TURN, ActionCategory.PLAY_CARD,
                           ActionCategory.STANDARD_PROJECT) for a in actions):
        return "menu"
    return "list"


PROMPT_TITLES = {
    ActionType.CHOOSE_CORPORATION: "Scegli la tua corporazione",
    ActionType.KEEP_PRELUDE: "Scegli un preludio da tenere (ne tieni 2)",
    ActionType.PLAY_PRELUDE: "Gioca un preludio",
    ActionType.DISCARD_PRELUDE: "Nessun preludio si può giocare",
    ActionType.FIRST_ACTION: "Azione iniziale obbligatoria della tua corporazione",
    ActionType.ATTACK: "Chi vuoi attaccare?",
    ActionType.SELL_CARD: "Vendi brevetti: clicca le carte da vendere (1 M€ l'una)",
    ActionType.DRAFT_CARD: "Draft: tieni una carta, le altre passano al vicino",
    ActionType.CHOOSE_EFFECT: "Scegli un effetto",
    ActionType.KEEP_CARD: "Quale carta tieni?",
    ActionType.SKIP_BONUS_PLAY: "Puoi giocare subito una carta",
    ActionType.BUY_CARD: "Compri la carta pescata (3 M€)?",
    ActionType.SKIP_CARD: "Compri la carta pescata (3 M€)?",
    ActionType.BUY_CARDS: "Quali carte compri? (3 M€ l'una)",
    ActionType.PLACE_TILE: "Dove piazzi la tessera? Clicca una casella evidenziata",
}


def prompt_title(game: Game, actions: list[Action]) -> str:
    first = actions[0]
    if game.pending_tile is not None and first.type is ActionType.PLACE_TILE:
        return f"Dove piazzi: {game.pending_tile.describe()}? Clicca una casella evidenziata"
    if first.type is ActionType.ATTACK:
        return f"{first.card}: chi vuoi colpire?"
    if first.type is ActionType.CHOOSE_EFFECT:
        return f"{first.card}: scegli un effetto"
    if first.type is ActionType.KEEP_CARD:
        return f"Quale carta tieni? (ancora {game.keep_left})"
    if game.bonus_play:
        return PROMPT_TITLES[ActionType.SKIP_BONUS_PLAY]
    if first.type in (ActionType.SELL_CARD, ActionType.STOP_SELLING):
        return PROMPT_TITLES[ActionType.SELL_CARD]
    if prompt_kind(game, actions) != "menu" and first.type in PROMPT_TITLES:
        return PROMPT_TITLES[first.type]
    if game.phase is Phase.FINAL_GREENERY:
        return "Fine partita: puoi ancora trasformare le piante in foreste"
    if game.phase is Phase.ACTION:
        left = 2 - getattr(game, "actions_this_turn", 0)
        return f"Il tuo turno: cosa fai? (azioni rimaste in questo turno: {max(left, 1)})"
    return PROMPT_TITLES.get(first.type, "Scegli")


def action_text(game: Game, action: Action) -> str:
    from tm_sim.describe import describe_action
    if action.type in (ActionType.PASS, ActionType.END_TURN):
        return action.type.value.capitalize()
    try:
        return describe_action(game, action)
    except Exception:
        return str(action)


def with_exact_payments(game: Game, actions: list[Action]) -> list[Action]:
    """Le mosse con, al posto di "con/senza metalli", ogni quantità di acciaio e
    titanio che si può usare (costo 10 e 3 titanio: 3+1 M€, 2+4, 1+7 oppure 10 M€)."""
    result: list[Action] = []
    done: set = set()
    legal = set(actions)
    for action in actions:
        if action.type in (ActionType.PLAY_CARD, ActionType.CARD_ACTION):
            key = (action.type, action.card, action.target, action.option)
            if key in done:
                continue
            base = Action(action.type, action.card, target=action.target, option=action.option)
            options = game.metal_payment_options(base) if base in legal else []
            if options:
                done.add(key)
                result.extend(option for option, _ in options)
                continue
        result.append(action)
    return result


def payment_parts(game: Game, action: Action) -> tuple[int, int, int] | None:
    """(M€, acciaio, titanio) che spendi con quella mossa, se è un pagamento esatto."""
    if parse_metals(action.payment) is None:
        return None
    player = game.current_player
    if action.type is ActionType.PLAY_CARD:
        card = next(c for c in player.hand if c.name == action.card)
        paid = game.card_payment(player, card, action.payment)
    else:
        card = next(c for c in player.played if c.name == action.card)
        paid = game.action_payment(player, card.actions[int(action.target)], None, action.payment)
    return paid.megacredits, paid.steel, paid.titanium


def default_payment(game: Game, ways: list[Action]) -> Action:
    """Tra i modi di pagare, quello che sceglierebbe il gioco da solo (il più comodo)."""
    exact = [a for a in ways if parse_metals(a.payment) is not None]
    if not exact:
        return ways[0]
    player = game.current_player
    first = exact[0]
    if first.type is ActionType.PLAY_CARD:
        card = next(c for c in player.hand if c.name == first.card)
        usual = game.card_payment(player, card, None)
    else:
        card = next(c for c in player.played if c.name == first.card)
        usual = game.action_payment(player, card.actions[int(first.target)], None, None)
    for action in exact:
        parts = payment_parts(game, action)
        if usual is not None and parts == (usual.megacredits, usual.steel, usual.titanium):
            return action
    return exact[0]


def menu_groups(actions: list[Action]) -> dict[ActionCategory, list[Action]]:
    """Le mosse del tuo turno per categoria (le carte si giocano dalla mano)."""
    return group_by_category(actions)


def playable_cards(actions: list[Action]) -> dict[str, list[Action]]:
    """Carta -> i modi di giocarla (di solito uno; più d'uno se puoi scegliere
    quanto acciaio e titanio usare)."""
    result: dict[str, list[Action]] = {}
    for action in actions:
        if action.type is ActionType.PLAY_CARD:
            result.setdefault(action.card, []).append(action)
    return result


def buy_action(actions: list[Action], chosen: set[str]) -> Action | None:
    """La mossa "compra queste carte", se si può (soldi permettendo)."""
    wanted = frozenset(chosen)
    for action in actions:
        if action.type is ActionType.BUY_CARDS and frozenset(action.cards) == wanted:
            return action
    return None


def place_targets(actions: list[Action]) -> dict[str, Action]:
    return {a.space: a for a in actions if a.type is ActionType.PLACE_TILE}


def pick_name(action: Action) -> str | None:
    """Il nome della carta (o corporazione, o preludio) di una scelta "pick"."""
    return action.card


# ---------------------------------------------------------------------------
# Riepiloghi
# ---------------------------------------------------------------------------

def player_summary(game: Game, player) -> dict:
    return {
        "name": player.name,
        "corporation": player.corporation.name if player.corporation else "",
        "tr": player.terraform_rating,
        "score": game.score(player),
        "resources": {r: player.resources[r] for r in RESOURCE_ORDER},
        "production": {r: player.production[r] for r in RESOURCE_ORDER},
        "hand": len(player.hand),
        "played": len(player.played),
        "cities": player.cities,
        "greeneries": player.greeneries,
        "tags": {t: player.tag_count(t) for t in Tag if player.tag_count(t)},
        "passed": game.state.players.index(player) in getattr(game, "passed", set()),
    }


def final_ranking(game: Game) -> list[tuple[str, int]]:
    return sorted(game.scores().items(), key=lambda kv: -kv[1])


# ---------------------------------------------------------------------------
# Le lezioni (le "mani iniziali" di insegna.py, senza terminale)
# ---------------------------------------------------------------------------

TEACH_FIRST_SEED = 900_000         # le stesse mani di insegna.py, nello stesso ordine


def teaching_corrections(n_players: int) -> str | None:
    try:
        return str(resolve_corrections("ultime", n_players, True))
    except SystemExit:
        return None


def next_teaching_seed(lessons: list[dict], after: int | None = None) -> int:
    """La prima mano non ancora insegnata (dopo `after`, se dato)."""
    done = {lesson.get("seed") for lesson in lessons}
    seed = TEACH_FIRST_SEED if after is None else after + 1
    while seed in done:
        seed += 1
    return seed


class TeachHand:
    """Una mano iniziale da insegnare: 2 corporazioni, 4 preludi, 10 carte."""

    def __init__(self, seed: int, n_players: int, corrections: str | None):
        from insegna import HUMAN as ME, OTHER
        names = [ME] + [f"{OTHER} {i}" for i in range(1, n_players)]
        self.seed, self.corrections = seed, corrections
        self.game = Game(names, seed=seed, setup=Setup.PRELUDE, draft=True)
        me = self.game.state.players[0]
        self.corporations = [c.name for c in me.corporation_choices]
        self.preludes = [p.name for p in me.prelude_choices]
        self.cards = [c.name for c in me.drafted]

    def money(self, corporation: str) -> int:
        return CORPORATIONS_BY_NAME[corporation].starting_megacredits

    def max_cards(self, corporation: str | None) -> int:
        return len(self.cards) if corporation is None else min(len(self.cards), self.money(corporation) // 3)

    def bot_choice(self) -> dict:
        from insegna import bot_choice
        return bot_choice(self.game, self.corrections)

    def problems(self, corporation: str | None, preludes: set[str], cards: set[str]) -> list[str]:
        """Cosa manca (o non va) nella tua scelta; vuoto = si può confrontare."""
        out = []
        if corporation is None:
            out.append("scegli una corporazione")
        if len(preludes) != 2:
            out.append(f"scegli 2 preludi (ora {len(preludes)})")
        if corporation is not None and len(cards) > self.max_cards(corporation):
            out.append(f"con {corporation} hai {self.money(corporation)} M€: al massimo "
                       f"{self.max_cards(corporation)} carte")
        return out

    def lesson(self, corporation: str, preludes: list[str], cards: list[str], bot: dict,
               pairs: list[str], strong: list[str]) -> dict:
        from tm_sim.teaching import make_lesson
        offer = {"corporazioni": self.corporations, "preludi": self.preludes, "carte": self.cards}
        mine = {"corporazione": corporation, "preludi": list(preludes),
                "carte": [c for c in self.cards if c in set(cards)]}
        return make_lesson(self.seed, offer, mine, bot, pairs, strong)


def lessons_summary(lessons: list[dict]) -> list[str]:
    """Il riassunto delle lezioni salvate (come insegna.py --elenco)."""
    from tm_sim.teaching import STRONG_HINT, hypotheses, strong_items
    lines = [f"{len(lessons)} lezioni salvate."]
    with_hand = [l for l in lessons if l["scelta"].get("corporazione")]
    direct = [l for l in lessons if not l["scelta"].get("corporazione")]
    lines.append(f"  con una mano: {len(with_hand)}, senza mano: {len(direct)}")
    hints = hypotheses(lessons)
    lines.append("")
    lines.append(f"Accoppiate da mettere alla prova con learn.py ({len(hints)}), con la fiducia iniziale:")
    for key, value in sorted(hints.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"  {value:+.1f} PV   {key}")
    strong = strong_items(lessons)
    lines.append("")
    lines.append(f"Fortissimi da soli ({len(strong)}): spinta di {STRONG_HINT:+.0f} PV a lezione")
    for name, times in sorted(strong.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"  {name}" + (f"  (in {times} lezioni)" if times > 1 else ""))
    return lines
