"""Anatomia dei punti: da dove vengono i punti di chi vince?

Gioca partite tra i bot (i più forti che hai) e per ogni giocatore registra:
- i punti per FONTE: TR (terraformazione), plancia (foreste, città), carte
  (punti fissi e punti variabili: animali, microbi, Giove...), traguardi e
  riconoscimenti;
- i TAG giocati (scienza, Giove, Terra, piante...), la corporazione, i preludi.

Poi risponde a tre domande:
1. Che "miscela" di punti hanno i vincitori, rispetto agli altri?
2. Chi punta tutto sulla terraformazione vince più o meno degli altri?
3. Che TIPI DI PARTITA esistono? Raggruppa i giocatori per tag giocati e fonti
   dei punti (k-means) e per ogni gruppo dice quanto vince: i "piani" (scienza,
   Giove, piante + animali...) li trova da solo dai dati.

Uso (dalla cartella del progetto):
    python tools/anatomia.py 2000 --giocatori 5 --processi 4
    python tools/anatomia.py 2000 --giocatori 4 --bot regole     # più veloce
    python tools/anatomia.py 2000 --gruppi 10                    # quanti tipi cercare

Salva in risultati/anatomia/<n>_giocatori/: giocatori.csv (una riga per giocatore)
e riassunto.json (i numeri del resoconto).
"""

from __future__ import annotations

import argparse
import csv
import os
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Su Windows scikit-learn prova a contare i core con "wmic" (non c'è più) e stampa un avviso.
# joblib salta il conteggio solo se il limite è MINORE dei core logici: metà basta per KMeans.
os.environ["LOKY_MAX_CPU_COUNT"] = str(max(1, (os.cpu_count() or 2) // 2))

from tm_sim.cards import CardType, Tag  # noqa: E402
from tm_sim.game import Game, Setup  # noqa: E402
from tm_sim.milestones import MILESTONE_POINTS  # noqa: E402
from tm_sim.milestones import AWARDS_BY_NAME, award_points  # noqa: E402
from tm_sim.parallel import choose_processes, run_in_parallel, split_seeds  # noqa: E402
from tm_sim.state import TileType  # noqa: E402

NAMES = ["Anna", "Bruno", "Carla", "Dario", "Elena"]
TAGS = [t for t in Tag if t is not Tag.WILD]
SOURCES = ["tr", "foreste", "città", "carte", "traguardi", "riconoscimenti"]
GROUPS = {"terraformazione": ["tr"], "plancia": ["foreste", "città"], "carte": ["carte"],
          "traguardi e riconoscimenti": ["traguardi", "riconoscimenti"]}
START_TR = 20
PLAN_STRENGTH = 0.5          # bot a piani: quanto pesa il piano (vedi tm_sim/plans.py)


def breakdown(game: Game, player) -> dict[str, int]:
    """I punti di un giocatore, divisi per fonte (la somma è il punteggio)."""
    state = game.state
    board = state.board
    milestones = sum(1 for owner in state.claimed_milestones.values() if owner == player.name)
    awards = sum(award_points(AWARDS_BY_NAME[name], state.players)[player.name]
                 for name in state.funded_awards)
    total_cities = board.count_tiles(TileType.CITY)
    fixed = sum(card.victory_points for card in player.played)
    variable = sum(card.variable_points(player, player.card_resources.get(card.name, 0), total_cities)
                   for card in player.played)
    parts = {"tr": player.terraform_rating, "foreste": player.greeneries,
             "città": board.city_points(player.name) + board.special_tile_points(player.name),
             "carte": fixed + variable, "traguardi": milestones * MILESTONE_POINTS,
             "riconoscimenti": awards}
    assert sum(parts.values()) == game.score(player), (parts, game.score(player))
    return parts


def make_bots(kind: str, n: int, seed: int) -> tuple[dict, str]:
    from tm_sim.bots import RuleBot
    from tm_sim.card_power import resolve_corrections
    try:
        corrections = str(resolve_corrections("ultime", n, True))
    except SystemExit:
        corrections = None
    if kind == "piani":
        from tm_sim.plans import PlanBot
        bots = {name: PlanBot(seed * 10 + i, card_power=corrections, random_corporation=False,
                              plan_strength=PLAN_STRENGTH)
                for i, name in enumerate(NAMES[:n])}
        return bots, f"bot a piani (forza {PLAN_STRENGTH})"
    if kind == "valore":
        from tm_sim.value import ValueBot, resolve_model
        try:
            model = str(resolve_model("ultimo", n, True))
            bots = {name: ValueBot(seed=seed * 10 + i, model=model, card_power=corrections)
                    for i, name in enumerate(NAMES[:n])}
            return bots, "bot valore campione"
        except SystemExit:
            pass
    bots = {name: RuleBot(seed * 10 + i, card_power=corrections) for i, name in enumerate(NAMES[:n])}
    return bots, "bot a regole" + (" con le correzioni" if corrections else "")


def play_chunk(job: tuple) -> list[dict]:
    seeds, n, kind = job
    rows = []
    bots, _ = make_bots(kind, n, seeds[0])
    for seed in seeds:
        for bot in bots.values():
            if hasattr(bot, "rng"):
                bot.rng.seed(seed * 31 + id(bot) % 7)
        game = Game(list(bots), seed=seed, setup=Setup.PRELUDE, draft=True)
        while not game.is_over():
            bot = bots[game.current_player.name]
            game.apply(bot.choose(game, game.legal_actions()), check=False)
        winners = game.winners()
        for seat, player in enumerate(game.state.players):
            parts = breakdown(game, player)
            row = {"seed": seed, "posto": seat + 1, "generazioni": game.state.generation,
                   "corporazione": player.corporation.name if player.corporation else "",
                   "preludi": "|".join(c.name for c in player.played if c.type is CardType.PRELUDE),
                   "punti": game.score(player),
                   "vince": (1.0 / len(winners)) if player.name in winners else 0.0,
                   "carte_giocate": sum(1 for c in player.played if c.type is not CardType.PRELUDE),
                   "eventi": sum(1 for c in player.played if c.type is CardType.EVENT),
                   "piano": (bots[player.name].describe_plan(game, player)
                             if hasattr(bots[player.name], "describe_plan") else "")}
            row.update(parts)
            for tag in TAGS:
                row[f"tag_{tag.name.lower()}"] = player.tag_count(tag, wild=False)
            rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Analisi
# ---------------------------------------------------------------------------

def shares(row: dict) -> dict[str, float]:
    total = max(1, row["punti"])
    return {group: sum(row[s] for s in parts) / total for group, parts in GROUPS.items()}


def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def analyse(rows: list[dict], n: int, n_groups: int) -> dict:
    report: dict = {"giocatori": n, "partite": len(rows) // n,
                    "generazioni_medie": mean(r["generazioni"] for r in rows[::n])}
    # Quante partite finiscono a ogni generazione.
    lengths = Counter(r["generazioni"] for r in rows[::n])
    report["generazioni"] = {g: lengths[g] for g in sorted(lengths)}
    winners = [r for r in rows if r["vince"] > 0]
    others = [r for r in rows if r["vince"] == 0]
    report["miscela"] = {
        "vincitori": {g: mean(shares(r)[g] for r in winners) for g in GROUPS},
        "altri": {g: mean(shares(r)[g] for r in others) for g in GROUPS},
        "punti_vincitori": {s: mean(r[s] for r in winners) for s in SOURCES},
        "punti_altri": {s: mean(r[s] for r in others) for s in SOURCES},
    }
    # Chi punta sulla terraformazione: vittorie per quota di punti da TR.
    bins = [(0, .45), (.45, .55), (.55, .65), (.65, .75), (.75, 2)]
    report["quota_tr"] = []
    for low, high in bins:
        chosen = [r for r in rows if low <= shares(r)["terraformazione"] < high]
        if chosen:
            report["quota_tr"].append({"da": low, "a": min(high, 1), "giocatori": len(chosen),
                                       "vittorie": mean(r["vince"] for r in chosen) * n,
                                       "punti": mean(r["punti"] for r in chosen)})
    # Bot a piani: quanto vince ogni piano (scelto dal bot in base alla mano).
    plans = defaultdict(list)
    for r in rows:
        if r.get("piano"):
            plans[r["piano"]].append(r)
    report["piani"] = sorted(({"piano": k, "giocatori": len(v), "vittorie": mean(r["vince"] for r in v) * n,
                               "punti": mean(r["punti"] for r in v),
                               "generazioni": mean(r["generazioni"] for r in v),
                               "miscela": {g: mean(shares(r)[g] for r in v) for g in GROUPS}}
                              for k, v in plans.items()), key=lambda x: -x["vittorie"])
    # I "tipi di partita": gruppi di giocatori con tag e fonti di punti simili.
    report["tipi"] = find_types(rows, n, n_groups)
    return report


def find_types(rows: list[dict], n: int, n_groups: int) -> list[dict]:
    try:
        import numpy as np
        from sklearn.cluster import KMeans
    except ImportError:                      # pragma: no cover
        return []
    tag_keys = [f"tag_{t.name.lower()}" for t in TAGS if t is not Tag.EVENT]
    X = []
    for r in rows:
        total = max(1, sum(r[k] for k in tag_keys))
        tags = [r[k] / total for k in tag_keys]
        s = shares(r)
        X.append(tags + [s[g] for g in GROUPS])
    X = np.array(X)
    scale = X.std(axis=0) + 1e-9
    Z = (X - X.mean(axis=0)) / scale
    labels = KMeans(n_clusters=n_groups, n_init=10, random_state=0).fit_predict(Z)
    average_tags = {k: mean(r[k] for r in rows) for k in tag_keys}
    types = []
    for g in range(n_groups):
        members = [r for r, label in zip(rows, labels) if label == g]
        if not members:
            continue
        tags = {k: mean(r[k] for r in members) for k in tag_keys}
        typical = sorted(tag_keys, key=lambda k: -(tags[k] - average_tags[k]) / (average_tags[k] + 0.5))[:3]
        corps = Counter(r["corporazione"] for r in members).most_common(3)
        types.append({
            "giocatori": len(members), "quota": len(members) / len(rows),
            "vittorie": mean(r["vince"] for r in members) * n,   # 1 = nella media
            "punti": mean(r["punti"] for r in members),
            "tag_tipici": [(k[4:], round(tags[k], 1), round(average_tags[k], 1)) for k in typical],
            "miscela": {gr: mean(shares(r)[gr] for r in members) for gr in GROUPS},
            "corporazioni": corps,
        })
    types.sort(key=lambda t: -t["vittorie"])
    return types


TAG_IT = {t.name.lower(): t.value for t in Tag}


def print_report(report: dict) -> None:
    n = report["giocatori"]
    print(f"\n=== ANATOMIA DEI PUNTI: {report['partite']} partite a {n} giocatori, "
          f"{report['generazioni_medie']:.1f} generazioni in media")
    lengths = report.get("generazioni", {})
    if lengths:
        games = sum(lengths.values())
        print("\nIn che generazione finiscono le partite:")
        for g, k in lengths.items():
            bar = "█" * round(40 * k / games)
            print(f"  {g:3d}ª {k:6d} partite {k / games:6.1%}  {bar}")
    m = report["miscela"]
    print("\nDa dove vengono i punti (quota del totale):")
    print(f"  {'':28s}{'vincitori':>10s}{'altri':>10s}")
    for g in GROUPS:
        print(f"  {g:28s}{m['vincitori'][g]:10.0%}{m['altri'][g]:10.0%}")
    print(f"\n  punti medi per fonte        {'vincitori':>10s}{'altri':>10s}")
    for s in SOURCES:
        print(f"  {s:28s}{m['punti_vincitori'][s]:10.1f}{m['punti_altri'][s]:10.1f}")
    print("\nChi punta sulla terraformazione (vittorie: 1,00 = nella media):")
    for b in report["quota_tr"]:
        print(f"  TR tra {b['da']:.0%} e {b['a']:.0%} dei punti: {b['giocatori']:6d} giocatori, "
              f"vittorie {b['vittorie']:.2f}, punti {b['punti']:.1f}")
    if report.get("piani"):
        print("\nPIANI scelti dai bot (vittorie: 1,00 = nella media):")
        for p in report["piani"]:
            mix = " / ".join(f"{g.split()[0]} {v:.0%}" for g, v in p["miscela"].items())
            print(f"  {p['piano']:28s} {p['giocatori']:5d} giocatori · vittorie {p['vittorie']:.2f} · "
                  f"{p['punti']:.1f} punti · {p['generazioni']:.1f} gen. · {mix}")
    print("\nTIPI DI PARTITA trovati nei dati (gruppi di giocatori simili):")
    for i, t in enumerate(report["tipi"], 1):
        tags = ", ".join(f"{TAG_IT.get(k, k)} {v} (media {a})" for k, v, a in t["tag_tipici"])
        mix = " / ".join(f"{g.split()[0]} {v:.0%}" for g, v in t["miscela"].items())
        corps = ", ".join(f"{c} ({k})" for c, k in t["corporazioni"])
        print(f"  {i}. {t['quota']:5.1%} dei giocatori · vittorie {t['vittorie']:.2f} · "
              f"{t['punti']:.1f} punti\n     tag tipici: {tags}\n     punti: {mix}\n     corporazioni: {corps}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Anatomia dei punti: da dove vengono i punti di chi vince.")
    parser.add_argument("partite", nargs="?", type=int, default=2000)
    parser.add_argument("--giocatori", type=int, default=5, choices=range(2, 6))
    parser.add_argument("--bot", choices=["valore", "regole", "piani"], default="valore",
                        help="valore = il campione di valore.py (predefinito), regole = più veloce, "
                             "piani = il bot a piani (tm_sim/plans.py)")
    parser.add_argument("--processi", type=int, default=None)
    parser.add_argument("--gruppi", type=int, default=8, help="quanti tipi di partita cercare")
    parser.add_argument("--primo-seed", type=int, default=700000)
    args = parser.parse_args()

    n = args.giocatori
    _, description = make_bots(args.bot, n, 0)
    processes = choose_processes(args.processi)
    print(f"{args.partite} partite a {n} giocatori, {description}, {processes} processi.")
    seeds = list(range(args.primo_seed, args.primo_seed + args.partite))
    jobs = [(chunk, n, args.bot) for chunk in split_seeds(seeds, processes * 8)]
    rows: list[dict] = []
    start = time.time()
    for done, part in enumerate(run_in_parallel(play_chunk, jobs, processes), 1):
        rows += part
        print(f"\r  {len(rows) // n}/{args.partite} partite", end="", flush=True)
    print(f" in {time.time() - start:.0f} s")
    rows.sort(key=lambda r: (r["seed"], r["posto"]))

    report = analyse(rows, n, args.gruppi)
    report["bot"] = description
    print_report(report)
    folder = Path("risultati") / "anatomia" / f"{n}_giocatori"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "giocatori.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (folder / "riassunto.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    print(f"\nSalvati: {folder / 'giocatori.csv'}, {folder / 'riassunto.json'}")


if __name__ == "__main__":
    main()
