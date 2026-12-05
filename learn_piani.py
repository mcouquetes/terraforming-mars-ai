"""Impara quanto valgono le carte DENTRO i piani (bot a piani, tm_sim/plans.py).

Il bot a piani dà un valore in più alle carte dei suoi due temi. All'inizio quel
valore viene dalle tue ★ e ✓ (tm_sim/temi.json); qui lo impariamo dalle partite:
quanto rende davvero Mars University giocata in un piano scienza, Io Mining
Industries in un piano Giove, e così via. Si impara anche quanto vale ogni TEMA
come piano, a parità di carte.

Come learn.py, a round: ogni round gioca partite tra bot a piani, aggiunge i dati e
rifà la regressione (le carte, preludi e corporazioni restano vicini alle
correzioni già imparate da learn.py; le colonne nuove sono "carta|tema" e "tema").
Le tue ★ e ✓ sono il punto di partenza: contano finché i dati non dicono altro.

Uso (dalla cartella del progetto):
    python learn_piani.py --giocatori 5 --round 3 --partite 20000 --processi 4

Salva in risultati/apprendimento/piani/: per ogni round correzioni.json e
potenza_carte.csv (con le righe "tema" e "piano"), e il segnalibro
ultime_correzioni_piani_<n>_giocatori.json, che il bot a piani usa con
plan_power=ultime. Le correzioni normali di learn.py non vengono toccate.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from tm_sim.actions import ActionType
from tm_sim.bots import RuleBot, load_corrections, load_pairs, load_phase_corrections
from tm_sim.card_power import (
    PLAN_KIND,
    THEME_KIND,
    PlayerRecord,
    fit,
    phase_of,
    resolve_corrections,
)
from tm_sim.cards import CardType
from tm_sim.corporations import CORPORATIONS_BY_NAME
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.game import Game, Setup
from tm_sim.parallel import choose_processes, run_in_parallel, split_seeds
from tm_sim.plans import PLAN_LEARN_FOLDER, PlanBot, load_plan_power, plan_cards, plan_prior

PRELUDES_BY_NAME = {p.name: p for p in PRELUDE_CARDS}
SEATS = ["Posto 1", "Posto 2", "Posto 3", "Posto 4", "Posto 5"]
DECAY = 0.7
MAX_PLAN = 6.0              # valore massimo (PV) di una carta dentro il piano
SEEDS_PER_ROUND = 1_000_000
FIRST_SEED = 40_000_000     # seed diversi da quelli di learn.py


def play_plan_game(seed: int, n: int, general: tuple, plan_power: dict, min_start: int,
                   tempo: float) -> list[PlayerRecord]:
    corrections, pairs, phases = general
    seats = SEATS[:n]
    bots = {seat: PlanBot(seed * 10 + i, card_power=corrections, pair_power=pairs,
                          phase_power=phases, plan_power=plan_power, plan_strength=1.0,
                          random_corporation=False, tempo=tempo)
            for i, seat in enumerate(seats)}
    game = Game(seats, seed=seed, setup=Setup.PRELUDE, draft=True, min_start_cards=min_start)
    expected = dict.fromkeys(seats, 0.0)
    when: dict[str, dict[str, tuple]] = {s: {} for s in seats}     # carta -> (fase, piano)
    while not game.is_over():
        player = game.current_player
        bot = bots[player.name]
        action = bot.choose(game, game.legal_actions())
        if action.type is ActionType.PLAY_CARD:
            card = next(c for c in player.hand if c.name == action.card)
            expected[player.name] += RuleBot.base_estimate(game, player, card)
            when[player.name][card.name] = (phase_of(game.state.generation), bot.plan_of(game, player))
        elif action.type is ActionType.PLAY_PRELUDE:
            card = PRELUDES_BY_NAME[action.card]
            expected[player.name] += RuleBot.base_estimate(game, player, card)
            when[player.name][card.name] = (0, bot.plan_of(game, player))
        elif action.type is ActionType.CHOOSE_CORPORATION:
            expected[player.name] += RuleBot.base_estimate(
                game, player, corporation=CORPORATIONS_BY_NAME[action.card])
        game.apply(action, check=False)
    records = []
    for i, player in enumerate(game.state.players):
        final = bots[player.name].plan_of(game, player)
        cards = [c.name for c in player.played if c.type is not CardType.PRELUDE]
        preludes = [c.name for c in player.played if c.type is CardType.PRELUDE]
        seen = when[player.name]
        last = phase_of(game.state.generation)
        records.append(PlayerRecord(
            game=f"p{seed}", seat=i + 1,
            corporation=player.corporation.name if player.corporation else "",
            preludes=preludes, cards=cards, score=game.score(player), expected=expected[player.name],
            phases=[seen.get(c, (last, final))[0] for c in cards],
            card_plans=[seen.get(c, (last, final))[1] for c in cards],
            prelude_plans=[seen.get(p, (0, final))[1] for p in preludes],
            plan=tuple(final)))
    return records


def play_chunk(job: tuple) -> list[PlayerRecord]:
    seeds, n, general_file, plan_power, min_start, tempo = job
    general = (load_corrections(general_file), load_pairs(general_file),
               load_phase_corrections(general_file))
    records = []
    for seed in seeds:
        records += play_plan_game(seed, n, general, plan_power, min_start, tempo)
    return records


def verify(n_seeds: int, n: int, general_file: str, plan_power: dict, processes: int,
           first_seed: int, tempo: float) -> tuple[float, float, float, float]:
    """A/B a specchio: bot a piani (con quanto imparato) contro bot a regole, stesse correzioni."""
    import statistics
    import math
    from tools.ab_test import play_mirrored
    a = {"card_power": general_file, "plan_power": plan_power, "plan_strength": 1.0,
         "random_corporation": False, "tempo": tempo}
    b = {"card_power": general_file, "random_corporation": False}
    seeds = list(range(first_seed, first_seed + n_seeds))
    jobs = [(chunk, n, a, b, True, ("piani", "regole"))
            for chunk in split_seeds(seeds, max(processes * 8, 1))]
    results = [r for chunk in run_in_parallel(play_mirrored, jobs, processes) for r in chunk]
    wins, diffs = [w for w, _ in results], [d for _, d in results]

    def margin(values):
        return 1.96 * statistics.stdev(values) / math.sqrt(len(values)) if len(values) > 1 else 0.0

    return 100 * statistics.mean(wins), 100 * margin(wins), statistics.mean(diffs), margin(diffs)


def main() -> None:
    parser = argparse.ArgumentParser(description="Impara quanto valgono le carte dentro i piani.")
    parser.add_argument("--giocatori", type=int, default=5, choices=range(2, 6))
    parser.add_argument("--round", type=int, default=3)
    parser.add_argument("--partite", type=int, default=20000)
    parser.add_argument("--processi", type=int, default=None)
    parser.add_argument("--minimo-carte", type=int, default=3)
    parser.add_argument("--verifica", type=int, default=600,
                        help="distribuzioni a specchio per la verifica di ogni round (0 = niente)")
    parser.add_argument("--ritmo", type=float, default=0.0,
                        help="PV in meno ai progetti standard che terraformano per i piani motore")
    parser.add_argument("--mostra", type=int, default=12)
    args = parser.parse_args()

    n = args.giocatori
    processes = choose_processes(args.processi)
    general_file = str(resolve_corrections("ultime", n, True))
    general = load_corrections(general_file)
    pairs = load_pairs(general_file)
    phases = load_phase_corrections(general_file)
    cards_by_theme = plan_cards()
    folder = PLAN_LEARN_FOLDER / f"{n}_giocatori"
    latest = PLAN_LEARN_FOLDER / f"ultime_correzioni_piani_{n}_giocatori.json"
    prior = plan_prior()
    plan_power: dict[str, float] = {}
    rounds_done, games_done = 0, 0
    if latest.exists():
        info = json.loads(latest.read_text(encoding="utf-8"))
        plan_power = info.get("correzioni_piano", {})
        prior.update(plan_power)
        rounds_done, games_done = info.get("round_totali", 0), info.get("partite_totali", 0)
        print(f"Riparto da {latest} ({rounds_done} round, {games_done} partite).")
    else:
        print("Prima volta: si parte dalle tue ★ e ✓ (tm_sim/temi.json).")
    print(f"Correzioni generali (fisse): {general_file}")
    print(f"{args.round} round da {args.partite} partite a {n} giocatori tra bot a piani, "
          f"{processes} processi" + (f", ritmo {args.ritmo:g}" if args.ritmo else "") + ".")

    records: list[PlayerRecord] = []
    for round_number in range(rounds_done + 1, rounds_done + args.round + 1):
        start = time.perf_counter()
        first = FIRST_SEED + round_number * SEEDS_PER_ROUND
        seeds = list(range(first, first + args.partite))
        jobs = [(chunk, n, general_file, plan_power or prior, args.minimo_carte, args.ritmo)
                for chunk in split_seeds(seeds, max(processes * 8, 1))]
        new = [r for chunk in run_in_parallel(play_chunk, jobs, processes) for r in chunk]
        for r in records:
            r.weight *= DECAY
        records += new
        table = fit(records, prior=general, pairs=pairs, phase_prior=phases,
                    plan_cards=cards_by_theme, plan_prior=prior)
        plan_power = {k: max(-MAX_PLAN, min(MAX_PLAN, v)) for k, v in table.plan_corrections().items()}
        # Le carte dei temi mai giocate dentro un piano tengono il valore di partenza.
        for key, value in prior.items():
            plan_power.setdefault(key, value)
        games_done += len(new) // n
        progress = {"round_totali": round_number, "partite_totali": games_done, "giocatori": n}
        round_folder = folder / f"round_{round_number}"
        saved = table.save(round_folder, progress)
        themes = sorted((e for e in table.entries if e.kind == THEME_KIND), key=lambda e: -e.power)
        latest.parent.mkdir(parents=True, exist_ok=True)
        latest.write_text(json.dumps(
            {"correzioni_piano": plan_power,
             "temi": {e.name: round(e.power, 3) for e in themes}, **progress},
            ensure_ascii=False, indent=1), encoding="utf-8")
        saved.append(latest)

        print(f"\n=== Round {round_number}: {len(new) // n} partite in {time.perf_counter() - start:.0f} s")
        print("  Quanto vale seguire ogni tema (PV rispetto al tema medio, a parità di carte):")
        for e in themes:
            print(f"    {e.name:16s} {e.power:+.2f} ± {e.margin:.2f}   ({e.plays:.0f} giocatori)")
        entries = [e for e in table.entries if e.kind == PLAN_KIND and e.plays >= 200]
        entries.sort(key=lambda e: -e.correction)
        print(f"  Carte che rendono di più DENTRO il piano (valore imparato, PV; partenza: ★ "
              f"{1.5:g}, ✓ {0.5:g}):")
        for e in entries[:args.mostra]:
            print(f"    {e.name:44s} {e.correction:+.2f}   ({e.plays:.0f} volte)")
        tail = entries[max(args.mostra, len(entries) - args.mostra // 2):]
        if tail:
            print("  ...e di meno:")
        for e in tail:
            print(f"    {e.name:44s} {e.correction:+.2f}   ({e.plays:.0f} volte)")
        if args.verifica:
            win, win_m, diff, diff_m = verify(args.verifica, n, general_file, plan_power, processes,
                                              first + SEEDS_PER_ROUND // 2, args.ritmo)
            verdict = ("meglio" if diff > diff_m else "peggio" if diff < -diff_m
                       else "differenza non dimostrata")
            print(f"  Verifica, bot a piani contro bot a regole: vittorie {win:.1f}% ± {win_m:.1f}, "
                  f"scarto {diff:+.2f} ± {diff_m:.2f} punti ({verdict})")
        print(f"  Salvati: {', '.join(str(p) for p in saved)}")


if __name__ == "__main__":
    main()
