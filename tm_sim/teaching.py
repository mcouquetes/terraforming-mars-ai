"""Le lezioni del giocatore umano: accoppiate forti da verificare con le simulazioni.

COME FUNZIONA
1. Con insegna.py guardi delle mani iniziali (corporazioni, preludi, 10 carte) e
   dici cosa faresti, indicando le ACCOPPIATE che ti hanno fatto scegliere così
   (per esempio "Ecoline + Arctic Algae" o "Fish + Large Convoy").
   Puoi indicare anche singole carte, preludi o corporazioni FORTISSIME DA SOLE
   (a prescindere dalle accoppiate): diventano una spinta sulla loro correzione.
   Le lezioni si salvano in risultati/insegnamenti.json.
2. learn.py trasforma ogni accoppiata in un'IPOTESI: "giocate insieme, valgono
   più delle due carte prese da sole". Per metterla alla prova:
   - il bot parte fidandosi di te: dà all'accoppiata un bonus iniziale (in PV),
     così la compra e la gioca davvero insieme;
   - in una parte delle partite di allenamento l'accoppiata viene messa apposta
     nella mano iniziale di un giocatore (altrimenti capiterebbe troppo di rado
     per misurarla);
   - la regressione (tm_sim/card_power.py) misura quanto vale davvero l'accoppiata
     IN PIÙ delle due carte da sole. Con pochi dati il bonus resta vicino alla
     tua fiducia, con tanti dati decidono le partite: se l'accoppiata non funziona,
     il bonus scende a zero (o sotto).
"""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.corporations import CORPORATIONS_BY_NAME

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEACH_FILE = PROJECT_ROOT / "risultati" / "insegnamenti.json"

EXPLICIT_HINT = 3.0     # PV di fiducia iniziale per un'accoppiata indicata da te
INFERRED_HINT = 1.5     # ...e per una dedotta (carta che compri tu e il bot no + tua corporazione)
PAIR_SEPARATOR = " + "

PRELUDES_BY_NAME = {p.name: p for p in PRELUDE_CARDS}


def pair_key(a: str, b: str) -> str:
    """Il nome di un'accoppiata, sempre nello stesso ordine: "Arctic Algae + EcoLine"."""
    first, second = sorted((a, b))
    return f"{first}{PAIR_SEPARATOR}{second}"


def split_pair(key: str) -> tuple[str, str]:
    a, _, b = key.partition(PAIR_SEPARATOR)
    return a, b


def load_lessons(path: Path = TEACH_FILE) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("lezioni", [])


def save_lessons(lessons: list[dict], path: Path = TEACH_FILE) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"lezioni": lessons}, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def make_lesson(seed: int, offer: dict, mine: dict, bot: dict, explicit: list[str],
                strong: list[str] = ()) -> dict:
    """Una lezione: la mano offerta, la tua scelta, quella del bot, le accoppiate e
    gli elementi che reputi fortissimi da soli (`strong`).

    Se non indichi né accoppiate né elementi forti, deduce alcune accoppiate: ogni
    carta che compri tu e il bot no, insieme alla corporazione che hai scelto
    (fiducia più bassa)."""
    inferred = []
    if not explicit and not strong:
        for card in mine["carte"]:
            if card not in bot["carte"]:
                inferred.append(pair_key(card, mine["corporazione"]))
    return {"seed": seed, "data": date.today().isoformat(), "offerta": offer,
            "scelta": mine, "bot": bot, "coppie": sorted(set(explicit)),
            "coppie_dedotte": sorted(set(inferred)), "forti": sorted(set(strong))}


def hypotheses(lessons: list[dict]) -> dict[str, float]:
    """Le accoppiate da verificare, con la fiducia iniziale (in PV).

    Indicata esplicitamente: EXPLICIT_HINT; solo dedotta: INFERRED_HINT. Se la stessa
    accoppiata compare in più lezioni, la fiducia cresce un po' (fino al doppio)."""
    counts: dict[str, list[float]] = {}
    for lesson in lessons:
        for key in lesson.get("coppie", []):
            counts.setdefault(key, []).append(EXPLICIT_HINT)
        for key in lesson.get("coppie_dedotte", []):
            counts.setdefault(key, []).append(INFERRED_HINT)
    result = {}
    for key, hints in counts.items():
        a, b = split_pair(key)
        if not (known(a) and known(b)):
            continue                      # carta rinominata o tolta: si ignora
        strongest = max(hints)
        result[key] = min(2 * strongest, strongest * (1 + 0.25 * (len(hints) - 1)))
    return result


SINGLE_HINT = 1.5      # PV: spinta per una scelta tua diversa da quella del bot
STRONG_HINT = 3.0      # PV: spinta per un elemento che hai indicato come fortissimo da solo
MAX_SINGLE_HINT = 4.0  # spinta massima per un elemento, sommando più lezioni
MAX_STRONG_HINT = 6.0  # ...se l'hai indicato come fortissimo (più lezioni lo confermano)


def choice_hints(lessons: list[dict]) -> dict[str, float]:
    """Le tue SCELTE nelle lezioni, diverse da quelle del bot, come spinte (in PV):
    + per ciò che hai preso tu e il bot no (carte comprate, preludi, corporazione),
    - per ciò che ha preso il bot e tu no. Più lezioni sulla stessa carta si sommano.
    In più, gli elementi indicati come FORTISSIMI DA SOLI ricevono STRONG_HINT a
    lezione (fino a MAX_STRONG_HINT)."""
    hints: dict[str, float] = {}
    strong = {name for lesson in lessons for name in lesson.get("forti", [])}

    def push(name: str, amount: float) -> None:
        if known(name):
            cap = MAX_STRONG_HINT if name in strong else MAX_SINGLE_HINT
            hints[name] = max(-cap, min(cap, hints.get(name, 0.0) + amount))

    for lesson in lessons:
        mine, bot = lesson["scelta"], lesson["bot"]
        for key in ("carte", "preludi"):
            for name in set(mine[key]) - set(bot[key]):
                push(name, SINGLE_HINT)
            for name in set(bot[key]) - set(mine[key]):
                push(name, -SINGLE_HINT)
        if mine["corporazione"] != bot["corporazione"]:
            push(mine["corporazione"], SINGLE_HINT)
            push(bot["corporazione"], -SINGLE_HINT)
        for name in lesson.get("forti", []):
            push(name, STRONG_HINT)
    return {k: v for k, v in hints.items() if v}


def strong_items(lessons: list[dict]) -> dict[str, int]:
    """Gli elementi indicati come fortissimi da soli, con quante volte."""
    counts: dict[str, int] = {}
    for lesson in lessons:
        for name in lesson.get("forti", []):
            counts[name] = counts.get(name, 0) + 1
    return counts


def known(name: str) -> bool:
    return name in CARDS_BY_NAME or name in PRELUDES_BY_NAME or name in CORPORATIONS_BY_NAME


def all_names() -> list[str]:
    return sorted(set(CARDS_BY_NAME) | set(PRELUDES_BY_NAME) | set(CORPORATIONS_BY_NAME))


def find_name(text: str) -> tuple[str | None, list[str]]:
    """Il nome esatto di una carta/preludio/corporazione scritto in qualunque modo
    ("earth catapult" -> "Earth Catapult"); se non c'è, i nomi più simili."""
    import difflib
    wanted = " ".join(text.split()).lower()
    names = all_names()
    for name in names:
        if name.lower() == wanted:
            return name, []
    starts = [n for n in names if n.lower().startswith(wanted)]
    if len(starts) == 1:
        return starts[0], []
    lowered = {n.lower(): n for n in names}
    close = difflib.get_close_matches(wanted, list(lowered), n=4, cutoff=0.6)
    return None, starts[:4] or [lowered[c] for c in close]


def direct_lesson(lessons: list[dict], strong: list[str], pairs: list[str]) -> dict:
    """Una lezione SENZA mano: "questa carta è fortissima", "queste due vanno insieme".
    Vale come le altre (spinta e accoppiate da verificare), ma non sposta altre carte."""
    number = 1 + sum(1 for lesson in lessons if str(lesson.get("seed", "")).startswith("diretta"))
    empty = {"corporazione": "", "preludi": [], "carte": []}
    return {"seed": f"diretta-{number}", "data": date.today().isoformat(), "offerta": {},
            "scelta": empty, "bot": dict(empty), "coppie": sorted(set(pairs)),
            "coppie_dedotte": [], "forti": sorted(set(strong))}


# ---------------------------------------------------------------------------
# Mani "truccate": mettere un'accoppiata nell'offerta iniziale di un giocatore
# ---------------------------------------------------------------------------

def plant_pair(game, player, key: str, rng: random.Random) -> bool:
    """Mette le due metà dell'accoppiata nell'offerta iniziale di `player`
    (corporazioni, preludi o 10 carte), scambiandole con altre: nessuna carta
    si crea o si perde. Una corporazione piantata diventa l'unica scelta, così
    viene presa davvero. Restituisce False se non si può (partita già iniziata)."""
    if player.corporation is not None or not player.drafted:
        return False
    names = split_pair(key)
    for name in names:
        if name in CORPORATIONS_BY_NAME:
            _swap_in(game, player, "corporation_choices", name, (), rng)
            chosen = next(c for c in player.corporation_choices if c.name == name)
            others = [c for c in player.corporation_choices if c is not chosen]
            game.corporation_deck.extend(others)      # le altre tornano nel mazzo
            player.corporation_choices = [chosen]
        elif name in PRELUDES_BY_NAME:
            if not player.prelude_choices:
                return False
            _swap_in(game, player, "prelude_choices", name, names, rng)
        elif name in CARDS_BY_NAME:
            _swap_in(game, player, "drafted", name, names, rng)
        else:
            return False
    return True


def _containers(game, attribute: str) -> list[list]:
    """Dove può trovarsi una carta di quel tipo prima che la partita inizi."""
    players = game.state.players
    if attribute == "corporation_choices":
        return [game.corporation_deck] + [p.corporation_choices for p in players]
    if attribute == "prelude_choices":
        return [game.prelude_deck] + [p.prelude_choices for p in players]
    return [game.deck, game.discard_pile] + [p.drafted for p in players] + [p.hand for p in players]


def _swap_in(game, player, attribute: str, name: str, keep: tuple, rng: random.Random) -> None:
    mine = getattr(player, attribute)
    if any(c.name == name for c in mine):
        return
    for container in _containers(game, attribute):
        if container is mine:
            continue
        for i, card in enumerate(container):
            if card.name == name:
                replaceable = [j for j, c in enumerate(mine) if c.name not in keep]
                j = rng.choice(replaceable)
                container[i], mine[j] = mine[j], card        # scambio: niente si perde
                return
