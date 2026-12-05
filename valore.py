"""Il bot che impara il valore delle SITUAZIONI (funzione di valore, gradient boosting).

Uso (dalla cartella del progetto):
    python valore.py --giocatori 5 --cicli 5 --partite 10000 --processi 3
    python valore.py --giocatori 5 --cicli 2 --partite 2000      # prova veloce
    python valore.py --giocatori 5 --cicli 3                     # continua da dov'era arrivato
    python valore.py --giocatori 5 --da-zero                     # ricomincia (i cicli vecchi restano su disco)
    python valore.py --giocatori 5 --campione risultati/valore/draft/5_giocatori/ciclo_3/modello.pkl
                                                                 # sceglie tu il campione da cui ripartire
    python valore.py --help

UN CICLO
1. Partite di raccolta (normali, senza mani forzate). Al primo ciclo giocano i
   bot a regole con le correzioni imparate ("ultime"); dai cicli dopo, in una quota
   dei posti (--quota-valore) gioca il bot "valore" del ciclo precedente.
   Durante le partite si fotografa la situazione in momenti a caso, dal punto di
   vista di ogni giocatore, e alla fine si registra il risultato.
2. Addestramento del modello sulle fotografie degli ultimi --finestra cicli
   (predefinito 2): i dati più vecchi si buttano, così il modello segue il bot che
   migliora invece di restare legato al passato.
3. Verifica (test A/B a specchio): bot "valore" con il nuovo modello contro il bot a
   regole con le stesse correzioni. Una mano media vince il 100/giocatori %.
4. Campione contro sfidante (come AlphaZero): il nuovo modello gioca contro il
   CAMPIONE, il migliore finora, e prende il suo posto solo se lo batte (--sfida
   distribuzioni a specchio). Il campione gioca la raccolta del ciclo dopo ed è il
   modello "ultimo" usato dagli altri programmi: un ciclo andato male non rovina niente.

Il bot "valore" prova le mosse migliori secondo le regole su una copia della
partita e sceglie quella che porta alla situazione con la previsione migliore
(più --peso-regole volte il giudizio delle regole, che fa da paracadute).

I risultati si salvano in risultati/valore/draft/<G>_giocatori/ciclo_<N>/:
  dati.npz        le fotografie della raccolta
  modello.pkl     il modello addestrato
  resoconto.json  quanto prevede bene, cosa guarda, esito della verifica
e il più recente anche in risultati/valore/draft/ultimo_modello_<G>_giocatori.pkl,
che usano gli altri programmi:
    python play.py 5 prelude valore
    python tools/ab_test.py 200 --giocatori 5 --a-bot valore --a model=ultimo card_power=ultime --b card_power=ultime
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import time
from pathlib import Path

import numpy as np

from tm_sim.card_power import resolve_corrections
from tm_sim.parallel import choose_processes, run_in_parallel, split_seeds
from tm_sim.features import N_FEATURES
from tm_sim.value import (
    VALUE_FOLDER,
    collect_chunk,
    latest_model,
    save_model,
    td_targets,
    top_features,
    train,
)
from tools.ab_test import play_mirrored

SEEDS_PER_CYCLE = 1_000_000
FIRST_SEED = 50_000_000          # le partite di valore.py non si sovrappongono a quelle di learn.py


def cycle_folder(base: Path, cycle: int) -> Path:
    return base / f"ciclo_{cycle}"


def load_state(base: Path) -> dict:
    path = base / "stato.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def verify(model_path: Path, corrections: str | None, n_seeds: int, n_players: int,
           processes: int, first_seed: int, draft: bool, rule_weight: float) -> dict:
    """Test A/B a specchio: bot valore (A) contro bot a regole (B), stesse correzioni."""
    a = {"model": str(model_path), "rule_weight": rule_weight}
    b = {}
    if corrections:
        a["card_power"] = b["card_power"] = corrections
    return _mirrored(a, b, ("valore", "regole"), n_seeds, n_players, processes, first_seed, draft)


def duel_models(challenger: Path, champion: Path, corrections: str | None, n_seeds: int,
                n_players: int, processes: int, first_seed: int, draft: bool,
                rule_weight: float) -> dict:
    """Sfida a specchio: bot valore con il modello nuovo (A) contro bot valore con il
    campione (B). Con N giocatori, A siede a turno in ogni posto contro N-1 campioni."""
    a = {"model": str(challenger), "rule_weight": rule_weight}
    b = {"model": str(champion), "rule_weight": rule_weight}
    if corrections:
        a["card_power"] = b["card_power"] = corrections
    return _mirrored(a, b, ("valore", "valore"), n_seeds, n_players, processes, first_seed, draft)


def _mirrored(a: dict, b: dict, kinds: tuple, n_seeds: int, n_players: int, processes: int,
              first_seed: int, draft: bool) -> dict:
    seeds = list(range(first_seed, first_seed + n_seeds))
    jobs = [(chunk, n_players, a, b, draft, kinds)
            for chunk in split_seeds(seeds, max(processes * 4, 1))]
    results = [r for chunk in run_in_parallel(play_mirrored, jobs, processes) for r in chunk]
    wins = [w for w, _ in results]
    diffs = [d for _, d in results]

    def margin(values):
        return 1.96 * statistics.stdev(values) / math.sqrt(len(values)) if len(values) > 1 else 0.0

    return {"vittorie_pct": round(100 * statistics.mean(wins), 1), "margine_vittorie": round(100 * margin(wins), 1),
            "scarto_punti": round(statistics.mean(diffs), 2), "margine_punti": round(margin(diffs), 2),
            "distribuzioni": n_seeds}


def main() -> None:
    parser = argparse.ArgumentParser(description="Il bot che impara il valore delle situazioni.")
    parser.add_argument("--giocatori", type=int, default=5, choices=range(2, 6))
    parser.add_argument("--cicli", type=int, default=3, help="quanti cicli (predefinito: 3)")
    parser.add_argument("--partite", type=int, default=5000, help="partite di raccolta per ciclo (predefinito: 5000)")
    parser.add_argument("--finestra", type=int, default=2,
                        help="su quanti cicli recenti si addestra il modello (predefinito: 2)")
    parser.add_argument("--quota-valore", type=float, default=0.6,
                        help="dal secondo ciclo, quota dei posti in cui gioca il bot valore (predefinito: 0,6)")
    parser.add_argument("--peso-regole", type=float, default=0.5,
                        help="quanto conta anche il giudizio delle regole nelle scelte (predefinito: 0,5)")
    parser.add_argument("--verifica", type=int, default=150,
                        help="distribuzioni a specchio per la verifica di ogni ciclo (0 = niente)")
    parser.add_argument("--sfida", type=int, default=100,
                        help="distribuzioni a specchio per la sfida nuovo modello contro campione "
                             "(predefinito: 100; 0 = il nuovo modello diventa sempre campione)")
    parser.add_argument("--campione", default=None,
                        help="il modello da cui ripartire come campione (predefinito: quello salvato)")
    parser.add_argument("--correzioni", default="ultime",
                        help="correzioni del bot a regole ('ultime', un file, o 'nessuna')")
    parser.add_argument("--processi", type=int, default=None)
    parser.add_argument("--senza-draft", dest="draft", action="store_false")
    parser.add_argument("--da-zero", action="store_true", help="non usare modelli e dati dei cicli precedenti")
    parser.add_argument("--td", type=float, default=None, metavar="LAMBDA",
                        help="obiettivo alla MuZero: ogni fotografia impara un misto tra la "
                             "previsione del campione alla fotografia successiva e il risultato "
                             "finale (λ tra 0 e 1; 1 = solo il risultato finale, come prima)")
    parser.add_argument("--minimo-carte", type=int, default=0,
                        help="nelle partite di raccolta all'inizio si devono comprare ALMENO tante "
                             "carte delle 10 (predefinito 0 = regola normale)")
    parser.add_argument("--cartella", default=str(VALUE_FOLDER))
    args = parser.parse_args()

    processes = choose_processes(args.processi)
    n = args.giocatori
    root = Path(args.cartella)
    base = root / ("draft" if args.draft else "senza_draft") / f"{n}_giocatori"
    base.mkdir(parents=True, exist_ok=True)
    corrections = None
    if args.correzioni != "nessuna":
        corrections = str(resolve_corrections(args.correzioni, n, args.draft))
    state = load_state(base)
    done = state.get("ultimo_ciclo", 0)
    first = done + 1 if args.da_zero or not state else state.get("primo_ciclo", 1)
    # Il campione: il modello migliore finora. Gioca la raccolta e viene sfidato.
    model_path = None if args.da_zero or not state else Path(state.get("campione", state["modello"]))
    if args.campione:
        model_path = Path(args.campione)
        if not model_path.exists():
            raise SystemExit(f"Modello non trovato: {args.campione}")
    if model_path is not None and not model_path.exists():
        model_path = None
    if model_path is not None:
        # Il campione è sempre anche il modello "ultimo" usato da play.py e ab_test.py
        # (anche quando lo scegli tu con --campione e nessun ciclo nuovo lo batte).
        latest = latest_model(n, args.draft, root)
        latest.parent.mkdir(parents=True, exist_ok=True)
        if model_path.resolve() != latest.resolve():
            shutil.copyfile(model_path, latest)
    print(f"Bot a regole con le correzioni: {corrections or 'nessuna'}")
    if model_path:
        print(f"Riparto dal ciclo {done}, campione: {model_path}")
    else:
        print("Parto da zero: il primo ciclo lo giocano i bot a regole.")
    print(f"{args.cicli} cicli da {args.partite} partite a {n} giocatori, addestramento sugli ultimi "
          f"{args.finestra} cicli, {processes} {'processo' if processes == 1 else 'processi'}.")
    if args.minimo_carte:
        print(f"All'inizio ognuno compra almeno {args.minimo_carte} carte delle 10.")

    for cycle in range(done + 1, done + args.cicli + 1):
        start = time.perf_counter()
        folder = cycle_folder(base, cycle)
        folder.mkdir(parents=True, exist_ok=True)
        # 1. Raccolta
        kind = "valore" if model_path else "regole"
        seeds = list(range(FIRST_SEED + cycle * SEEDS_PER_CYCLE,
                           FIRST_SEED + cycle * SEEDS_PER_CYCLE + args.partite))
        jobs = [(chunk, n, args.draft, kind, str(model_path) if model_path else None, corrections,
                 args.quota_valore, args.minimo_carte)
                for chunk in split_seeds(seeds, max(processes * 4, 1))]
        parts = list(run_in_parallel(collect_chunk, jobs, processes))
        x = np.concatenate([p[0] for p in parts])
        y = np.concatenate([p[1] for p in parts])
        g = np.concatenate([p[2] for p in parts])
        m = np.concatenate([p[3] for p in parts])
        s = np.concatenate([p[4] for p in parts])
        np.savez_compressed(folder / "dati.npz", x=x, y=y, g=g, m=m, s=s)
        collected = time.perf_counter() - start
        who = (f"bot valore nel {100 * args.quota_valore:.0f}% dei posti" if model_path else "bot a regole")
        print(f"\n=== Ciclo {cycle}: {args.partite} partite ({who}) in {collected:.0f} s, "
              f"{len(y)} fotografie")

        # 2. Addestramento sugli ultimi cicli
        window = [c for c in range(max(first, cycle - args.finestra + 1), cycle + 1)
                  if (cycle_folder(base, c) / "dati.npz").exists()]
        xs, ys, gs, ts = [], [], [], []
        td_cycles = []
        for c in list(window):
            data = np.load(cycle_folder(base, c) / "dati.npz")
            if data["x"].shape[1] != N_FEATURES:
                # Fotografia di una versione vecchia (meno numeri): non si mescola.
                print(f"  (ciclo {c}: fotografie della versione precedente, non usate)")
                window.remove(c)
                continue
            xs.append(data["x"])
            ys.append(data["y"])
            gs.append(data["g"])
            # Obiettivo alla MuZero: le previsioni del campione ATTUALE qualche mossa
            # dopo, mescolate col risultato vero (anche sui dati dei cicli prima:
            # "reanalyse"). Serve sapere momento e posto di ogni fotografia.
            if args.td is not None and model_path is not None and "m" in data.files:
                ts.append(td_targets(data["x"], data["y"], data["g"], data["m"], data["s"],
                                     model_path, args.td))
                td_cycles.append(c)
            else:
                ts.append(data["y"])
        xw, yw, gw = np.concatenate(xs), np.concatenate(ys), np.concatenate(gs)
        target = np.concatenate(ts)
        t = time.perf_counter()
        model, report = train(xw, yw, gw, threads=processes, target=target)
        report["cicli_usati"] = window
        report["obiettivo"] = (f"TD λ={args.td} con il campione (cicli {td_cycles})" if td_cycles
                               else "risultato finale")
        new_path = folder / "modello.pkl"
        print(f"  Modello addestrato su {report['fotografie']} fotografie dei cicli {window} "
              f"in {time.perf_counter() - t:.0f} s ({report['alberi']} alberi), obiettivo: "
              f"{report['obiettivo']}")
        if "r2" in report:
            print(f"  Quanto prevede (R² su partite mai viste): {report['r2']:.2f} in generale, "
                  f"{report.get('r2_inizio', float('nan')):.2f} a inizio partita, "
                  f"{report.get('r2_fine', float('nan')):.2f} verso la fine")
        important = top_features(model, xw, yw, n=8)
        report["guarda_di_più"] = [[name, round(v, 3)] for name, v in important]
        print("  Cosa guarda di più: " + ", ".join(name for name, _ in important))
        save_model(model, new_path, {"report": report, "ciclo": cycle, "giocatori": n})

        # 3. Verifica
        if args.verifica:
            check = verify(new_path, corrections, args.verifica, n, processes,
                           FIRST_SEED + cycle * SEEDS_PER_CYCLE + SEEDS_PER_CYCLE // 2,
                           args.draft, args.peso_regole)
            report["verifica"] = check
            expected = 100 / n
            verdict = ("meglio" if check["scarto_punti"] > check["margine_punti"] else
                       "peggio" if check["scarto_punti"] < -check["margine_punti"] else
                       "differenza non dimostrata")
            print(f"  Verifica, bot valore contro bot a regole: vittorie {check['vittorie_pct']:.1f}% "
                  f"± {check['margine_vittorie']:.1f} (atteso {expected:.0f}%), scarto "
                  f"{check['scarto_punti']:+.2f} ± {check['margine_punti']:.2f} punti ({verdict})")
        # 4. Campione contro sfidante
        promoted = True
        if model_path is not None and args.sfida:
            duel = duel_models(new_path, model_path, corrections, args.sfida, n, processes,
                               FIRST_SEED + cycle * SEEDS_PER_CYCLE + 3 * SEEDS_PER_CYCLE // 4,
                               args.draft, args.peso_regole)
            report["sfida"] = duel
            promoted = duel["scarto_punti"] > 0
            print(f"  Sfida, nuovo modello contro il campione ({model_path.parent.name}): "
                  f"vittorie {duel['vittorie_pct']:.1f}% ± {duel['margine_vittorie']:.1f}, scarto "
                  f"{duel['scarto_punti']:+.2f} ± {duel['margine_punti']:.2f} punti -> "
                  + ("NUOVO CAMPIONE" if promoted else "il campione resta"))
        report["campione"] = promoted
        (folder / "resoconto.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
        if promoted:        # il campione gioca la raccolta del ciclo dopo ed è il modello "ultimo"
            model_path = new_path
            shutil.copyfile(new_path, latest_model(n, args.draft, root))
        state = {"ultimo_ciclo": cycle, "primo_ciclo": first, "modello": str(new_path),
                 "campione": str(model_path), "giocatori": n, "draft": args.draft}
        (base / "stato.json").write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  Tempo del ciclo: {(time.perf_counter() - start) / 60:.1f} minuti. Salvati in {folder}")

    print(f"\nCampione: {model_path} (copiato in {latest_model(n, args.draft, root)})")
    print(f"Per giocarci contro: python play.py {n} prelude valore")


if __name__ == "__main__":
    main()
