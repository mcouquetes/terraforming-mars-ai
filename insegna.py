"""Insegna al bot: guardi delle mani iniziali e dici cosa faresti.

Uso (dalla cartella del progetto):
    python insegna.py                 # 20 mani iniziali
    python insegna.py --mani 5        # quante mani
    python insegna.py --elenco        # le lezioni salvate e le accoppiate
    python insegna.py --forte "Earth Catapult"            # senza mano: carta fortissima
    python insegna.py --coppia "Earth Catapult + Point Luna"   # senza mano: accoppiata
    python learn.py                   # poi learn.py mette alla prova le tue accoppiate

Per ogni mano vedi, come al tavolo, 2 corporazioni (C1, C2), 4 preludi (P1-P4)
e 10 carte (1-10). Scegli corporazione, 2 preludi e le carte da comprare; poi
vedi cosa avrebbe fatto il bot. Infine indichi le ACCOPPIATE che ti hanno fatto
scegliere così e gli elementi FORTISSIMI DA SOLI, tutto sulla stessa riga:
    C1+3      la corporazione C1 con la carta 3
    3+7       la carta 3 con la carta 7
    P2+5      il preludio P2 con la carta 5
    4         la carta 4 è fortissima da sola (anche senza accoppiate)
    C2  P1    la corporazione C2, il preludio P1: fortissimi da soli
Se non indichi niente, il programma deduce alcune accoppiate: ogni carta che
compri tu e il bot no, insieme alla corporazione che hai scelto (con meno fiducia).

Le lezioni si salvano dopo ogni mano in risultati/insegnamenti.json: puoi
interrompere con q e riprendere quando vuoi (le mani già fatte non tornano).
Come le usa learn.py: vedi tm_sim/teaching.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tm_sim.describe import describe_corporation
from tm_sim.actions import CARD_PRICE
from tm_sim.bots import RuleBot
from tm_sim.card_power import resolve_corrections
from tm_sim.game import Game, Phase, Setup
from tm_sim.teaching import (
    STRONG_HINT,
    TEACH_FILE,
    direct_lesson,
    find_name,
    hypotheses,
    load_lessons,
    make_lesson,
    pair_key,
    save_lessons,
    strong_items,
)

FIRST_SEED = 900_000       # le mani delle lezioni: sempre le stesse, in ordine
HUMAN, OTHER = "Tu", "Avversario"


class Quit(Exception):
    pass


def ask(prompt: str) -> str:
    answer = input(prompt + "\n> ").strip()
    if answer.lower() == "q":
        raise Quit
    return answer


def ask_numbers(prompt: str, low: int, high: int, count: int | None = None,
                allow_empty: bool = False) -> list[int]:
    while True:
        parts = ask(prompt).replace(",", " ").split()
        if not parts and allow_empty:
            return []
        if all(p.isdigit() and low <= int(p) <= high for p in parts) and len(set(parts)) == len(parts):
            if count is None or len(parts) == count:
                return [int(p) for p in parts]
        need = f"{count} numeri" if count else "numeri"
        print(f"Scrivi {need} da {low} a {high}, separati da spazi (q = esci)")


def bot_choice(game: Game, corrections: str | None) -> dict:
    """Cosa sceglierebbe il bot a regole (con le correzioni imparate, se ci sono)."""
    sim = game.clone()
    me = sim.state.players[0]
    bot = RuleBot(1, card_power=corrections)
    while sim.phase is Phase.SETUP and sim.current_player is me:
        sim.apply(bot.choose(sim, sim.legal_actions()))
    return {"corporazione": me.corporation.name, "preludi": [p.name for p in me.preludes],
            "carte": [c.name for c in me.hand]}


def parse_reasons(text: str, labels: dict[str, str]) -> tuple[list[str], list[str]] | None:
    """"C1+3 3+7 4 P2" -> (accoppiate, elementi forti da soli); None se qualcosa non va."""
    pairs, strong = [], []
    for token in text.replace(",", " ").split():
        left, plus, right = token.upper().partition("+")
        if not plus:
            if left not in labels:
                return None
            strong.append(labels[left])
            continue
        if left not in labels or right not in labels or left == right:
            return None
        pairs.append(pair_key(labels[left], labels[right]))
    return pairs, strong


def teach_hand(seed: int, n_players: int, number: int, total: int,
               corrections: str | None) -> dict:
    names = [HUMAN] + [f"{OTHER} {i}" for i in range(1, n_players)]
    game = Game(names, seed=seed, setup=Setup.PRELUDE, draft=True)
    me = game.state.players[0]
    corps, preludes, cards = me.corporation_choices, me.prelude_choices, me.drafted
    labels = {f"C{i}": c.name for i, c in enumerate(corps, 1)}
    labels |= {f"P{i}": p.name for i, p in enumerate(preludes, 1)}
    labels |= {str(i): c.name for i, c in enumerate(cards, 1)}

    print(f"\n{'=' * 70}\nMANO {number} di {total}   (seed {seed})")
    print("\nCORPORAZIONI")
    for i, corp in enumerate(corps, 1):
        print(f"  C{i}. {describe_corporation(corp)}")
    print("\nPRELUDI (ne tieni 2)")
    for i, prelude in enumerate(preludes, 1):
        print(f"  P{i}. {prelude.describe()}")
    print(f"\nCARTE ({CARD_PRICE} M€ l'una per comprarle)")
    for i, card in enumerate(cards, 1):
        print(f"  {i:>2}. {card.describe()}")
    print()

    corp = corps[ask_numbers("Quale corporazione? (1 o 2)", 1, len(corps), 1)[0] - 1]
    chosen_preludes = [preludes[i - 1] for i in
                       ask_numbers("Quali 2 preludi? (es. 1 3)", 1, len(preludes), 2)]
    while True:
        picks = ask_numbers("Quali carte compri? (es. 2 5 7; invio = nessuna)", 1, len(cards),
                            allow_empty=True)
        if len(picks) * CARD_PRICE <= corp.starting_megacredits:
            break
        print(f"Con {corp.name} hai {corp.starting_megacredits} M€: al massimo "
              f"{corp.starting_megacredits // CARD_PRICE} carte")
    mine = {"corporazione": corp.name, "preludi": [p.name for p in chosen_preludes],
            "carte": [cards[i - 1].name for i in picks]}

    bot = bot_choice(game, corrections)
    print("\nIL BOT AVREBBE SCELTO:")
    print(f"  {bot['corporazione']}, preludi {', '.join(bot['preludi'])}")
    print(f"  carte: {', '.join(bot['carte']) or 'nessuna'}")
    only_mine = [c for c in mine["carte"] if c not in bot["carte"]]
    only_bot = [c for c in bot["carte"] if c not in mine["carte"]]
    if only_mine:
        print(f"  Tu sì, il bot no: {', '.join(only_mine)}")
    if only_bot:
        print(f"  Il bot sì, tu no: {', '.join(only_bot)}")
    if not only_mine and not only_bot and mine["corporazione"] == bot["corporazione"]:
        print("  Stesse scelte!")

    print("\nPerché? Indica le ACCOPPIATE (C1+3, 3+7, P2+5...) e/o gli elementi FORTISSIMI DA")
    print("SOLI (3, C1, P2...), tutto sulla stessa riga. Esempio: C1+3 3+7 4 P2")
    print("(invio = niente, deduco le accoppiate dalle differenze con il bot)")
    while True:
        reasons = parse_reasons(ask(""), labels)
        if reasons is not None:
            break
        print("Non ho capito: coppie come C1+3 o 3+7, singoli come 4, C2 o P1, separati da spazi")
    pairs, strong = reasons
    for key in pairs:
        print(f"  Accoppiata: {key}")
    for name in strong:
        print(f"  Fortissima da sola: {name}")
    offer = {"corporazioni": [c.name for c in corps], "preludi": [p.name for p in preludes],
             "carte": [c.name for c in cards]}
    lesson = make_lesson(seed, offer, mine, bot, pairs, strong)
    if not pairs and lesson["coppie_dedotte"]:
        print("  Dedotte: " + ", ".join(lesson["coppie_dedotte"]))
    return lesson


def resolve(text: str) -> str:
    name, similar = find_name(text)
    if name is None:
        hint = f" Forse: {', '.join(similar)}?" if similar else ""
        raise SystemExit(f"Non conosco \"{text}\".{hint}")
    return name


def teach_directly(path: Path, strong_texts: list[str], pair_texts: list[str]) -> None:
    """--forte / --coppia: lezioni senza mano."""
    strong = [resolve(t) for t in strong_texts]
    pairs = []
    for text in pair_texts:
        left, plus, right = text.partition("+")
        if not plus:
            raise SystemExit(f"Un'accoppiata si scrive con il +: \"{text}\"")
        a, b = resolve(left), resolve(right)
        if a == b:
            raise SystemExit(f"Un'accoppiata vuole due elementi diversi: \"{text}\"")
        pairs.append(pair_key(a, b))
    lessons = load_lessons(path)
    lessons.append(direct_lesson(lessons, strong, pairs))
    save_lessons(lessons, path)
    for name in strong:
        print(f"Fortissima da sola: {name}  (learn.py la fa partire da almeno {STRONG_HINT:+.0f} PV "
              f"sopra la stima delle regole, poi decidono le partite)")
    for key in pairs:
        print(f"Accoppiata da verificare: {key}")
    print(f"Salvato in {path}. Ora lancia learn.py.")


def show_lessons(path: Path) -> None:
    lessons = load_lessons(path)
    if not lessons:
        print("Nessuna lezione salvata: lancia python insegna.py")
        return
    print(f"{len(lessons)} lezioni in {path}")
    for lesson in lessons:
        mine = lesson["scelta"]
        if not mine["corporazione"]:
            told = [f"forte: {n}" for n in lesson.get("forti", [])] + lesson.get("coppie", [])
            print(f"  {lesson['seed']} (senza mano): {', '.join(told)}")
            continue
        print(f"  seed {lesson['seed']}: {mine['corporazione']} + {', '.join(mine['preludi'])}; "
              f"carte: {', '.join(mine['carte']) or 'nessuna'}")
    hints = hypotheses(lessons)
    print(f"\nAccoppiate da mettere alla prova con learn.py ({len(hints)}), con la fiducia iniziale:")
    for key, value in sorted(hints.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {value:+.1f} PV  {key}")
    strong = strong_items(lessons)
    if strong:
        print(f"\nFortissimi da soli ({len(strong)}): spinta di {STRONG_HINT:+.0f} PV a lezione")
        for name, times in sorted(strong.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {name}" + (f"  (in {times} lezioni)" if times > 1 else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Insegna al bot le accoppiate forti delle mani iniziali.")
    parser.add_argument("--mani", type=int, default=20, help="quante mani (predefinito: 20)")
    parser.add_argument("--giocatori", type=int, default=2, choices=range(2, 6),
                        help="giocatori al tavolo (cambia solo le carte distribuite)")
    parser.add_argument("--file", default=str(TEACH_FILE), help="dove salvare le lezioni")
    parser.add_argument("--elenco", action="store_true", help="mostra le lezioni salvate ed esci")
    parser.add_argument("--forte", action="append", default=[], metavar="NOME",
                        help="senza mano: una carta, un preludio o una corporazione fortissimi da "
                             "soli (si può ripetere)")
    parser.add_argument("--coppia", action="append", default=[], metavar="\"A + B\"",
                        help="senza mano: un'accoppiata da verificare (si può ripetere)")
    args = parser.parse_args()
    path = Path(args.file)
    if args.elenco:
        show_lessons(path)
        return
    if args.forte or args.coppia:
        teach_directly(path, args.forte, args.coppia)
        return

    lessons = load_lessons(path)
    done = {lesson["seed"] for lesson in lessons}
    try:        # il bot più recente (prima quello imparato a mani forzate, se c'è)
        corrections = str(resolve_corrections("ultime", args.giocatori, True))
    except SystemExit:
        corrections = None
    print(f"Lezioni già salvate: {len(lessons)}. Ora {args.mani} mani nuove (q per uscire).")
    seed = FIRST_SEED
    taught = 0
    try:
        while taught < args.mani:
            if seed not in done:
                lessons.append(teach_hand(seed, args.giocatori, taught + 1, args.mani, corrections))
                save_lessons(lessons, path)       # salvata subito: si può interrompere
                taught += 1
            seed += 1
    except (Quit, EOFError):
        print("\nInterrotto.")
    print(f"\n{taught} mani insegnate in questa sessione, {len(lessons)} in tutto ({path}).")
    print(f"Accoppiate da mettere alla prova: {len(hypotheses(lessons))}. Ora lancia: python learn.py")


if __name__ == "__main__":
    sys.exit(main())
