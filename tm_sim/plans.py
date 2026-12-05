"""Il bot a PIANI: sceglie una coppia di temi di gioco e gioca di conseguenza.

L'IDEA (di Marco)
Un giocatore forte non fa "un po' di tutto": sceglie un piano adatto alla sua mano
(scienza, Giove, Terra, piante, città, calore, animali, spazio, edifici,
terraformazione) e lo segue, ma i piani forti sono COPPIE di temi (Giove + spazio,
piante + città...). E giocatori con piani diversi al tavolo rendono le partite
varie: oggi i bot terraformano tutti allo stesso modo (vedi tools/anatomia.py).

I DATI
tm_sim/temi.json: per ogni tema le carte chiave (★), quelle utili (✓) e quelle che
non c'entrano (✕), e le coppie di temi buone (✓) e molto forti (★). Sono le scelte
di Marco: i dati delle simulazioni diranno quanto pesarle.

COME GIOCA (sopra il bot a regole, con tutte le sue correzioni)
1. SCELTA DEL PIANO. Per ogni tema conta quanto la mano lo sostiene: carte chiave
   3 punti, utili 1 (quelle già giocate, la corporazione e i preludi contano di
   più: sono sicure). Una coppia vale la somma dei suoi due temi, più un bonus se
   la coppia è buona o molto forte. Si sceglie la coppia migliore; all'inizio,
   tra coppie quasi alla pari, decide un po' il caso (varietà al tavolo).
2. FEDELTÀ. A ogni generazione si ricontrolla, ma si cambia piano solo se un'altra
   coppia è CHIARAMENTE meglio (margine SWITCH_MARGIN): un piano si costruisce nel tempo.
3. DENTRO IL PIANO. Le carte chiave e utili dei due temi valgono di più (in PV:
   CHIAVE e UTILE), e di più ancora se hai già giocato altre carte del tema
   (le combo crescono: GROWTH per carta). Vale quando compri, nel draft, quando
   giochi e quando scegli i preludi.
4. LA CORPORAZIONE GIUSTA PER LA MANO. Una corporazione chiave di un tema vale di
   più se la mano ha tante carte di quel tema (Point Luna con tante carte Terra):
   bonus = CORP_FIT × peso della corporazione × quanto la mano sostiene il tema.

Tutti i pesi sono qui sotto: i test A/B (tools/ab_test.py --a-bot piani) dicono
quali funzionano. Il bot si può "forzare" su un piano (plan="giove+spazio") per
misurare ogni coppia.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path

from tm_sim import heuristics as h
from tm_sim.bots import RuleBot
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import ALL_CARDS
from tm_sim.corporations import ALL_CORPORATIONS
from tm_sim.game import EXPANSIONS, Game, Setup
from tm_sim.actions import ActionType
from tm_sim.board import is_city
from tm_sim.card_power import LEARN_FOLDER
from tm_sim.state import MAX_OCEANS, MAX_OXYGEN, MAX_TEMPERATURE, Player, Resource, TileType

PLAN_LEARN_FOLDER = LEARN_FOLDER / "piani"
TERRAFORMING_PROJECTS = {ActionType.ASTEROID, ActionType.AQUIFER}

THEMES_FILE = Path(__file__).with_name("temi.json")

KEY_FIT, USEFUL_FIT = 3.0, 1.0       # quanto una carta sostiene un tema
SURE = 1.5                           # carte giocate, corporazione e preludi: contano di più
PAIR_FIT = {2: 4.0, 1: 1.5}          # bonus della coppia: molto forte / buona
SWITCH_MARGIN = 5.0                  # quanto meglio deve essere un altro piano per cambiare
START_NOISE = 2.5                    # caso all'inizio, tra coppie quasi alla pari
KEY_VP, USEFUL_VP = 1.5, 0.5         # valore in più (PV) di una carta del piano
GROWTH = 0.12                        # +12% per ogni carta del tema già giocata (max 6)
CORP_FIT = 0.12                      # PV per (peso corporazione × sostegno del tema)
# Ciò che hai GIÀ costruito sostiene un tema come le carte (per unità di produzione o
# per città): tanta produzione di acciaio -> edifici, di titanio -> spazio e Giove...
BUILT_FIT = {"edifici": {Resource.STEEL: 1.5}, "spazio": {Resource.TITANIUM: 1.5},
             "giove": {Resource.TITANIUM: 0.75}, "calore": {Resource.HEAT: 0.75, Resource.ENERGY: 0.75},
             "piante": {Resource.PLANTS: 1.0}}
CITY_FIT = 1.5                       # per ogni tua città sulla mappa (tema città)
# Ritmo per distacco: chi è indietro rallenta la partita (non alza i parametri globali),
# chi è avanti la accelera. PACE_SCALE = PV di distacco per l'effetto pieno.
PACE_SCALE = 10.0
PACE_FROM_GENERATION = 3


TEMPO_UNTIL = 5


def load_plan_power(spec: str | Path, n_players: int = 5) -> dict[str, float]:
    """Le correzioni imparate dentro i piani (learn_piani.py): un file JSON, oppure
    "ultime" = le più recenti per quel numero di giocatori (vuoto se non ci sono)."""
    if str(spec) == "ultime":
        path = PLAN_LEARN_FOLDER / f"ultime_correzioni_piani_{n_players}_giocatori.json"
        if not path.exists():
            return {}
    else:
        path = Path(spec)
    return json.loads(path.read_text(encoding="utf-8")).get("correzioni_piano", {})


def plan_cards() -> dict[str, set[str]]:
    """Tema -> le carte segnate (★ e ✓): sono le uniche che ricevono un valore "nel piano"."""
    themes, _ = load_themes()
    return {key: set(weights) for key, weights in themes.items()}


def plan_prior() -> dict[str, float]:
    """Da dove parte l'apprendimento dentro i piani: le tue ★ (KEY_VP) e ✓ (USEFUL_VP)."""
    themes, _ = load_themes()
    return {f"{name}|{key}": (KEY_VP if w >= KEY_FIT else USEFUL_VP)
            for key, weights in themes.items() for name, w in weights.items()}


@lru_cache(maxsize=1)
def load_themes(path: str = str(THEMES_FILE)) -> tuple[dict, dict]:
    """(tema -> {carta: peso}, coppia -> 1 o 2). Pesi: chiave 3, utile 1."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    themes = {}
    for key, theme in data["temi"].items():
        weights = {name: USEFUL_FIT for name in theme.get("si", [])}
        weights.update({name: KEY_FIT for name in theme.get("chiave", [])})
        themes[key] = weights
    pairs = {tuple(k.split("+")): v for k, v in data["coppie"].items()}
    return themes, pairs


def known_cards(player: Player) -> tuple[list[str], list[str]]:
    """(carte sicure, carte possibili) di un giocatore: le sicure sono giocate,
    corporazione e preludi; le possibili sono in mano o offerte (draft, acquisto)."""
    sure = [c.name for c in player.played]
    if player.corporation is not None:
        sure.append(player.corporation.name)
    sure += [c.name for c in player.preludes]
    maybe = [c.name for c in player.hand] + [c.name for c in player.drafted]
    maybe += [c.name for c in player.draft_hand] + [c.name for c in player.prelude_choices]
    return sure, maybe


@lru_cache(maxsize=4)
def average_weight(path: str = str(THEMES_FILE)) -> dict[str, float]:
    """Quanto sostiene un tema, in media, una carta qualsiasi: i temi con tante carte
    segnate (spazio, terraformazione) non devono vincere solo perché sono grandi."""
    expansions = EXPANSIONS[Setup.PRELUDE]
    pool = (sum(1 for c in ALL_CARDS if c.expansion in expansions) + len(PRELUDE_CARDS)
            + sum(1 for c in ALL_CORPORATIONS if c.expansion in expansions))
    themes, _ = load_themes(path)
    return {key: sum(weights.values()) / pool for key, weights in themes.items()}


def theme_support(themes: dict, sure: list[str], maybe: list[str],
                  average: dict[str, float] | None = None) -> dict[str, float]:
    """Quanto la situazione sostiene ogni tema, IN PIÙ di quanto lo sosterrebbero
    carte prese a caso (così i temi grandi e piccoli partono alla pari)."""
    support = {}
    count = SURE * len(sure) + len(maybe)
    for key, weights in themes.items():
        expected = count * average[key] if average else 0.0
        support[key] = (SURE * sum(weights.get(n, 0.0) for n in sure)
                        + sum(weights.get(n, 0.0) for n in maybe)) - expected
    return support


def built_support(player: Player, board) -> dict[str, float]:
    """Quanto ciò che hai già costruito (produzioni, città) sostiene ogni tema."""
    support = {key: sum(w * max(0, player.production[r]) for r, w in weights.items())
               for key, weights in BUILT_FIT.items()}
    cities = sum(1 for space in board.spaces.values()
                 if is_city(space.tile) and space.owner == player.name)
    support["città"] = CITY_FIT * cities
    return support


def global_steps(game: Game, player: Player, action) -> int:
    """Di quanti passi questa mossa fa avanzare i parametri globali (temperatura,
    ossigeno, oceani): ogni passo avvicina la fine della partita."""
    planet = game.state.planet
    room_t = max(0, (MAX_TEMPERATURE - planet.temperature) // 2)
    room_o = max(0, MAX_OXYGEN - planet.oxygen)
    room_w = max(0, MAX_OCEANS - planet.oceans)
    t = action.type
    if t in (ActionType.ASTEROID, ActionType.CONVERT_HEAT):
        return min(1, room_t)
    if t is ActionType.AQUIFER:
        return min(1, room_w)
    if t in (ActionType.GREENERY, ActionType.CONVERT_PLANTS):
        return min(1, room_o)
    if t is ActionType.PLAY_CARD:
        card = next((c for c in player.hand if c.name == action.card), None)
        if card is None:
            return 0
        oceans = sum(1 for tile in card.tiles if getattr(tile, "tile", tile) is TileType.OCEAN)
        greenery = sum(1 for tile in card.tiles if getattr(tile, "tile", tile) is TileType.GREENERY)
        return (min(card.temperature_steps, room_t) + min(card.oxygen_steps + greenery, room_o)
                + min(oceans, room_w))
    return 0


def pair_scores(support: dict[str, float], pairs: dict) -> dict[tuple, float]:
    return {pair: support[pair[0]] + support[pair[1]] + PAIR_FIT[strength]
            for pair, strength in pairs.items()}


class PlanBot(RuleBot):
    """Il bot a regole che segue un piano (una coppia di temi). Vedi in cima al file."""

    name = "piani"

    def __init__(self, seed: int | None = None, plan: str | None = None,
                 plan_strength: float = 0.5, corp_fit: float = CORP_FIT,
                 themes_file: str | None = None, plan_power: dict | str | None = None,
                 tempo: float = 0.0, pace: float = 0.0, **options):
        super().__init__(seed, **options)
        # Valori IMPARATI dentro i piani (learn_piani.py): "carta|tema" -> PV in più.
        # Dove manca, valgono le tue ★ (KEY_VP) e ✓ (USEFUL_VP).
        if isinstance(plan_power, (str, Path)):
            plan_power = load_plan_power(plan_power)
        self.plan_power: dict[str, float] = plan_power or {}
        # Ritmo: con un piano "motore" (senza terraformazione) i progetti standard che
        # terraformano valgono `tempo` PV in meno fino alla generazione TEMPO_UNTIL
        # (accelerano una partita che a lui conviene lunga).
        self.tempo = tempo
        # Ritmo per distacco: PV per passo dei parametri globali, × quanto sei avanti
        # (+) o indietro (−) rispetto al migliore degli altri (vedi pace_bonus).
        self.pace = pace
        self.seed = seed if seed is not None else random.randrange(10 ** 9)
        self.themes, self.pairs = load_themes(themes_file or str(THEMES_FILE))
        self.average = average_weight(themes_file or str(THEMES_FILE))
        self.forced = tuple(plan.split("+")) if plan else None
        self.plan_strength = plan_strength
        self.corp_fit = corp_fit
        self._memory: dict[str, tuple[int, tuple]] = {}    # giocatore -> (generazione, piano)

    # --- il piano -----------------------------------------------------------------

    def plan_of(self, game: Game, player: Player) -> tuple[str, str]:
        if self.forced:
            return self.forced
        generation = game.state.generation
        remembered = self._memory.get(player.name)
        if remembered is not None and remembered[0] > generation:
            remembered = None                    # una partita nuova
        if remembered is not None and remembered[0] == generation and player.corporation is not None:
            return remembered[1]
        sure, maybe = known_cards(player)
        support = theme_support(self.themes, sure, maybe, self.average)
        for key, value in built_support(player, game.state.board).items():
            support[key] = support.get(key, 0.0) + value
        scores = pair_scores(support, self.pairs)
        if remembered is None or player.corporation is None:
            # All'inizio: un po' di caso tra coppie quasi alla pari, sempre lo stesso
            # per la stessa mano (le copie della partita devono scegliere uguale).
            noise = random.Random(f"{self.seed}|{player.name}|{'|'.join(sorted(maybe))}")
            plan = max(scores, key=lambda p: scores[p] + START_NOISE * noise.random())
        else:
            old = remembered[1]
            best = max(scores, key=scores.get)
            plan = best if scores[best] > scores.get(old, 0.0) + SWITCH_MARGIN else old
        self._memory[player.name] = (generation, plan)
        return plan

    def plan_bonus(self, game: Game, player: Player, name: str) -> float:
        """Quanto vale in più (in PV) una carta per il piano di questo giocatore."""
        plan = self.plan_of(game, player)
        played = {c.name for c in player.played}
        bonus = 0.0
        for theme in plan:
            weight = self.themes[theme].get(name, 0.0)
            if not weight:
                continue
            base = self.plan_power.get(f"{name}|{theme}")
            if base is None:
                base = KEY_VP if weight >= KEY_FIT else USEFUL_VP
            built = sum(1 for n in played if n in self.themes[theme])
            bonus += base * (1 + GROWTH * min(built, 6))
        return bonus

    def corporation_bonus(self, player: Player, name: str) -> float:
        """Una corporazione vale di più se la mano sostiene il suo tema (Point Luna e
        le carte Terra): peso della corporazione nel tema × sostegno della mano."""
        _, maybe = known_cards(player)
        best = 0.0
        for weights in self.themes.values():
            corp = weights.get(name, 0.0)
            if corp:
                hand = sum(weights.get(n, 0.0) for n in maybe if n != name)
                best = max(best, corp * hand)
        return self.corp_fit * best

    def correction(self, game: Game, name: str, player: Player | None = None,
                   extra: tuple | list = ()) -> float:
        value = super().correction(game, name, player, extra)
        if player is None or not self.plan_strength:
            return value
        if player.corporation is None and any(c.name == name for c in player.corporation_choices):
            bonus = self.corporation_bonus(player, name)
        else:
            bonus = self.plan_bonus(game, player, name)
        return value + self.plan_strength * bonus * h.vp_value(game)

    def pace_bonus(self, game: Game, player: Player, action) -> float:
        """Ritmo per distacco (PV): se sei indietro, alzare i parametri globali (che
        avvicina la fine) vale meno; se sei avanti, vale di più. Il distacco è la
        "forza" (punti + reddito futuro) rispetto al migliore degli altri."""
        if not self.pace or game.state.generation < PACE_FROM_GENERATION:
            return 0.0
        steps = global_steps(game, player, action)
        if not steps:
            return 0.0
        mine = h.player_strength(game, player)
        best = max(h.player_strength(game, p) for p in game.state.players if p is not player)
        lead = max(-1.0, min(1.0, (mine - best) / PACE_SCALE))
        return self.pace * lead * steps

    def score(self, game: Game, player: Player, action) -> float:
        value = super().score(game, player, action)
        if self.pace:
            value += self.pace_bonus(game, player, action) * h.vp_value(game)
        if (self.tempo and action.type in TERRAFORMING_PROJECTS
                and game.state.generation <= TEMPO_UNTIL
                and "terraformazione" not in self.plan_of(game, player)):
            value -= self.tempo * h.vp_value(game)
        return value

    def describe_plan(self, game: Game, player: Player) -> str:
        a, b = self.plan_of(game, player)
        return f"{a} + {b}"
