"""Le mani campione: quanto era forte DAVVERO la mano di chi ha vinto?

Uso (dalla cartella del progetto):
    python mani_campione.py                       # 20 giri, 500 partite di prova, 5 giocatori
    python mani_campione.py --giri 5 --partite 100     # prova veloce
    python mani_campione.py --bonus-mano 20       # spinta più forte a usare la mano iniziale
    python mani_campione.py --correzioni ultime   # bot che ha imparato (predefinito: regole di base)
    python mani_campione.py --processi 4          # core da usare (predefinito: tutti meno 2)

COME FUNZIONA (un giro)
1. Si gioca una partita nuova a "mani forzate": ognuno riceve a caso 1
   corporazione, 2 preludi e 10 carte, e DEVE comprarle tutte (PhoboLog, con
   23 M€, al massimo 7). Il bot è fortemente spinto a giocare tutte le carte
   iniziali (--bonus-mano, in M€) e non le vende, a meno che siano ingiocabili.
2. La mano di chi ha vinto diventa la "mano campione" da mettere alla prova.
3. Si giocano --partite partite con la mano campione fissata (a turno in ogni
   posto) contro 4 mani avversarie sempre diverse.
4. Risultato: % di vittorie (con 5 giocatori una mano media vince il 20%),
   punti in più rispetto alla media del tavolo, posizione media.
Poi si passa al giro dopo, con una partita nuova e un nuovo vincitore.

PERCHÉ È INTERESSANTE
Chi vince una partita ha avuto in parte una buona mano, in parte fortuna (le
carte pescate dopo, l'ordine di gioco, gli avversari). Rigiocando la stessa
mano 500 volte la fortuna si media: resta quanto valeva la mano.

I risultati si salvano in risultati/mani_campione/<data_ora>/:
  mani.csv     una riga per mano (apribile con Excel)
  mani.json    le mani complete, per riusarle
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import time
from datetime import datetime
from pathlib import Path

from tm_sim.bots import RuleBot
from tm_sim.card_power import resolve_corrections
from tm_sim.game import Game, Setup, StartingHand
from tm_sim.parallel import choose_processes, run_in_parallel, split_seeds

SEEDS_PER_ROUND = 1_000_000      # ogni giro usa seed diversi: partite sempre nuove
DEFAULT_BONUS = 10.0             # M€ per giocare una carta della mano iniziale
OUTPUT_FOLDER = Path("risultati") / "mani_campione"


def make_bots(game: Game, seed: int, options: dict) -> dict[str, RuleBot]:
    return {p.name: RuleBot(seed * 10 + i, **options) for i, p in enumerate(game.state.players)}


def play(seed: int, n_players: int, draft: bool, options: dict,
         hands: dict[int, StartingHand] | None = None) -> Game:
    """Una partita a mani forzate (con eventuali mani imposte a certi posti)."""
    names = [f"Posto {i + 1}" for i in range(n_players)]
    game = Game(names, seed=seed, setup=Setup.PRELUDE, draft=draft, forced_start=True,
                hands=hands)
    bots = make_bots(game, seed, options)
    while not game.is_over():
        game.apply(bots[game.current_player.name].choose(game, game.legal_actions()), check=False)
    return game


def hand_of(game: Game, name: str) -> StartingHand:
    player = next(p for p in game.state.players if p.name == name)
    return StartingHand(player.corporation.name, player.starting_preludes, player.starting_hand)


def winner_of(game: Game) -> str:
    """Chi ha vinto (a parità di punti e di M€, il primo in ordine di posto)."""
    return game.winners()[0]


def test_games(job: tuple) -> list[tuple[float, float, float]]:
    """Le partite di prova di un gruppo di seed: per ognuna (vittoria, punti in più
    della media degli altri, posizione). La mano campione ruota tra i posti."""
    seeds, first_seed, hand, n_players, draft, options = job
    results = []
    for seed in seeds:
        seat = (seed - first_seed) % n_players
        game = play(seed, n_players, draft, options, {seat: hand})
        name = game.state.players[seat].name
        scores = game.scores()
        winners = game.winners()
        win = (name in winners) / len(winners)
        others = [s for n, s in scores.items() if n != name]
        diff = scores[name] - sum(others) / len(others)
        position = 1 + sum(s > scores[name] for s in scores.values())
        results.append((win, diff, float(position)))
    return results


def margin(values: list[float]) -> float:
    return 1.96 * statistics.stdev(values) / math.sqrt(len(values)) if len(values) > 1 else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Quanto è forte davvero la mano di chi vince?")
    parser.add_argument("--giri", type=int, default=20, help="quante mani campione (predefinito: 20)")
    parser.add_argument("--partite", type=int, default=500,
                        help="partite di prova per ogni mano (predefinito: 500)")
    parser.add_argument("--giocatori", type=int, default=5, choices=range(2, 6))
    parser.add_argument("--bonus-mano", type=float, default=DEFAULT_BONUS,
                        help="M€ di bonus per giocare una carta della mano iniziale (predefinito: 10)")
    parser.add_argument("--correzioni", default=None,
                        help="'ultime' o un file: bot che ha imparato (predefinito: regole di base)")
    parser.add_argument("--senza-draft", dest="draft", action="store_false",
                        help="partite senza draft (predefinito: con il draft)")
    parser.add_argument("--processi", type=int, default=None)
    parser.add_argument("--primo-seed", type=int, default=0)
    args = parser.parse_args()

    options = {"random_corporation": True, "starting_hand_bonus": args.bonus_mano}
    if args.correzioni:
        path = resolve_corrections(args.correzioni, args.giocatori, args.draft)
        options["card_power"] = str(path)
        print(f"Bot con le correzioni di {path}")
    else:
        print("Bot a regole di base (senza correzioni imparate)")
    processes = choose_processes(args.processi)
    expected = 100 / args.giocatori
    print(f"{args.giri} giri, {args.partite} partite di prova a mano, {args.giocatori} giocatori, "
          f"bonus mano iniziale {args.bonus_mano:g} M€, {processes} "
          f"{'processo' if processes == 1 else 'processi'}. Una mano media vince il {expected:.0f}%.")

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    folder = OUTPUT_FOLDER / stamp
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    start = time.perf_counter()
    for round_number in range(1, args.giri + 1):
        base = (args.primo_seed + round_number) * SEEDS_PER_ROUND
        discovery = play(base, args.giocatori, args.draft, options)
        winner = winner_of(discovery)
        hand = hand_of(discovery, winner)
        first = base + 1
        seeds = list(range(first, first + args.partite))
        jobs = [(chunk, first, hand, args.giocatori, args.draft, options)
                for chunk in split_seeds(seeds, max(processes * 4, 1))]
        results = [r for chunk in run_in_parallel(test_games, jobs, processes) for r in chunk]
        wins = [w for w, _, _ in results]
        diffs = [d for _, d, _ in results]
        positions = [p for _, _, p in results]
        row = {
            "giro": round_number, "corporazione": hand.corporation,
            "preludi": ", ".join(hand.preludes), "carte": ", ".join(hand.cards),
            "punti_partita_vinta": discovery.scores()[winner],
            "vittorie_pct": round(100 * statistics.mean(wins), 1),
            "margine_vittorie": round(100 * margin(wins), 1),
            "punti_sopra_media": round(statistics.mean(diffs), 2),
            "margine_punti": round(margin(diffs), 2),
            "posizione_media": round(statistics.mean(positions), 2),
            "partite": len(results),
        }
        rows.append(row)
        print(f"\n=== Giro {round_number}: {hand.describe()}")
        print(f"  Ha vinto la sua partita con {row['punti_partita_vinta']} punti. Rigiocata "
              f"{len(results)} volte: vittorie {row['vittorie_pct']:.1f}% ± {row['margine_vittorie']:.1f} "
              f"(media {expected:.0f}%), {row['punti_sopra_media']:+.2f} ± {row['margine_punti']:.2f} "
              f"punti sopra la media del tavolo, posizione media {row['posizione_media']:.2f}")
        save(folder, rows, args)

    elapsed = time.perf_counter() - start
    ranked = sorted(rows, key=lambda r: -r["vittorie_pct"])
    print(f"\n{'=' * 70}\nCLASSIFICA DELLE MANI CAMPIONE ({elapsed / 60:.1f} minuti)")
    for r in ranked:
        print(f"  {r['vittorie_pct']:5.1f}% ± {r['margine_vittorie']:4.1f}  {r['punti_sopra_media']:+6.2f} pt  "
              f"giro {r['giro']:>2}: {r['corporazione']} | {r['preludi']}")
    mean_win = statistics.mean(r["vittorie_pct"] for r in rows)
    print(f"\nIn media una mano che ha vinto una partita, rigiocata, vince il {mean_win:.1f}% "
          f"(una mano qualsiasi il {expected:.0f}%): la differenza è quanto conta la mano, "
          f"il resto della vittoria era fortuna.")
    print(f"Salvati: {folder / 'mani.csv'}, {folder / 'mani.json'}")


def save(folder: Path, rows: list[dict], args) -> None:
    """Salva dopo ogni giro: se interrompi, i giri fatti restano."""
    with (folder / "mani.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (folder / "mani.json").write_text(json.dumps(
        {"impostazioni": {"giocatori": args.giocatori, "partite": args.partite,
                          "bonus_mano": args.bonus_mano, "draft": args.draft,
                          "correzioni": args.correzioni},
         "mani": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
