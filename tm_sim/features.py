"""La "fotografia" di una partita vista da un giocatore: un elenco fisso di numeri.

Serve alla funzione di valore (tm_sim/value.py): un modello che, guardando questi
numeri, prevede con quanti punti il giocatore finirà rispetto agli avversari.
Il modello non sa niente delle regole: impara dai numeri quali situazioni portano
a vincere. Per questo la fotografia deve contenere ciò che conta per il futuro:

- il pianeta: quanto manca alla fine (temperatura, ossigeno, oceani, generazione);
- il giocatore: punti, TR, risorse, produzioni, tag, tessere, carte in mano;
- gli avversari: il più forte e la media (punti, TR, produzioni);
- le differenze tra il giocatore e il più forte degli altri (gli alberi del modello
  le usano meglio delle cifre assolute);
- la corporazione e le carte blu in gioco (una casella 0/1 ciascuna): i loro effetti
  durano tutta la partita, e il modello impara quanto valgono e QUANDO;
- la QUALITÀ della mano e del gioco, secondo ciò che il bot ha imparato (`judge`, un
  bot a regole con le correzioni di learn.py): quanto valgono le carte in mano
  adesso (stima delle regole + correzione + scostamento della fase), quante se ne
  possono giocare subito, quante non si potranno giocare mai, quanto rendono in più
  le carte già giocate e le accoppiate confermate.

Ogni numero ha un nome (FEATURE_NAMES), così si può capire cosa guarda il modello.
"""

from __future__ import annotations

from tm_sim import heuristics as h
from tm_sim.board import TileType
from tm_sim.card_list import ALL_CARDS
from tm_sim.cards import CardType, Tag
from tm_sim.corporations import ALL_CORPORATIONS
from tm_sim.state import MAX_OCEANS, MAX_OXYGEN, MAX_TEMPERATURE, Resource

TAGS = [t for t in Tag if t is not Tag.EVENT]
RESOURCES = list(Resource)
ACTIVE_CARDS = sorted(c.name for c in ALL_CARDS if c.type is CardType.ACTIVE)
CORPORATIONS = sorted(c.name for c in ALL_CORPORATIONS)
_ACTIVE_INDEX = {name: i for i, name in enumerate(ACTIVE_CARDS)}
_CORP_INDEX = {name: i for i, name in enumerate(CORPORATIONS)}


def _names() -> list[str]:
    names = ["giocatori", "generazione", "passi_temperatura", "passi_ossigeno", "oceani_mancanti",
             "parametri_mancanti", "ho_passato", "avversari_ancora_attivi"]
    names += ["punti", "tr", "carte_in_mano", "costo_mano", "pv_stampati_mano", "carte_giocate",
              "eventi_giocati", "città", "foreste", "risorse_sulle_carte"]
    names += [f"risorsa_{r.name.lower()}" for r in RESOURCES]
    names += [f"produzione_{r.name.lower()}" for r in RESOURCES]
    names += [f"tag_{t.name.lower()}" for t in TAGS]
    names += [f"tag_mano_{t.name.lower()}" for t in TAGS]
    names += ["avv_max_punti", "avv_media_punti", "avv_max_tr", "avv_max_prod_mc", "avv_max_prod_piante",
              "avv_max_prod_calore", "avv_max_carte_giocate"]
    names += ["diff_punti_max", "diff_punti_media", "diff_tr_max", "diff_prod_mc_max", "diff_carte_giocate_max"]
    names += [f"corp_{n}" for n in CORPORATIONS]
    names += [f"blu_{n}" for n in ACTIVE_CARDS]
    names += QUALITY_NAMES
    return names


QUALITY_NAMES = ["mano_valore_pv", "mano_valore_top3_pv", "mano_carte_buone", "mano_giocabili_ora",
                 "mano_mai_giocabili", "correzioni_giocate_pv", "coppie_attive_pv",
                 "avv_max_correzioni_giocate_pv", "diff_correzioni_giocate_max"]


FEATURE_NAMES = _names()
N_FEATURES = len(FEATURE_NAMES)


def features(game, player, judge=None) -> list[float]:
    """La fotografia della partita vista da `player` (lunga N_FEATURES).

    judge: il bot a regole con le correzioni imparate, per la qualità di mano e gioco
    (senza: solo le stime delle regole, correzioni a zero)."""
    state = game.state
    planet = state.planet
    players = state.players
    others = [p for p in players if p is not player]
    board = state.board

    temp_left = (MAX_TEMPERATURE - planet.temperature) / 2
    oxy_left = MAX_OXYGEN - planet.oxygen
    oceans_left = MAX_OCEANS - planet.oceans
    index = players.index(player)
    passed = index in game.passed
    active_opponents = sum(1 for i, p in enumerate(players) if p is not player and i not in game.passed)

    score = game.score(player)
    others_score = [game.score(p) for p in others]
    hand = player.hand
    played = player.played
    cities = greeneries = 0
    for space in board.tiles_of(player.name):
        if space.tile is TileType.GREENERY:
            greeneries += 1
        elif space.tile in (TileType.CITY, TileType.CAPITAL):
            cities += 1

    row = [len(players), state.generation, temp_left, oxy_left, oceans_left,
           temp_left + oxy_left + oceans_left, float(passed), active_opponents]
    row += [score, player.terraform_rating, len(hand), sum(c.cost for c in hand),
            sum(c.victory_points or 0 for c in hand), len(played),
            sum(1 for c in played if c.type is CardType.EVENT), cities, greeneries,
            sum(player.card_resources.values())]
    row += [player.resources[r] for r in RESOURCES]
    row += [player.production[r] for r in RESOURCES]
    row += [player.tag_count(t, wild=False) for t in TAGS]
    hand_tags = dict.fromkeys(TAGS, 0)
    for card in hand:
        if card.type is not CardType.EVENT:
            for tag, n in card.tags.items():
                if tag in hand_tags:
                    hand_tags[tag] += n
    row += [hand_tags[t] for t in TAGS]

    mc = Resource.MEGACREDITS
    max_score = max(others_score)
    mean_score = sum(others_score) / len(others_score)
    max_tr = max(p.terraform_rating for p in others)
    max_mc = max(p.production[mc] for p in others)
    max_played = max(len(p.played) for p in others)
    row += [max_score, mean_score, max_tr, max_mc,
            max(p.production[Resource.PLANTS] for p in others),
            max(p.production[Resource.HEAT] for p in others), max_played]
    row += [score - max_score, score - mean_score, player.terraform_rating - max_tr,
            player.production[mc] - max_mc, len(played) - max_played]

    corp = [0.0] * len(CORPORATIONS)
    if player.corporation is not None and player.corporation.name in _CORP_INDEX:
        corp[_CORP_INDEX[player.corporation.name]] = 1.0
    blue = [0.0] * len(ACTIVE_CARDS)
    for card in played:
        i = _ACTIVE_INDEX.get(card.name)
        if i is not None:
            blue[i] = 1.0
    return row + corp + blue + quality(game, player, others, judge)


def quality(game, player, others, judge) -> list[float]:
    """La qualità della mano e delle carte giocate (vedi QUALITY_NAMES), in PV."""
    vp = h.vp_value(game)
    money = h.money_value(game, player)
    active = player.active_cards()
    rules = game.payment_rules(player, active)
    leeway = game.requirement_leeway(player, active)
    values = []
    playable = dead = 0
    for card in player.hand:
        delay = h.requirement_delay(game, player, card)
        if delay is None:
            dead += 1
            continue
        cost = game.card_cost(player, card, active)
        value = h.card_value(game, player, card, delay) - cost * money
        if judge is not None:
            value += judge.correction(game, card.name, player)
        values.append(value / vp)
        if delay == 0 and card.can_be_played(game.state, player, cost, game.rules_for_card(card, rules),
                                             leeway, game.payment_microbes(player, card, active)):
            playable += 1
    good = sorted((v for v in values if v > 0), reverse=True)
    mine = learned(player, judge)
    best_other = max(learned(p, judge) for p in others)
    return [sum(good), sum(good[:3]), len(good), playable, dead,
            mine, pair_bonus(player, judge), best_other, mine - best_other]


def _owned(player) -> set[str]:
    names = {c.name for c in player.played} | {c.name for c in player.preludes}
    if player.corporation is not None:
        names.add(player.corporation.name)
    return names


def learned(player, judge) -> float:
    """Quanti PV in più (o in meno) delle stime delle regole rendono, secondo le
    correzioni imparate, la corporazione, i preludi e le carte giocate."""
    if judge is None or not judge.corrections:
        return 0.0
    return sum(judge.corrections.get(name, 0.0) for name in _owned(player))


def pair_bonus(player, judge) -> float:
    """Le accoppiate confermate che il giocatore ha completato (PV)."""
    if judge is None or not judge.pairs:
        return 0.0
    owned = _owned(player)
    total = 0.0
    for name in owned:
        for partner, value in judge.pairs.get(name, ()):
            if partner in owned:
                total += value
    return total / 2          # ogni accoppiata si conta da entrambe le parti
