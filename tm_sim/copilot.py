"""Il copilota: la tua IA gioca una partita che si svolge ALTROVE (per esempio su Steam).

COME FUNZIONA
Il simulatore tiene una copia della partita vera. Tu gli racconti:
- le TUE carte, quando le vedi (le corporazioni e i preludi offerti, le 10 carte
  iniziali, i pacchetti del draft, le carte che peschi);
- cosa fanno gli AVVERSARI, quando lo vedi (che corporazione prendono, quante carte
  comprano, che carte e preludi giocano, dove piazzano le tessere, chi attaccano...).
Quando tocca a te, l'IA (MCTS con il modello del bot valore) ti consiglia la mossa:
tu la fai nel gioco vero e la confermi qui.

LE CARTE NASCOSTE
Il simulatore deve comunque dare delle carte in mano agli avversari (e un ordine
al mazzo): sono carte "finte", prese a caso tra quelle che non hai visto. Quando
un avversario gioca davvero una carta, la si mette nella sua mano al posto di una
finta (e la finta torna dov'era quella vera). Allo stesso modo le carte che vedi tu
prendono il posto di quelle che il simulatore ti aveva dato a caso. L'MCTS, quando
pensa, rimescola comunque tutto ciò che non puoi vedere: non "sbircia" mai.
Le scelte segrete degli avversari (quali preludi tengono, cosa prendono nel draft,
quale carta tengono tra quelle guardate) si fanno a caso: non le conosci e non contano
finché quelle carte non vengono giocate.

ANNULLARE E RIPRENDERE
Tutto ciò che succede è una lista di "eventi" (una carta che si rivela, una mossa,
una correzione). La partita si ricostruisce rigiocandoli dall'inizio con lo stesso
seed: così "annulla" è esatto, e la partita si salva in un file JSON e si riprende.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from tm_sim.actions import Action, ActionType
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import ALL_CARDS
from tm_sim.corporations import ALL_CORPORATIONS
from tm_sim.game import EXPANSIONS, Game, Phase, Setup
from tm_sim.gui.logic import (
    HUMAN,
    NOT_A_CAUSE,
    TileRecord,
    cause_text,
    describe_bot_move,
    with_exact_payments,
)
from tm_sim.state import Resource

SETUP = Setup.PRELUDE
_EXPANSIONS = EXPANSIONS[SETUP]
PROJECT_NAMES = sorted(c.name for c in ALL_CARDS if c.expansion in _EXPANSIONS)
PRELUDE_NAMES = sorted(c.name for c in PRELUDE_CARDS)
CORPORATION_NAMES = sorted(c.name for c in ALL_CORPORATIONS if c.expansion in _EXPANSIONS)

# I colori dei giocatori nel gioco digitale: chiamare gli avversari con il loro colore
# aiuta a non confonderli.
STEAM_COLORS = {"Rosso": "#d9534f", "Verde": "#5cb85c", "Blu": "#4a8fe0",
                "Giallo": "#e8c547", "Nero": "#9a9a9a"}

# Dove possono stare le carte di un giocatore (prima di essere giocate).
ZONES = ("corporation_choices", "prelude_choices", "preludes", "draft_hand", "drafted", "hand")
ZONE_TITLES = {
    "corporation_choices": "Corporazioni offerte",
    "prelude_choices": "Preludi offerti",
    "preludes": "Preludi",
    "draft_hand": "Pacchetto del draft",
    "drafted": "Carte pescate da comprare",
    "hand": "Carte in mano",
    "revealed": "Carte guardate (ne tieni qualcuna)",
}
ZONE_KIND = {"corporation_choices": "corporazione", "prelude_choices": "preludio",
             "preludes": "preludio"}

# Scelte segrete degli avversari: il simulatore le fa a caso.
SECRET = {ActionType.KEEP_PRELUDE, ActionType.DRAFT_CARD, ActionType.KEEP_CARD}

SAVE_FOLDER = Path("risultati") / "copilota"


_YOU = {"gioca": "giochi", "sceglie": "scegli", "compra": "compri", "piazza": "piazzi",
        "passa": "passi", "usa": "usi", "finanzia": "finanzi", "reclama": "reclami",
        "vende": "vendi", "converte": "converti", "attacca": "attacchi", "toglie": "togli",
        "scarta": "scarti", "tiene": "tieni", "pesca": "peschi", "fa": "fai", "trasforma": "trasformi",
        "costruisce": "costruisci", "aumenta": "aumenti", "rinuncia": "rinunci"}


def _second_person(line: str) -> str:
    """"Tu gioca X" -> "Tu giochi X"."""
    words = line.split(" ", 2)
    if len(words) >= 2 and words[0] == HUMAN and words[1] in _YOU:
        words[1] = _YOU[words[1]]
    return " ".join(words)


class CopilotError(Exception):
    """Qualcosa che non torna con quello che hai inserito (con un messaggio per te)."""


def kind_of(name: str) -> str | None:
    if name in _CORPORATIONS:
        return "corporazione"
    if name in _PRELUDES:
        return "preludio"
    if name in _PROJECTS:
        return "carta"
    return None


_CORPORATIONS, _PRELUDES, _PROJECTS = set(CORPORATION_NAMES), set(PRELUDE_NAMES), set(PROJECT_NAMES)
_CANONICAL = {c.name: c for c in list(ALL_CARDS) + list(PRELUDE_CARDS) + list(ALL_CORPORATIONS)}
_ALL_NAMES = {name.lower(): name for name in CORPORATION_NAMES + PRELUDE_NAMES + PROJECT_NAMES}


def normalize(name: str) -> str | None:
    """Il nome esatto di una carta scritta senza badare a maiuscole e spazi."""
    return _ALL_NAMES.get(" ".join(name.split()).lower())


def search(text: str, names: list[str], limit: int = 12) -> list[str]:
    """Le carte che corrispondono a ciò che scrivi: prima quelle che INIZIANO così,
    poi quelle che lo contengono; più parole = tutte devono comparire."""
    words = text.lower().split()
    if not words:
        return names[:limit]
    hits = [n for n in names if all(w in n.lower() for w in words)]
    hits.sort(key=lambda n: (not n.lower().startswith(words[0]), n))
    return hits[:limit]


# ---------------------------------------------------------------------------
# Eventi (salvabili in JSON)
# ---------------------------------------------------------------------------

def action_to_json(action: Action) -> dict:
    data = {"type": action.type.name}
    for key in ("card", "target", "space", "option", "payment"):
        value = getattr(action, key)
        if value is not None:
            data[key] = value
    if action.cards:
        data["cards"] = list(action.cards)
    return data


def action_from_json(data: dict) -> Action:
    return Action(ActionType[data["type"]], data.get("card"), target=data.get("target"),
                  space=data.get("space"), option=data.get("option"),
                  payment=data.get("payment"), cards=tuple(data.get("cards", ())))


@dataclass
class Step:
    """Un passo della partita: uno o più eventi che vanno insieme (si annullano insieme).
    auto = scelte segrete fatte dal simulatore (l'annulla le salta)."""
    events: list
    auto: bool = False
    lines: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        events = [["apply", action_to_json(e[1])] if e[0] == "apply" else list(e)
                  for e in self.events]
        return {"events": events, "auto": self.auto, "lines": self.lines}

    @staticmethod
    def from_json(data: dict) -> "Step":
        events = [("apply", action_from_json(e[1])) if e[0] == "apply" else tuple(e)
                  for e in data["events"]]
        return Step(events, data.get("auto", False), data.get("lines", []))


# ---------------------------------------------------------------------------
# La partita del copilota
# ---------------------------------------------------------------------------

class Copilot:
    """La copia della partita vera. Si usa come la Session della finestra (stessi
    metodi: game, colors, tiles, last_space, legal, apply...)."""

    def __init__(self, names: list[str], me: int, colors: list[str] | None = None,
                 seed: int | None = None, simulations: int = 400, save_path: Path | None = None):
        if names[me] != HUMAN:
            names = list(names)
            names[me] = HUMAN
        self.names = list(names)
        self.me = me
        self.seed = seed if seed is not None else random.randrange(1, 10 ** 9)
        palette = list(STEAM_COLORS.values())
        self.colors = dict(zip(self.names, colors or palette))
        self.simulations = simulations
        self.steps: list[Step] = []
        self.save_path = save_path
        self._bot = None
        self.opponents = "MCTS con il modello del bot valore"
        self._reset()

    # --- costruzione e ricostruzione ------------------------------------------

    def _reset(self) -> None:
        self.game = Game(self.names, seed=self.seed, setup=SETUP, draft=True)
        self.game.messages = []
        # Le scelte iniziali sono contemporanee: le tue per prime (così non ti si chiede
        # la corporazione di un avversario prima che tu abbia scelto la tua).
        self.game.current = self.me
        self.confirmed: set[str] = set()
        self.tiles: dict[str, TileRecord] = {}
        self._cause: dict[str, str] = {}
        self._placed = 0
        self.last_space: str | None = None
        self.secret_rng = random.Random(self.seed * 7 + 1)

    def _replay(self) -> None:
        self._reset()
        for step in self.steps:
            for event in step.events:
                self._run(event)
            self._forget()

    # --- chi sei e chi tocca --------------------------------------------------

    @property
    def human(self):
        return self.game.state.players[self.me]

    @property
    def current(self):
        return self.game.current_player

    def is_over(self) -> bool:
        return self.game.is_over()

    def my_turn(self) -> bool:
        return not self.is_over() and self.game.current == self.me

    def human_to_move(self) -> bool:     # la finestra: aspetta sempre una scelta da te
        return not self.is_over()

    def legal(self) -> list[Action]:
        return with_exact_payments(self.game, self.game.legal_actions())

    def pause_after(self, action, phase) -> bool:
        return False

    # --- le carte che vedi tu --------------------------------------------------

    def _my_zones(self) -> list[tuple[str, list]]:
        me = self.human
        zones = [(zone, getattr(me, zone)) for zone in ZONES]
        if self.game.revealed and self.game.current == self.me:
            zones.append(("revealed", self.game.revealed))
        return zones

    def unknown_cards(self) -> list[tuple[str, int, int]]:
        """Le tue carte che il simulatore ha dato a caso e che devi dirgli tu:
        (zona, giocatore, posto)."""
        return [(zone, self.me, i) for zone, cards in self._my_zones()
                for i, card in enumerate(cards) if card.name not in self.confirmed]

    def _forget(self) -> None:
        """Ricorda come "viste" solo le carte che hai ancora: una carta che torna nel
        mazzo e viene ripescata va di nuovo detta."""
        mine = {card.name for _, cards in self._my_zones() for card in cards}
        self.confirmed &= mine

    def available_names(self, kind: str) -> list[str]:
        """Le carte di un tipo che possono ancora comparire (non in gioco e non tue)."""
        names = {"carta": PROJECT_NAMES, "preludio": PRELUDE_NAMES,
                 "corporazione": CORPORATION_NAMES}[kind]
        taken = set()
        for p in self.game.state.players:
            taken |= {c.name for c in p.played}
            if p.corporation is not None:
                taken.add(p.corporation.name)
        taken |= {c.name for _, cards in self._my_zones() for c in cards
                  if c.name in self.confirmed}
        return [n for n in names if n not in taken]

    # --- gli eventi ------------------------------------------------------------

    def _zone(self, zone: str, owner: int) -> list:
        if zone == "revealed":
            return self.game.revealed
        return getattr(self.game.state.players[owner], zone)

    def _locate(self, name: str):
        g = self.game
        places = [g.deck, g.discard_pile, g.corporation_deck, g.prelude_deck, g.revealed]
        for p in g.state.players:
            places += [getattr(p, zone) for zone in ZONES]
        for cards in places:
            for i, card in enumerate(cards):
                if card.name == name:
                    return cards, i
        return None

    def _swap(self, zone: str, owner: int, slot: int, name: str) -> None:
        expected = ZONE_KIND.get(zone, "carta")
        if kind_of(name) != expected:
            raise CopilotError(f"«{name}» non è una {expected}")
        target = self._zone(zone, owner)
        found = self._locate(name)
        if found is None:
            if self._in_play(name):
                raise CopilotError(f"«{name}» è già in gioco: non può essere qui")
            # Un preludio o una corporazione scartati all'inizio (non sono in nessun
            # mazzo): si riprende la carta, e quella finta si scarta al suo posto.
            card = _CANONICAL[name]
            if slot >= len(target):
                target.append(card)
            else:
                target[slot] = card
            return
        cards, i = found
        if owner != self.me and name in self.confirmed and any(cards is z for _, z in self._my_zones()):
            raise CopilotError(f"«{name}» ce l'hai tu: non può averla {self.names[owner]}")
        if cards is target and i == slot:
            return
        if slot >= len(target):
            target.append(cards.pop(i))
        else:
            target[slot], cards[i] = cards[i], target[slot]

    def _in_play(self, name: str) -> bool:
        for p in self.game.state.players:
            if any(c.name == name for c in p.played):
                return True
            if p.corporation is not None and p.corporation.name == name:
                return True
        return False

    def _run(self, event) -> list[str]:
        kind = event[0]
        if kind == "reveal":
            _, zone, owner, slot, name = event
            self._swap(zone, owner, slot, name)
            if owner == self.me:
                self.confirmed.add(name)
            return []
        if kind == "apply":
            return self._apply(event[1])
        if kind == "fix":
            _, owner, what, key, value = event
            self._fix(owner, what, key, value)
            return []
        if kind == "top":                  # Search For Life: la carta girata ha un microbo?
            self._set_top(bool(event[1]))
            return []
        raise ValueError(f"evento sconosciuto: {event}")

    def _apply(self, action: Action) -> list[str]:
        game = self.game
        name = game.current_player.name
        line = None if action.type in SECRET else describe_bot_move(game, action)
        if action.type is ActionType.PLACE_TILE:
            self.last_space = action.space
        elif action.type not in NOT_A_CAUSE:
            self._cause[name] = cause_text(game, action)
        generation, phase = game.state.generation, game.phase
        before = {sid: space.tile for sid, space in game.state.board.spaces.items()}
        try:
            game.apply(action)
        except ValueError as problem:
            raise CopilotError(f"Per il simulatore questa mossa non si può fare: {problem}") from None
        for sid, space in game.state.board.spaces.items():
            if space.tile is not None and before[sid] is not space.tile:
                self._placed += 1
                self.tiles[sid] = TileRecord(space.tile.value, name, generation,
                                             self._cause.get(name, "?"), self._placed,
                                             phase is Phase.FINAL_GREENERY)
        if line and name == HUMAN:
            line = _second_person(line)
        lines = [line] if line else []
        lines += [f"   ✦ {m}" for m in game.messages]
        game.messages.clear()
        return lines

    def _set_top(self, microbe: bool) -> None:
        from tm_sim.cards import Tag
        game = self.game
        pile = game.deck if game.deck else game.discard_pile
        for i in range(len(pile) - 1, -1, -1):
            if (Tag.MICROBE in pile[i].tags) == microbe:
                pile.append(pile.pop(i))
                return

    def needs_reveal_result(self, action: Action) -> bool:
        """Search For Life: si gira la prima carta del mazzo; serve sapere se aveva
        un tag microbo (si vede nel gioco vero)."""
        return action.type is ActionType.CARD_ACTION and action.card == "Search For Life"

    def apply_revealing(self, action: Action, microbe: bool) -> list[str]:
        return self.do([("top", microbe), ("apply", action)])

    def _fix(self, owner: int, what: str, key: str, value: int) -> None:
        player = self.game.state.players[owner]
        if what == "risorsa":
            player.resources[Resource[key]] = value
        elif what == "produzione":
            player.production[Resource[key]] = value
        elif what == "tr":
            player.terraform_rating = value
        elif what == "mano":
            # Solo per gli avversari: le loro carte in mano non le conosciamo, conta quante sono.
            if owner == self.me:
                raise CopilotError("Le tue carte in mano si cambiano dicendo quali sono, non quante")
            if value < 0:
                raise CopilotError("Le carte in mano non possono essere negative")
            missing = value - len(player.hand)
            if missing > 0:
                self.game.draw_cards(player, missing)
            while len(player.hand) > value:
                self.game.discard_pile.append(player.hand.pop())
        elif what == "su carta":
            player.card_resources[key] = value
        elif what == "temperatura":
            self.game.state.planet.temperature = value
        elif what == "ossigeno":
            self.game.state.planet.oxygen = value
        else:
            raise ValueError(what)

    def do(self, events: list, auto: bool = False) -> list[str]:
        """Esegue un passo. Se qualcosa non va, la partita torna com'era e si
        solleva CopilotError con la spiegazione."""
        lines: list[str] = []
        try:
            for event in events:
                lines += self._run(event)
        except Exception:
            self._replay()
            raise
        self._forget()
        self.steps.append(Step(list(events), auto, lines))
        self.save()
        return lines

    def apply(self, action: Action) -> list[str]:
        """Una mossa (tua o di un avversario) come si vede nel gioco vero."""
        return self.do([("apply", action)])

    def undo(self) -> int:
        """Annulla l'ultimo passo fatto da te (con le scelte segrete venute dopo).
        Restituisce quanti passi ha tolto (0 = niente da annullare)."""
        removed = 0
        while self.steps and self.steps[-1].auto:
            self.steps.pop()
            removed += 1
        if self.steps:
            self.steps.pop()
            removed += 1
        while self.steps and self.steps[-1].auto:       # anche quelle subito prima
            self.steps.pop()
            removed += 1
        if removed:
            self._replay()
            self.save()
        return removed

    # --- le tue carte ----------------------------------------------------------

    def reveal(self, cards: dict[tuple[str, int, int], str]) -> None:
        """Le tue carte, come le vedi nel gioco vero: (zona, giocatore, posto) -> nome."""
        names = [normalize(n) or n for n in cards.values()]
        if len(set(names)) != len(names):
            raise CopilotError("Hai scritto due volte la stessa carta")
        for name in names:
            if kind_of(name) is None:
                raise CopilotError(f"Non conosco la carta «{name}»")
        events = [("reveal", zone, owner, slot, name)
                  for (zone, owner, slot), name in zip(cards, names)]
        self.do(events)

    # --- gli avversari -----------------------------------------------------------

    def opponent_needs(self) -> str:
        """Cosa serve sapere dell'avversario di turno:
        "segreta" (decide il simulatore), "inizio" (corporazione e carte comprate),
        "compra" (quante carte compra), "pesca" (compra la carta pescata?), "vende"
        (quante carte vende), "preludio",
        "carta" (gioca una carta, Eccentric Sponsor) o "mossa" (tutto il resto)."""
        game = self.game
        legal = game.legal_actions()
        first = legal[0].type
        if first in SECRET:
            return "segreta"
        if game.phase is Phase.SETUP and first is ActionType.CHOOSE_CORPORATION:
            return "inizio"
        if first is ActionType.BUY_CARDS:
            return "compra"
        if first in (ActionType.BUY_CARD, ActionType.SKIP_CARD):
            return "pesca"
        if first in (ActionType.SELL_CARD, ActionType.STOP_SELLING) and game.selling:
            return "vende"
        if first in (ActionType.PLAY_PRELUDE, ActionType.DISCARD_PRELUDE):
            return "preludio"
        return "mossa"

    def secret_step(self) -> list[str]:
        """Una scelta segreta di un avversario (a caso)."""
        legal = self.game.legal_actions()
        return self.do([("apply", self.secret_rng.choice(legal))], auto=True)

    def opponent_start(self, corporation: str, bought: int) -> list[str]:
        """L'avversario ha scelto questa corporazione e ha comprato `bought` carte."""
        name = normalize(corporation) or corporation
        if kind_of(name) != "corporazione":
            raise CopilotError(f"«{corporation}» non è una corporazione")
        index = self.game.current
        player = self.current
        events = [("reveal", "corporation_choices", index, 0, name),
                  ("apply", Action(ActionType.CHOOSE_CORPORATION, name))]
        # Le scelte che seguono (preludi segreti e acquisto) si calcolano su una copia.
        probe = self._probe(events)
        while probe.game.current == index and probe.game.phase is Phase.SETUP:
            legal = probe.game.legal_actions()
            if legal[0].type is ActionType.KEEP_PRELUDE:
                action = self.secret_rng.choice(legal)
            else:
                offered = [c.name for c in probe.game.state.players[index].drafted]
                if bought > len(offered) or 3 * bought > probe.game.state.players[index].resources[Resource.MEGACREDITS]:
                    raise CopilotError(f"{player.name} non può comprare {bought} carte con i suoi M€")
                action = Action(ActionType.BUY_CARDS, cards=tuple(offered[:bought]))
            probe.do([("apply", action)])
            events.append(("apply", action))
        return self.do(events)

    def _probe(self, events: list) -> "Copilot":
        """Una copia del copilota con questi eventi in più (per provare)."""
        copy = Copilot.__new__(Copilot)
        copy.__dict__ = dict(self.__dict__)
        copy.save_path = None
        copy.steps = list(self.steps)
        copy._replay()
        copy.secret_rng = random.Random(self.secret_rng.random())
        for event in events:
            copy._run(event)
        return copy

    def opponent_draw_choice(self, bought: bool) -> list[str]:
        """Business Network e simili: l'avversario compra (3 M€) la carta pescata?"""
        return self.apply(Action(ActionType.BUY_CARD if bought else ActionType.SKIP_CARD,
                                 self.current.drafted[0].name))

    def opponent_buys(self, bought: int) -> list[str]:
        player = self.current
        offered = [c.name for c in player.drafted]
        if bought > len(offered) or 3 * bought > player.resources[Resource.MEGACREDITS]:
            raise CopilotError(f"{player.name} non può comprare {bought} carte con i suoi M€")
        return self.apply(Action(ActionType.BUY_CARDS, cards=tuple(offered[:bought])))

    def opponent_sells(self, sold: int) -> list[str]:
        """L'avversario ha venduto `sold` carte (quali non importa: non le conosciamo)."""
        if sold < 1:
            raise CopilotError("Vendere brevetti vuol dire vendere almeno una carta")
        index = self.game.current
        hand = [c.name for c in self.current.hand]
        events = []
        # Ne aveva più di quante pensassimo: le carte in più arrivano dal mazzo.
        for i, card in enumerate(reversed(self.game.deck[-(sold - len(hand)):] if sold > len(hand) else [])):
            events.append(("reveal", "hand", index, len(hand) + i, card.name))
            hand.append(card.name)
        events += [("apply", Action(ActionType.SELL_CARD, name)) for name in hand[:sold]]
        if sold < len(hand):
            events.append(("apply", Action(ActionType.STOP_SELLING)))
        return self.do(events)

    def _slot_for(self, zone: str, name: str) -> int:
        cards = self._zone(zone, self.game.current)
        for i, card in enumerate(cards):
            if card.name == name:
                return i
        return 0 if cards else len(cards)

    def card_options(self, name: str) -> list[tuple[Action, str]]:
        """I modi in cui l'avversario di turno può giocare questa carta, con la
        descrizione di ognuno (quanto paga e come). Lista vuota = per il simulatore
        non può (la spiegazione la dà why_not)."""
        from tm_sim.gui.logic import action_text
        name = normalize(name) or name
        index = self.game.current
        probe = self._probe([("reveal", "hand", index, self._slot_for("hand", name), name)])
        options = [a for a in probe.game.legal_actions()
                   if a.type is ActionType.PLAY_CARD and a.card == name]
        return [(a, action_text(probe.game, a)) for a in options]

    def why_not(self, name: str) -> str:
        """Perché il simulatore pensa che l'avversario non possa giocare questa carta."""
        from tm_sim.card_list import CARDS_BY_NAME
        card = CARDS_BY_NAME.get(name)
        if card is None:
            return "carta sconosciuta"
        player = self.current
        game = self.game
        reasons = []
        cost = game.card_cost(player, card)
        money = player.resources[Resource.MEGACREDITS]
        if game.shortfall(player, card) > 0:
            reasons.append(f"costa {cost} M€ e ne ha {money} (con i metalli non basta)")
        if not card.can_be_played(game.state, player, cost=0):
            reasons.append("i requisiti non sono soddisfatti (parametri globali, tag o produzioni)")
        if game.phase not in (Phase.ACTION,) and not game.bonus_play:
            reasons.append(f"adesso è la fase «{game.phase.value}»")
        return "; ".join(reasons) or "una tessera non si può piazzare, o un effetto non si può fare"

    def opponent_plays(self, action: Action) -> list[str]:
        """L'avversario di turno gioca la carta (una delle mosse di card_options)."""
        index = self.game.current
        event = ("reveal", "hand", index, self._slot_for("hand", action.card), action.card)
        return self.do([event, ("apply", action)])

    def prelude_options(self, name: str) -> list[Action]:
        name = normalize(name) or name
        zone = "prelude_choices" if self.game.phase is Phase.ACTION else "preludes"
        probe = self._probe([("reveal", zone, self.game.current, self._slot_for(zone, name), name)])
        return [a for a in probe.game.legal_actions() if a.card == name]

    def opponent_prelude(self, action: Action) -> list[str]:
        zone = "prelude_choices" if self.game.phase is Phase.ACTION else "preludes"
        event = ("reveal", zone, self.game.current, self._slot_for(zone, action.card), action.card)
        return self.do([event, ("apply", action)])

    def secret_card_choice(self, action: Action) -> bool:
        """Una scelta dell'avversario che nomina una carta della SUA mano (Mars
        University: quale carta scarta): non la conosciamo."""
        if self.game.current == self.me or action.type is not ActionType.CHOOSE_EFFECT:
            return False
        return action.option in {c.name for c in self.current.hand}

    def opponent_options(self, actions: list[Action]) -> list[Action]:
        """Le mosse dell'avversario da mostrarti: le scelte su una carta segreta della
        sua mano diventano una sola ("scarta una carta e ne pesca una")."""
        shown, seen = [], set()
        for action in actions:
            if self.secret_card_choice(action):
                key = (action.card, action.target)
                if key in seen:
                    continue
                seen.add(key)
            shown.append(action)
        return shown

    def apply_like(self, action: Action) -> list[str]:
        """Come apply, ma una scelta su una carta segreta dell'avversario va bene con
        qualsiasi sua carta (non sappiamo quale)."""
        if action not in self.game.legal_actions() and action.type is ActionType.CHOOSE_EFFECT:
            same = [a for a in self.game.legal_actions()
                    if a.card == action.card and a.target == action.target]
            if same:
                action = same[0]
        return self.apply(action)

    def fix(self, owner: int, what: str, key: str, value: int) -> None:
        """Correggi un numero che non torna con il gioco vero."""
        self.do([("fix", owner, what, key, int(value))])

    # --- il consiglio dell'IA ------------------------------------------------------

    def bot(self):
        if self._bot is None:
            from tm_sim.card_power import resolve_corrections
            from tm_sim.mcts import MCTSBot
            from tm_sim.value import resolve_model
            n = len(self.names)
            try:
                corrections = str(resolve_corrections("ultime", n, True))
            except SystemExit:
                corrections = None
            try:
                model = str(resolve_model("ultimo", n, True))
                self.opponents = f"MCTS ({self.simulations} simulazioni) con il modello {model}"
            except SystemExit:
                model = None
                self.opponents = f"MCTS ({self.simulations} simulazioni), senza modello di valore"
            self._bot = MCTSBot(seed=self.seed, simulations=self.simulations, model=model,
                                card_power=corrections)
        return self._bot

    def suggest(self) -> Action:
        """La mossa che consiglia l'IA (si può calcolare in un altro thread: lavora
        su una copia della partita)."""
        game = self.game.clone()
        game.messages = None
        return self.bot().choose(game, game.legal_actions())

    # --- salvataggio -------------------------------------------------------------

    def to_json(self) -> dict:
        return {"versione": 1, "nomi": self.names, "io": self.me,
                "colori": [self.colors[n] for n in self.names], "seed": self.seed,
                "simulazioni": self.simulations,
                "passi": [step.to_json() for step in self.steps]}

    def save(self) -> None:
        if self.save_path is None:
            return
        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.save_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.save_path)

    @staticmethod
    def load(path: Path) -> "Copilot":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        copilot = Copilot(data["nomi"], data["io"], data["colori"], seed=data["seed"],
                          simulations=data.get("simulazioni", 400))
        copilot.steps = [Step.from_json(s) for s in data["passi"]]
        copilot._replay()
        copilot.save_path = Path(path)
        return copilot


def new_save_path() -> Path:
    return SAVE_FOLDER / f"partita_{datetime.now():%Y-%m-%d_%H-%M}.json"


def last_saved() -> Path | None:
    files = sorted(SAVE_FOLDER.glob("partita_*.json")) if SAVE_FOLDER.exists() else []
    return files[-1] if files else None
