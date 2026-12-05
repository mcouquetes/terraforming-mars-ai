"""La "potenza" delle carte, al netto del contesto, e le correzioni per il bot.

IL PROBLEMA DELLE STATISTICHE SEMPLICI
"Chi gioca Birds vince il 60%" non vuol dire che Birds sia forte: Birds si
gioca tardi, spesso da chi è già in vantaggio. E chi gioca Birds ha giocato
anche altre 20 carte, ha una corporazione, siede in un certo posto...

COME LO RISOLVIAMO: UNA REGRESSIONE
Per ogni giocatore di ogni partita guardiamo:
    punti relativi = i suoi punti meno la media del tavolo
e cerchiamo i numeri (uno per carta, preludio, corporazione e posto) che
spiegano meglio i punti relativi di tutti i giocatori di tutte le partite.
Anche le carte si confrontano con il tavolo: i punti relativi di un
giocatore dipendono dalle SUE carte meno la media delle carte del tavolo
(a 2 giocatori, una carta da +6 punti alza lo scarto di 6 rispetto
all'avversario, ma solo di 3 rispetto alla media, che include te). Il numero di una carta è il suo contributo medio in punti, a parità
di tutto il resto: è la sua POTENZA. La presentiamo rispetto a una carta
media: +3 = "giocarla vale 3 punti più di una carta qualsiasi".

È una "regressione ridge": la versione prudente della regressione lineare,
che avvicina a zero le stime delle carte giocate poche volte (con pochi
dati, meglio dire "nella media" che inventare un numero estremo).

LE CORREZIONI PER IL BOT
Con la stessa regressione, ma al posto dei punti relativi usiamo "punti
relativi meno quelli che le regole del bot si aspettavano", otteniamo per
ogni carta quanto il bot la SOTTOVALUTA (+) o SOPRAVVALUTA (-). learn.py
passa queste correzioni ai bot del round successivo.

LE ACCOPPIATE (le tue lezioni, vedi tm_sim/teaching.py)
Per ogni accoppiata da verificare c'è una colonna in più, che vale 1 quando il
giocatore ha giocato ENTRAMBE le metà (carta, preludio o corporazione). Il suo
numero è la SINERGIA: quanti punti in più fanno insieme, oltre a ciò che vale
ciascuna da sola. Anche qui una correzione: quanto il bot la sottovaluta.

ATTENZIONE: anche questa resta una stima su partite tra bot. Toglie molti
effetti del contesto (le altre carte, la corporazione, il posto), non tutti:
per esempio non sa se una carta viene giocata solo quando si è già in testa.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

KINDS = ("carta", "preludio", "corporazione")
PAIR_KIND = "coppia"
PAIR_SEPARATOR = " + "     # come in tm_sim/teaching.py: "Fish + Large Convoy"
RIDGE = 20.0          # prudenza: una carta vista ~20 volte viene "dimezzata" verso la media

# FASI DELLA PARTITA: una carta può valere molto giocata presto e poco alla fine (o il
# contrario). Ogni carta ha il suo valore generale più uno SCOSTAMENTO per ogni fase,
# a seconda della generazione in cui viene giocata. Le fasi hanno più o meno lo stesso
# numero di carte giocate (partite a 5 da circa 7 generazioni). Gli scostamenti sono più
# prudenti del valore generale (PHASE_RIDGE): con pochi dati restano vicini a zero.
PHASE_KIND = "fase"
PHASE_NAMES = ("inizio", "presto", "metà", "fine")
PHASE_LABELS = ("generazione 1", "generazioni 2-3", "generazioni 4-5", "generazione 6 e oltre")
PHASE_LAST_GENERATION = (1, 3, 5)     # ultima generazione delle prime tre fasi
PHASE_RIDGE = 4 * RIDGE
# Bot a piani (tm_sim/plans.py): quanto vale una carta in più se la giochi DENTRO il
# tuo piano ("Mars University|scienza") e quanto vale un tema come piano ("tema").
PLAN_KIND = "piano"
THEME_KIND = "tema"
PLAN_RIDGE = 4 * RIDGE
# Una lezione su una carta che quasi non si gioca (il bot la snobba) peserebbe quasi
# niente, perché pesa quanto i dati: almeno questo, cioè il doppio di ciò che sapevamo.
LESSON_MIN_WEIGHT = 2 * RIDGE


def phase_of(generation: int) -> int:
    """La fase (0-3) in cui cade una generazione."""
    for k, last in enumerate(PHASE_LAST_GENERATION):
        if generation <= last:
            return k
    return len(PHASE_LAST_GENERATION)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LEARN_FOLDER = PROJECT_ROOT / "risultati" / "apprendimento"   # dove learn.py salva i progressi
SHIPPED_FOLDER = PROJECT_ROOT / "dati"                         # correzioni incluse nel progetto
FORCED_FOLDER = "mani_forzate"      # learn.py --mani-forzate salva qui (dentro LEARN_FOLDER)


def latest_file(n_players: int, folder: Path = LEARN_FOLDER) -> Path:
    """Il file con le ultime correzioni imparate da learn.py per quel numero di giocatori."""
    return Path(folder) / f"ultime_correzioni_{n_players}_giocatori.json"


def shipped_folder_for(folder: Path) -> Path:
    """La cartella di dati/ che corrisponde a una cartella di apprendimento
    (risultati/apprendimento/draft -> dati/draft)."""
    try:
        return SHIPPED_FOLDER / Path(folder).resolve().relative_to(LEARN_FOLDER.resolve())
    except ValueError:
        return SHIPPED_FOLDER


def find_corrections(n_players: int, folder: Path = LEARN_FOLDER) -> Path | None:
    """Dove trovare il bot "più istruito" per quel numero di giocatori:
    prima i progressi di learn.py, poi le correzioni incluse nel progetto (dati/)."""
    for path in (latest_file(n_players, folder),
                 shipped_folder_for(folder) / f"correzioni_{n_players}_giocatori.json"):
        if path.exists():
            return path
    return None


def newest_learned(n_players: int, draft: bool, base: Path = LEARN_FOLDER) -> Path | None:
    """Le correzioni salvate PER ULTIME da learn.py per quel numero di giocatori, tra
    l'apprendimento a mani forzate e quello in partite normali (solo risultati/)."""
    folders = [Path(base) / FORCED_FOLDER, Path(base)]
    if draft:
        folders = [f / "draft" for f in folders]
    found = [latest_file(n_players, f) for f in folders if latest_file(n_players, f).exists()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def find_nearest_corrections(n_players: int, folder: Path = LEARN_FOLDER) -> Path | None:
    """Come find_corrections, ma se per quel numero di giocatori non c'è niente usa
    quelle del numero più vicino (le correzioni a 2 giocatori valgono anche a 3)."""
    for other in sorted(range(2, 6), key=lambda n: (abs(n - n_players), n)):
        path = find_corrections(other, folder)
        if path is not None:
            return path
    return None


def resolve_corrections(spec: str, n_players: int, draft: bool = False) -> Path:
    """"ultime" -> il file più recente per quel numero di giocatori (o il più vicino);
    altrimenti il percorso dato. Con il draft cerca prima quelle imparate con il draft."""
    if spec == "ultime":
        # Le correzioni imparate più di recente con learn.py (a mani forzate o in partite
        # normali: vince il file salvato per ultimo).
        path = newest_learned(n_players, draft)
        if path is not None:
            return path
        # Poi quelle incluse nel progetto (dati/mani_forzate/) e le altre.
        forced = LEARN_FOLDER / FORCED_FOLDER
        for folder in ([forced / "draft"] if draft else []) + [forced]:
            path = find_corrections(n_players, folder)     # solo per lo stesso numero di giocatori
            if path is not None:
                return path
    if spec == "ultime" and draft:
        path = find_nearest_corrections(n_players, LEARN_FOLDER / "draft")
        if path is not None:
            return path
        print("(Nessuna correzione imparata con il draft: uso quelle senza draft)")
    if spec == "ultime":
        path = find_nearest_corrections(n_players)
        if path is None:
            raise SystemExit("Nessuna correzione imparata: lancia prima learn.py")
        if path != find_corrections(n_players):
            print(f"(Per {n_players} giocatori non ho ancora correzioni: uso {path.name})")
        return path
    path = Path(spec)
    if not path.exists():
        raise SystemExit(f"File di correzioni non trovato: {spec}")
    return path


@dataclass
class PlayerRecord:
    """Un giocatore in una partita: cosa ha preso e come è andata."""
    game: str                      # identificativo della partita (round e seed)
    seat: int
    corporation: str
    preludes: list[str]
    cards: list[str]               # carte progetto giocate
    score: float
    expected: float = 0.0          # PV che le regole del bot si aspettavano da tutto questo
    weight: float = 1.0            # peso nella regressione (i round vecchi pesano meno)
    phases: list[int] = field(default_factory=list)   # fase in cui è stata giocata ogni carta
                                                      # (stesso ordine di `cards`; vuota = non si sa)
    # Bot a piani: i temi del piano quando è stata giocata ogni carta (stesso ordine di
    # `cards`), i temi quando sono stati giocati i preludi, e il piano a fine partita.
    card_plans: list[tuple] = field(default_factory=list)
    prelude_plans: list[tuple] = field(default_factory=list)
    plan: tuple = ()


@dataclass
class PowerEntry:
    kind: str
    name: str
    plays: float                   # quante volte è stata giocata (in tutti i round)
    power: float                   # PV rispetto alla media del suo tipo
    margin: float                  # margine di errore (95%) della potenza
    correction: float              # PV in più (+) o in meno (-) di quanto stima il bot


@dataclass
class PowerTable:
    entries: list[PowerEntry] = field(default_factory=list)
    records: int = 0
    lesson_weights: dict[str, float] = field(default_factory=dict)   # vedi fit(lessons=...)
    # Carte, preludi e corporazioni MAI giocati in questi dati: tengono la correzione
    # di prima (o quella della tua lezione), invece di tornare a zero.
    unseen: dict[str, float] = field(default_factory=dict)

    def corrections(self) -> dict[str, float]:
        result = dict(self.unseen)
        result.update({e.name: round(e.correction, 3) for e in self.entries if e.kind in KINDS})
        return result

    def uncertainties(self) -> dict[str, float]:
        """Quanto è incerta ogni correzione (deviazione standard, in PV): serve a
        learn.py per esplorare di più le carte che conosce meno."""
        return {e.name: round(e.margin / 1.96, 3) for e in self.entries
                if e.kind in KINDS + (PAIR_KIND,) and e.plays > 0}

    def pair_corrections(self) -> dict[str, float]:
        """Accoppiate: quanti PV in più dà giocarle insieme, oltre a quanto stima il bot."""
        return {e.name: round(e.correction, 3) for e in self.entries if e.kind == PAIR_KIND}

    def phase_corrections(self) -> dict[str, list[float]]:
        """Per ogni carta, lo scostamento della correzione in ciascuna fase (PV):
        il bot usa correzione + scostamento della fase in cui si trova."""
        result: dict[str, list[float]] = {}
        for e in self.entries:
            if e.kind == PHASE_KIND:
                name, _, k = e.name.rpartition("|")
                result.setdefault(name, [0.0] * len(PHASE_NAMES))[int(k)] = round(e.correction, 3)
        return result

    def plan_corrections(self) -> dict[str, float]:
        """Bot a piani: "carta|tema" -> PV in più se la giochi dentro quel piano."""
        return {e.name: round(e.correction, 3) for e in self.entries if e.kind == PLAN_KIND}

    def phase_ranking(self) -> list[tuple[PowerEntry, list[PowerEntry | None]]]:
        """Le carte con le loro fasi: (carta, [fase 0..3 oppure None])."""
        phases: dict[str, list[PowerEntry | None]] = {}
        for e in self.entries:
            if e.kind == PHASE_KIND:
                name, _, k = e.name.rpartition("|")
                phases.setdefault(name, [None] * len(PHASE_NAMES))[int(k)] = e
        return [(e, phases[e.name]) for e in self.ranking("carta") if e.name in phases]

    def ranking(self, kind: str, min_plays: float = 0) -> list[PowerEntry]:
        items = [e for e in self.entries if e.kind == kind and e.plays >= min_plays]
        return sorted(items, key=lambda e: (-e.power, e.name))

    def save(self, folder: Path, extra: dict | None = None) -> list[Path]:
        """Salva le correzioni (JSON, per il bot) e la classifica (CSV, per te)."""
        folder.mkdir(parents=True, exist_ok=True)
        json_path = folder / "correzioni.json"
        json_path.write_text(json.dumps(
            {"correzioni": self.corrections(), "coppie": self.pair_corrections(),
             "incertezze": self.uncertainties(),
             "correzioni_fase": self.phase_corrections(),
             "giocatori_registrati": self.records,
             **(extra or {})}, ensure_ascii=False, indent=1), encoding="utf-8")
        csv_path = folder / "potenza_carte.csv"
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["tipo", "nome", "giocata", "potenza_pv", "margine", "correzione_pv"])
            for kind in KINDS + (PAIR_KIND, THEME_KIND, PLAN_KIND):
                for e in self.ranking(kind):
                    writer.writerow([e.kind, e.name, round(e.plays, 1), round(e.power, 2),
                                     round(e.margin, 2), round(e.correction, 2)])
        saved = [json_path, csv_path]
        by_phase = self.phase_ranking()
        if by_phase:
            # Per te: la potenza di ogni carta in ogni fase (generale + scostamento).
            phase_path = folder / "potenza_carte_per_fase.csv"
            with phase_path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                header = ["nome", "giocata", "potenza_pv", "margine"]
                for name in PHASE_NAMES:
                    header += [f"giocata_{name}", f"potenza_{name}", f"margine_{name}"]
                writer.writerow(header)
                for card, phases in by_phase:
                    row = [card.name, round(card.plays, 1), round(card.power, 2), round(card.margin, 2)]
                    for e in phases:
                        row += (["", "", ""] if e is None else
                                [round(e.plays, 1), round(card.power + e.power, 2), round(e.margin, 2)])
                    writer.writerow(row)
            saved.append(phase_path)
        return saved


def fit(records: list[PlayerRecord], ridge: float = RIDGE,
        prior: dict[str, float] | None = None,
        pairs: dict[str, float] | None = None,
        lessons: dict[str, float] | None = None,
        lesson_weights: dict[str, float] | None = None,
        phase_prior: dict[str, list[float]] | None = None,
        plan_cards: dict[str, set[str]] | None = None,
        plan_prior: dict[str, float] | None = None) -> PowerTable:
    """Calcola potenza e correzioni di ogni carta, preludio e corporazione.

    prior: correzioni già imparate in passato. Le stime partono da lì invece
    che da zero: una carta vista poche volte nei dati nuovi tiene (quasi) la
    correzione di prima, una vista spesso si aggiorna con i dati nuovi.
    pairs: le accoppiate da verificare ("A + B") con la stima di partenza (la
    fiducia data dalle lezioni, o quanto imparato nei round prima).
    lessons: le TUE indicazioni (insegna.py): per una carta, un preludio, una
    corporazione o un'accoppiata, la correzione verso cui spingere. Pesano quanto
    lesson_weights[nome]; se il peso non è dato, pesa QUANTO I DATI di questo fit su
    quell'elemento (50% tu, 50% le partite). I pesi scelti si trovano poi in
    table.lesson_weights: ripassandoli ai fit successivi restano fissi mentre i dati
    crescono, e la tua indicazione conta sempre meno.
    Fasi: se i giocatori registrano la fase di ogni carta giocata (PlayerRecord.phases),
    ogni carta riceve anche uno scostamento per fase (vedi PHASE_NAMES), che parte da
    phase_prior (gli scostamenti imparati prima) o da zero.
    Piani: con plan_cards (tema -> carte del tema) e i piani registrati nei giocatori
    (PlayerRecord.card_plans), ogni carta del tema giocata DENTRO un piano con quel tema
    riceve una colonna "carta|tema" (quanto vale in più lì), che parte da plan_prior
    (le tue ★ e ✓, o ciò che si è imparato prima); e ogni tema una colonna "tema"
    (quanto vale seguire quel piano, a parità di carte).
    """
    if not records:
        return PowerTable()

    # 1. Le "colonne": una per ogni carta, preludio, corporazione e posto.
    columns: dict[tuple[str, str], int] = {}

    def column(kind: str, name: str) -> int:
        return columns.setdefault((kind, name), len(columns))

    pair_index: dict[str, list[tuple[str, str]]] = defaultdict(list)   # nome -> [(compagna, coppia)]
    for key in (pairs or {}):
        a, _, b = key.partition(" + ")
        pair_index[a].append((b, key))

    rows_features = []
    for r in records:
        features = [column("carta", c) for c in r.cards]
        if r.phases:
            features += [column(PHASE_KIND, f"{c}|{k}") for c, k in zip(r.cards, r.phases)]
        if plan_cards:
            for name, plan in list(zip(r.cards, r.card_plans)) + list(zip(r.preludes, r.prelude_plans)):
                for theme in plan:
                    if name in plan_cards.get(theme, ()):
                        features.append(column(PLAN_KIND, f"{name}|{theme}"))
            features += [column(THEME_KIND, theme) for theme in r.plan]
        if pair_index:
            owned = set(r.cards) | set(r.preludes) | {r.corporation}
            for name in owned:
                for partner, key in pair_index.get(name, ()):
                    if partner in owned:
                        features.append(column(PAIR_KIND, key))
        features += [column("preludio", p) for p in r.preludes]
        if r.corporation:
            features.append(column("corporazione", r.corporation))
        if r.seat > 1:                       # il posto 1 è il riferimento
            features.append(column("posto", str(r.seat)))
        rows_features.append(features)

    # 2. Punti relativi alla media del tavolo (e lo stesso per le stime del bot).
    by_game: dict[str, list[PlayerRecord]] = defaultdict(list)
    for r in records:
        by_game[r.game].append(r)
    mean_score = {g: sum(p.score for p in ps) / len(ps) for g, ps in by_game.items()}
    mean_expected = {g: sum(p.expected for p in ps) / len(ps) for g, ps in by_game.items()}
    relative = np.array([r.score - mean_score[r.game] for r in records])
    surprise = relative - np.array([r.expected - mean_expected[r.game] for r in records])
    weights = np.array([r.weight for r in records])

    # 3. Le caratteristiche di ogni giocatore, meno la media del suo tavolo.
    n_cols = len(columns)
    table_sum: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for r, features in zip(records, rows_features):
        for j in features:
            table_sum[r.game][j] += 1.0
    table_size = {g: len(ps) for g, ps in by_game.items()}

    def block_matrix(start: int, stop: int) -> np.ndarray:
        x = np.zeros((stop - start, n_cols))
        for i in range(start, stop):
            for j in rows_features[i]:
                x[i - start, j] += 1.0
            game = records[i].game
            for j, total in table_sum[game].items():
                x[i - start, j] -= total / table_size[game]
        return x

    # 4. Regressione ridge, a blocchi per non occupare troppa memoria:
    #    (XᵀWX + ridge·I) · coefficienti = XᵀW·y
    xtx = np.zeros((n_cols, n_cols))
    xty = np.zeros((n_cols, 2))
    plays = np.zeros(n_cols)          # pesate: servono per la media del tipo
    counts = np.zeros(n_cols)         # vere: quelle che mostriamo
    for r, features in zip(records, rows_features):
        for j in features:
            plays[j] += r.weight
            counts[j] += 1
    targets = np.stack([relative, surprise], axis=1)
    block = 5000
    for start in range(0, len(records), block):
        stop = min(start + block, len(records))
        x = block_matrix(start, stop)
        w = weights[start:stop, None]
        xtx += x.T @ (x * w)
        xty += x.T @ (targets[start:stop] * w)
    system = xtx + ridge * np.eye(n_cols)
    if prior:
        # Ridge "verso ciò che sapevamo": (XᵀWX + ridge·I) b = XᵀWy + ridge·b_prima
        for (kind, name), j in columns.items():
            if kind in KINDS:
                xty[j, 1] += ridge * prior.get(name, 0.0)
    for (kind, name), j in columns.items():
        if kind == PAIR_KIND:      # accoppiate: si parte dalla fiducia (o da ciò che sapevamo)
            xty[j, 1] += ridge * pairs.get(name, 0.0)
    for (kind, name), j in columns.items():
        if kind == PHASE_KIND:     # scostamenti per fase: più prudenti, verso ciò che sapevamo
            system[j, j] += PHASE_RIDGE
            card, _, k = name.rpartition("|")
            before = (phase_prior or {}).get(card)
            if before:
                xty[j, 1] += (ridge + PHASE_RIDGE) * before[int(k)]
    for (kind, name), j in columns.items():
        if kind == PLAN_KIND:      # dentro il piano: prudenti, verso le tue ★ e ✓
            system[j, j] += PLAN_RIDGE
            xty[j, 1] += (ridge + PLAN_RIDGE) * (plan_prior or {}).get(name, 0.0)
    # Le tue lezioni spostano solo le CORREZIONI del bot (colonna 1): la potenza e la
    # sinergia misurate (colonna 0) e i loro margini restano quelli dei soli dati.
    data_system = system.copy()
    chosen_weights: dict[str, float] = {}
    for (kind, name), j in columns.items():
        if lessons and name in lessons and (kind in KINDS or kind == PAIR_KIND):
            weight = (lesson_weights or {}).get(name)
            if weight is None:                     # quanto pesano i dati: 50 e 50
                weight = max(float(xtx[j, j]), LESSON_MIN_WEIGHT)
            chosen_weights[name] = round(weight, 3)
            system[j, j] += weight
            xty[j, 1] += weight * lessons[name]
    coefficients = np.empty_like(xty)
    coefficients[:, 0] = np.linalg.solve(data_system, xty[:, 0])
    coefficients[:, 1] = np.linalg.solve(system, xty[:, 1])

    # 5. Margine di errore: dispersione dei residui × incertezza di ogni coefficiente.
    residual_var = 0.0
    total_weight = weights.sum()
    for start in range(0, len(records), block):
        stop = min(start + block, len(records))
        x = block_matrix(start, stop)
        residual = relative[start:stop] - x @ coefficients[:, 0]
        residual_var += float((weights[start:stop] * residual ** 2).sum())
    sigma = (residual_var / max(total_weight, 1.0)) ** 0.5
    inverse = np.linalg.inv(data_system)
    margins = 1.96 * sigma * np.sqrt(np.diag(inverse))

    # 5b. Fasi: lo scostamento medio di ogni carta passa nel suo valore generale, così
    #     il valore generale è la media delle fasi (le previsioni non cambiano). Il
    #     margine di una fase è quello del valore "generale + scostamento".
    phase_margins: dict[int, float] = {}
    phase_columns: dict[int, list[int]] = defaultdict(list)
    # Come si legge il valore generale di ogni elemento dai coefficienti: per una carta
    # con le fasi è la colonna della carta + la media pesata dei suoi scostamenti.
    readout: dict[int, tuple[list[int], np.ndarray]] = {}
    for (kind, name), j in columns.items():
        if kind == PHASE_KIND:
            phase_columns[columns[("carta", name.rpartition("|")[0])]].append(j)
    for c, js in phase_columns.items():
        w = plays[js]
        if w.sum() > 0:
            mean_dev = (coefficients[js] * w[:, None]).sum(axis=0) / w.sum()
            coefficients[js] -= mean_dev
            coefficients[c] += mean_dev
            # Margine del valore generale = margine della media delle fasi (non quello
            # della sola colonna della carta, che con le fasi accanto è gonfiato).
            a = np.zeros(len(inverse))
            a[c] = 1.0
            a[js] += w / w.sum()
            idx = [c] + list(js)
            readout[c] = (idx, a[idx])
        for j in js:
            var = inverse[c, c] + inverse[j, j] + 2 * inverse[c, j]
            phase_margins[j] = float(1.96 * sigma * max(float(var), 0.0) ** 0.5)

    # 6. Rispetto alla media del proprio tipo (carta media, preludio medio...).
    table = PowerTable(records=len(records))
    table.lesson_weights = chosen_weights
    for kind in KINDS:
        idx = [j for (k, _), j in columns.items() if k == kind]
        if not idx:
            continue
        w = plays[idx]
        # Margine di "questo elemento meno la media del suo tipo": il dubbio comune a
        # tutto il tipo (per esempio "tutte le corporazioni valgono un po' di più",
        # che la regressione non può distinguere perché ognuno ne ha sempre una)
        # non conta, perché la classifica le confronta tra loro.
        used = sorted({col for j in idx for col in readout.get(j, ([j], None))[0]})
        where = {col: i for i, col in enumerate(used)}
        rows = np.zeros((len(idx), len(used)))
        for r, j in enumerate(idx):
            cols, values = readout.get(j, ([j], np.ones(1)))
            for col, v in zip(cols, values):
                rows[r, where[col]] += v
        share = w / max(w.sum(), 1e-9)
        rows -= share @ rows
        variance = np.einsum("ij,jk,ik->i", rows, inverse[np.ix_(used, used)], rows)
        for r, j in enumerate(idx):
            margins[j] = 1.96 * sigma * float(max(variance[r], 0.0)) ** 0.5
        mean_power = float((coefficients[idx, 0] * w).sum() / max(w.sum(), 1e-9))
        mean_correction = float((coefficients[idx, 1] * w).sum() / max(w.sum(), 1e-9))
        for (k, name), j in columns.items():
            if k == kind:
                table.entries.append(PowerEntry(
                    kind, name, float(counts[j]), float(coefficients[j, 0]) - mean_power,
                    float(margins[j]), float(coefficients[j, 1]) - mean_correction))
    for (k, name), j in columns.items():
        if k == PAIR_KIND:         # la sinergia è già "in più": niente media da togliere
            table.entries.append(PowerEntry(PAIR_KIND, name, float(counts[j]),
                                            float(coefficients[j, 0]), float(margins[j]),
                                            float(coefficients[j, 1])))
    for (k, name), j in columns.items():
        if k == PHASE_KIND:
            table.entries.append(PowerEntry(PHASE_KIND, name, float(counts[j]),
                                            float(coefficients[j, 0]), phase_margins[j],
                                            float(coefficients[j, 1])))
    themes = [j for (k, _), j in columns.items() if k == THEME_KIND]
    theme_mean = (float((coefficients[themes, 0] * plays[themes]).sum() / max(plays[themes].sum(), 1e-9))
                  if themes else 0.0)
    for (k, name), j in columns.items():
        if k == PLAN_KIND:         # già "in più rispetto a fuori dal piano"
            table.entries.append(PowerEntry(PLAN_KIND, name, float(counts[j]),
                                            float(coefficients[j, 0]), float(margins[j]),
                                            float(coefficients[j, 1])))
        elif k == THEME_KIND:      # rispetto al tema medio
            table.entries.append(PowerEntry(THEME_KIND, name, float(counts[j]),
                                            float(coefficients[j, 0]) - theme_mean,
                                            float(margins[j]), float(coefficients[j, 1])))
    # Elementi mai giocati in questi dati: la tua lezione, altrimenti ciò che sapevamo.
    seen_items = {name for (k, name) in columns if k in KINDS}
    for name, value in {**(prior or {}), **{k: v for k, v in (lessons or {}).items()
                                            if PAIR_SEPARATOR not in k}}.items():
        if name not in seen_items:
            table.unseen[name] = round(float(value), 3)
    # Accoppiate mai giocate insieme in questi dati: restano alla stima di partenza.
    seen = {name for (k, name) in columns if k == PAIR_KIND}
    for key, value in (pairs or {}).items():
        if key not in seen:
            table.entries.append(PowerEntry(PAIR_KIND, key, 0.0, 0.0, 0.0, value))
    for (k, name), j in columns.items():
        if k == "posto":
            table.entries.append(PowerEntry("posto", name, float(counts[j]),
                                            float(coefficients[j, 0]), float(margins[j]), 0.0))
    return table
