"""La funzione di valore: un modello che guarda una situazione e prevede come finirà.

IDEA
Il bot a regole e le correzioni di learn.py danno a ogni carta un valore fisso.
Ma una carta debole in media può essere ottima in una certa situazione (e
viceversa). Qui il bot impara il valore delle SITUAZIONI:

1. durante le partite si registrano "fotografie" della partita in momenti a caso
   della fase azioni, dal punto di vista di ogni giocatore (tm_sim/features.py,
   150 numeri), e alla fine il risultato: punti del giocatore meno la media degli
   avversari;
2. un modello di gradient boosting (scikit-learn, HistGradientBoostingRegressor:
   tanti piccoli alberi "se... allora...", ognuno corregge gli errori dei
   precedenti) impara a prevedere il risultato dalla fotografia;
3. ValueBot, a ogni decisione importante, prova le mosse migliori secondo le
   regole su una copia della partita, fotografa la situazione dopo ogni mossa e
   sceglie quella con la previsione più alta. Così una carta si gioca quando, IN
   QUEL MOMENTO, migliora le prospettive, qualunque sia il suo valore medio.

valore.py ripete il ciclo: partite -> modello -> bot migliore -> nuove partite.
"""

from __future__ import annotations

import os
import pickle
import random
from pathlib import Path

# scikit-learn (tramite joblib) prova a contare i core fisici con il comando "wmic",
# che Windows 11 non ha più: stampa un lungo avviso innocuo. Il conteggio si salta
# solo se il limite è PIÙ BASSO dei core del computer (uguale non basta): uno in meno.
os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(max(1, (os.cpu_count() or 2) - 1)))

import numpy as np

from tm_sim.bots import RuleBot, top_candidates
from tm_sim.features import FEATURE_NAMES, N_FEATURES, features
from tm_sim.game import Game, Phase, Setup

_MODELS: dict[str, dict] = {}       # modelli già caricati in questo processo (percorso -> modello)
VALUE_FOLDER = Path(__file__).resolve().parent.parent / "risultati" / "valore"


def latest_model(n_players: int, draft: bool = True, folder: Path = VALUE_FOLDER) -> Path:
    """Dove valore.py salva il modello più recente per quel numero di giocatori."""
    return Path(folder) / ("draft" if draft else "senza_draft") / f"ultimo_modello_{n_players}_giocatori.pkl"


def resolve_model(spec: str, n_players: int, draft: bool = True) -> Path:
    """"ultimo" -> il modello più recente per quel numero di giocatori (o il più
    vicino); altrimenti il percorso dato."""
    if spec == "ultimo":
        for n in sorted(range(2, 6), key=lambda k: (abs(k - n_players), k)):
            path = latest_model(n, draft)
            if path.exists():
                if n != n_players:
                    print(f"(Per {n_players} giocatori non c'è ancora un modello: uso quello a {n})")
                return path
        raise SystemExit("Nessun modello addestrato: lancia prima python valore.py")
    path = Path(spec)
    if not path.exists():
        raise SystemExit(f"Modello non trovato: {spec}")
    return path
_THREAD_LIMIT = None                # vedi _single_thread


def _single_thread() -> None:
    """Nei processi che giocano, il modello usa UN solo thread per le previsioni:
    con più processi in parallelo, ognuno che apre 20 thread manderebbe il PC in
    crisi (e andrebbe più piano)."""
    global _THREAD_LIMIT
    if _THREAD_LIMIT is None:
        try:
            from threadpoolctl import threadpool_limits
            _THREAD_LIMIT = threadpool_limits(1)
        except ImportError:          # senza threadpoolctl: pazienza, funziona lo stesso
            _THREAD_LIMIT = False


def load_model(path: str | Path) -> dict:
    """Carica (una volta per processo) un modello salvato da save_model."""
    key = str(path)
    if key not in _MODELS:
        try:
            with open(path, "rb") as f:
                data = pickle.load(f)
        except (ImportError, AttributeError):
            # Salvato con un'altra versione di scikit-learn: si leggono solo gli
            # alberi (bastano al valutatore veloce), senza scikit-learn.
            with open(path, "rb") as f:
                data = _TolerantUnpickler(f).load()
            if not FastForest(data["model"]).ok:
                raise SystemExit(f"Il modello {path} è stato salvato con scikit-learn "
                                 f"{data.get('sklearn', '?')} e non riesco a leggerlo: "
                                 "rifai l'addestramento con questa versione")
        prepare(data, path)
        _MODELS[key] = data
    return _MODELS[key]


class _Stub:
    """Un oggetto di scikit-learn letto senza scikit-learn: tiene solo i suoi dati."""

    def __init__(self, *args, **kwargs):
        self._args = args

    def __setstate__(self, state):
        if isinstance(state, tuple):          # (stato, slot) o simili
            state = next((x for x in state if isinstance(x, dict)), {})
        if isinstance(state, dict):
            self.__dict__.update(state)


class _TolerantUnpickler(pickle.Unpickler):
    """Legge un modello anche se la versione di scikit-learn è diversa: le classi di
    scikit-learn diventano "contenitori" con lo stesso nome (vedi FastForest)."""

    def find_class(self, module, name):
        try:
            return super().find_class(module, name)
        except (ImportError, AttributeError):
            # Moduli interni di scikit-learn che in questa versione non esistono più
            # (per esempio "_loss"): un contenitore con lo stesso nome della classe.
            return type(name, (_Stub,), {})


def prepare(data: dict, path: str | Path = "(modello)") -> dict:
    """Prepara un modello per le previsioni: il valutatore veloce e le COLONNE della
    fotografia che usa. Un modello addestrato con una fotografia più vecchia (meno
    numeri) funziona ancora: riceve solo i numeri che conosceva."""
    if "columns" not in data:
        names = data.get("features", FEATURE_NAMES)
        index = {name: i for i, name in enumerate(FEATURE_NAMES)}
        missing = [name for name in names if name not in index]
        if missing:
            raise SystemExit(f"Il modello {path} usa numeri che la fotografia non ha più "
                             f"({', '.join(missing[:3])}...): rifai l'addestramento (valore.py --da-zero)")
        data["columns"] = np.array([index[name] for name in names], dtype=np.int64)
        data["all_columns"] = len(names) == N_FEATURES and list(names) == FEATURE_NAMES
    if "fast" not in data:
        data["fast"] = FastForest(data["model"])
    return data


def predict(data: dict, rows: list) -> np.ndarray:
    """Previsioni del modello per delle fotografie complete (lunghe N_FEATURES)."""
    x = np.asarray(rows, dtype=np.float32)
    if not data["all_columns"]:
        x = x[:, data["columns"]]
    return data["fast"].predict(x)


class FastForest:
    """Le previsioni del modello, ma più veloci per poche righe alla volta.

    scikit-learn percorre i 500 alberi uno alla volta (circa 3,5 ms anche per una
    sola riga). Qui tutti gli alberi sono in un'unica tabella e si scende di un
    livello alla volta in TUTTI gli alberi e per TUTTE le righe insieme (numpy):
    stesse previsioni, circa 4 volte più veloce. Se il modello non è di quelli che
    sappiamo leggere, si usa la previsione normale di scikit-learn."""

    def __init__(self, model):
        self.model = model
        self.ok = False
        try:
            trees = [predictors[0].nodes for predictors in model._predictors]
            if (len(model._predictors[0]) != 1 or any(t["is_categorical"].any() for t in trees)
                    or type(model._loss).__name__ != "HalfSquaredError"):
                return
        except AttributeError:
            return
        sizes = [len(t) for t in trees]
        offsets = np.cumsum([0] + sizes[:-1])
        nodes = np.concatenate(trees)
        shift = np.repeat(offsets, sizes)
        self.feature = nodes["feature_idx"].astype(np.int64)
        self.threshold = nodes["num_threshold"].astype(np.float64)
        self.left = nodes["left"].astype(np.int64) + shift
        self.right = nodes["right"].astype(np.int64) + shift
        self.leaf = nodes["is_leaf"].astype(bool)
        self.missing_left = nodes["missing_go_to_left"].astype(bool)
        self.value = nodes["value"].astype(np.float64)
        self.roots = offsets.astype(np.int64)
        self.depth = int(nodes["depth"].max())
        self.baseline = float(np.ravel(model._baseline_prediction)[0])
        self.ok = True

    def predict(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        if not self.ok:
            return self.model.predict(x)
        n = len(x)
        # Un "cammino" per ogni (albero, riga); si porta avanti solo chi non è
        # ancora arrivato a una foglia.
        current = np.repeat(self.roots, n)
        row = np.tile(np.arange(n), len(self.roots))
        active = np.flatnonzero(~self.leaf[current])
        while active.size:
            nodes = current[active]
            values = x[row[active], self.feature[nodes]]
            go_left = np.where(np.isnan(values), self.missing_left[nodes], values <= self.threshold[nodes])
            nodes = np.where(go_left, self.left[nodes], self.right[nodes])
            current[active] = nodes
            active = active[~self.leaf[nodes]]
        return self.baseline + self.value[current].reshape(len(self.roots), n).sum(axis=0)


def save_model(model, path: Path, info: dict) -> None:
    import sklearn
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump({"model": model, "features": FEATURE_NAMES, "sklearn": sklearn.__version__,
                     **info}, f)


# ---------------------------------------------------------------------------
# Il bot
# ---------------------------------------------------------------------------

class ValueBot(RuleBot):
    """Bot che sceglie le mosse importanti con la funzione di valore.

    model: il file del modello (salvato da valore.py) o il modello già caricato.
    candidates: quante mosse provare (le migliori secondo le regole).
    rule_weight: quanto conta ANCHE il giudizio delle regole (0 = solo il modello).
        Il punteggio di ogni candidata è previsione del modello + rule_weight ×
        (punteggio delle regole convertito in PV): con un modello ancora impreciso,
        le regole fanno da paracadute; il modello decide quando vede differenze vere.
    Le altre opzioni vanno al bot a regole, che propone le candidate e decide le
    scelte minori (dove piazzare una tessera, chi attaccare, cosa comprare).
    """

    name = "valore"

    def __init__(self, seed: int | None = None, model: str | dict | None = None,
                 candidates: int = 6, rule_weight: float = 0.5, **rule_options):
        super().__init__(seed, **rule_options)
        if model is None:
            raise ValueError("ValueBot ha bisogno di un modello (model=...)")
        data = load_model(model) if isinstance(model, (str, Path)) else prepare(model)
        self.model = data
        self.candidates = candidates
        self.rule_weight = rule_weight
        self.evaluations = 0
        _single_thread()

    def choose(self, game: Game, actions: list):
        if len(actions) == 1 or not worth_thinking(game):
            return super().choose(game, actions)
        player = game.current_player
        ranked = sorted(actions, key=lambda a: (self.score(game, player, a), self.rng.random()),
                        reverse=True)
        if self.score(game, player, ranked[0]) >= self.ALWAYS_GOOD:
            return ranked[0]
        candidates = top_candidates(ranked, self.candidates)
        index = game.state.players.index(player)
        rows = []
        for action in candidates:
            sim = game.clone()
            sim.apply(action, check=False)
            self._settle(sim, index)
            rows.append(features(sim, sim.state.players[index], self))
        self.evaluations += len(rows)
        predictions = predict(self.model, rows)
        if self.rule_weight:
            from tm_sim import heuristics as h
            vp = h.vp_value(game)
            predictions = [pred + self.rule_weight * self.score(game, player, a) / vp
                           for pred, a in zip(predictions, candidates)]
        best = max(range(len(candidates)), key=lambda k: (predictions[k], -k))
        return candidates[best]

    def _settle(self, sim: Game, index: int, limit: int = 40) -> None:
        """Dopo la mossa, risolve le decisioni minori dello stesso giocatore (tessere,
        scelte, attacchi...) con le regole: si valuta la situazione "a mossa finita"."""
        for _ in range(limit):
            if sim.is_over() or sim.current != index or worth_thinking(sim) or sim.phase is not Phase.ACTION:
                return
            sim.apply(RuleBot.choose(self, sim, sim.legal_actions()), check=False)


def worth_thinking(game: Game) -> bool:
    """Le decisioni "vere" della fase azioni (non tessere, attacchi, scelte in attesa)."""
    player = game.current_player
    return (game.phase is Phase.ACTION and not game.state.pending_tiles
            and not game.pending_choices and not game.pending_attacks and not game.revealed
            and not game.selling and not game.bonus_play
            and not player.drafted and not player.prelude_choices)


# ---------------------------------------------------------------------------
# Partite che registrano le situazioni
# ---------------------------------------------------------------------------

RECORD_PROBABILITY = 0.04      # a ogni decisione vera, probabilità di fotografare il tavolo
                               # (circa 35 fotografie a partita con 5 giocatori)


def play_recorded_game(seed: int, n_players: int, make_bot, draft: bool = True,
                       setup: Setup = Setup.PRELUDE,
                       probability: float = RECORD_PROBABILITY,
                       judge=None, min_start_cards: int = 0) -> tuple[list, list, list]:
    """Gioca una partita e registra fotografie della situazione. Restituisce
    (fotografie, risultati, posizioni al tavolo); il risultato è punti finali meno la
    media degli avversari.

    Le fotografie si scattano a caso durante tutta la fase azioni (a ogni decisione
    vera, con probabilità `probability`), e ogni volta dal punto di vista di TUTTI i
    giocatori, anche di chi ha già passato: il bot valuta la situazione subito dopo
    una mossa qualsiasi (anche "passa"), quindi il modello deve aver visto situazioni
    di ogni tipo, non solo l'inizio delle generazioni.
    judge: il bot a regole con le correzioni, per i numeri sulla qualità della mano
    (vedi features.quality)."""
    names = [f"Posto {i + 1}" for i in range(n_players)]
    game = Game(names, seed=seed, setup=setup, draft=draft, min_start_cards=min_start_cards)
    bots = {name: make_bot(seed * 10 + i) for i, name in enumerate(names)}
    rng = random.Random(seed * 13 + 5)
    snapshots, seats = [], []
    while not game.is_over():
        if worth_thinking(game) and rng.random() < probability:
            for index, player in enumerate(game.state.players):
                snapshots.append(features(game, player, judge))
                seats.append(index)
        action = bots[game.current_player.name].choose(game, game.legal_actions())
        game.apply(action, check=False)
    scores = [game.score(p) for p in game.state.players]
    results = []
    for seat in seats:
        others = [s for i, s in enumerate(scores) if i != seat]
        results.append(scores[seat] - sum(others) / len(others))
    return snapshots, results, seats


def bot_maker(kind: str, model_path: str | None, corrections: str | None, valued_share: float):
    """Chi gioca le partite di raccolta: bot a regole, oppure ValueBot (in una quota
    dei posti, scelti a caso), tutti con le stesse correzioni."""
    def make(seed: int):
        rng = random.Random(seed * 7 + 1)
        if kind == "valore" and model_path and rng.random() < valued_share:
            return ValueBot(seed, model=model_path, random_corporation=True, card_power=corrections)
        return RuleBot(seed, random_corporation=True, card_power=corrections)
    return make


def collect_chunk(job: tuple) -> tuple[np.ndarray, ...]:
    """Un gruppo di partite di raccolta (gira in un processo separato).
    Restituisce fotografie, risultati, identificativo della partita, momento della
    fotografia nella partita (0, 1, 2...) e posto al tavolo: con momento e posto si
    ricostruisce la sequenza delle fotografie di ogni giocatore (vedi td_targets)."""
    seeds, n_players, draft, kind, model_path, corrections, valued_share = job[:7]
    min_start = job[7] if len(job) > 7 else 0
    make = bot_maker(kind, model_path, corrections, valued_share)
    judge = RuleBot(0, card_power=corrections) if corrections else None
    xs, ys, gs, ms, ss = [], [], [], [], []
    for seed in seeds:
        snapshots, results, seats = play_recorded_game(seed, n_players, make, draft, judge=judge,
                                                       min_start_cards=min_start)
        xs += snapshots
        ys += results
        gs += [seed] * len(results)
        ms += [i // n_players for i in range(len(results))]   # una fotografia per posto a momento
        ss += seats
    return (np.asarray(xs, dtype=np.float32).reshape(-1, N_FEATURES),
            np.asarray(ys, dtype=np.float32), np.asarray(gs, dtype=np.int64),
            np.asarray(ms, dtype=np.int32), np.asarray(ss, dtype=np.int8))


# ---------------------------------------------------------------------------
# Obiettivo "alla MuZero": TD(λ) con le previsioni del campione
# ---------------------------------------------------------------------------

def td_targets(x: np.ndarray, y: np.ndarray, games: np.ndarray, moments: np.ndarray,
               seats: np.ndarray, model, lam: float, batch: int = 20000,
               values: np.ndarray | None = None) -> np.ndarray:
    """L'obiettivo di ogni fotografia: non solo il risultato finale (che a inizio
    partita è pieno di caso), ma un misto tra la previsione del campione alla
    fotografia SUCCESSIVA dello stesso giocatore e, più in là, il risultato vero:

        G(t) = (1 - λ) · V(t+1) + λ · G(t+1),   G(ultima) = risultato finale

    λ = 1: solo il risultato finale (il metodo di prima); λ = 0: solo la previsione
    del momento dopo. Le previsioni si rifanno con il campione più recente a ogni
    ciclo ("reanalyse" di MuZero). A ogni momento le previsioni dei giocatori si
    portano a somma zero, come i risultati veri (punti meno la media degli altri)."""
    if values is None:                                   # (values: già calcolate, per i test)
        data = load_model(model) if isinstance(model, (str, Path)) else prepare(model)
        values = np.concatenate([predict(data, x[i:i + batch]) for i in range(0, len(x), batch)])
    targets = y.astype(np.float64).copy()
    order = np.lexsort((moments, seats, games))          # per partita, posto, momento
    g, s, m = games[order], seats[order], moments[order]
    v = values[order]
    # somma zero a ogni momento: si toglie la media dei giocatori in quel momento
    moment_key = np.stack([g, m], axis=1)
    _, moment_id = np.unique(moment_key, axis=0, return_inverse=True)
    moment_id = moment_id.ravel()
    v = v - np.bincount(moment_id, v)[moment_id] / np.bincount(moment_id)[moment_id]
    t = targets[order]
    result = t.copy()
    for i in range(len(order) - 2, -1, -1):              # all'indietro: G(t) da G(t+1)
        if g[i] == g[i + 1] and s[i] == s[i + 1]:
            result[i] = (1.0 - lam) * v[i + 1] + lam * result[i + 1]
    out = np.empty_like(result)
    out[order] = result
    return out.astype(np.float32)


# ---------------------------------------------------------------------------
# Addestramento
# ---------------------------------------------------------------------------

def train(x: np.ndarray, y: np.ndarray, games: np.ndarray, threads: int = 2,
          holdout: float = 0.1, seed: int = 0, target: np.ndarray | None = None):
    """Addestra il modello. Il 10% delle PARTITE (non delle fotografie: quelle della
    stessa partita si somigliano troppo) resta fuori, per misurare quanto il modello
    prevede bene situazioni mai viste. Restituisce (modello, resoconto).

    target: ciò che il modello impara (per esempio td_targets); il voto (R²) si dà
    sempre contro il risultato finale vero `y`, così i metodi si confrontano."""
    if target is None:
        target = y
    from sklearn.ensemble import HistGradientBoostingRegressor
    rng = np.random.default_rng(seed)
    unique = np.unique(games)
    test_games = set(rng.choice(unique, size=max(1, int(len(unique) * holdout)), replace=False).tolist())
    test = np.isin(games, list(test_games))
    model = HistGradientBoostingRegressor(
        max_iter=500, learning_rate=0.06, max_leaf_nodes=63, min_samples_leaf=80,
        l2_regularization=1.0, early_stopping=True, validation_fraction=0.1,
        n_iter_no_change=20, random_state=seed)
    try:
        from threadpoolctl import threadpool_limits
        limiter = threadpool_limits(threads)
    except ImportError:
        limiter = None
    model.fit(x[~test], target[~test])
    report = {"fotografie": int(len(y)), "partite": int(len(unique)), "alberi": int(model.n_iter_)}
    if test.any():
        report["r2"] = round(_r2(y[test], model.predict(x[test])), 3)
        generation = x[test, FEATURE_NAMES.index("generazione")]
        for label, mask in (("r2_inizio", generation <= 3), ("r2_fine", generation >= 7)):
            if mask.sum() > 50:
                report[label] = round(_r2(y[test][mask], model.predict(x[test][mask])), 3)
    model.fit(x, target)     # il modello finale usa tutti i dati
    report["alberi"] = int(model.n_iter_)
    if limiter is not None:
        limiter.restore_original_limits()
    return model, report


def _r2(y: np.ndarray, pred: np.ndarray) -> float:
    """Quanta parte delle differenze tra risultati il modello spiega (1 = tutta, 0 = niente)."""
    total = float(((y - y.mean()) ** 2).sum())
    return 1.0 - float(((y - pred) ** 2).sum()) / total if total else 0.0


def top_features(model, x: np.ndarray, y: np.ndarray, n: int = 12, seed: int = 0) -> list[tuple[str, float]]:
    """Le fotografie che il modello usa di più: quanto peggiora la previsione se si
    rimescola una colonna (importanza per permutazione, su un campione)."""
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(y), size=min(len(y), 5000), replace=False)
    xs, ys = x[idx], y[idx]
    base = float(((ys - model.predict(xs)) ** 2).mean())
    result = []
    for j, name in enumerate(FEATURE_NAMES):
        if np.all(xs[:, j] == xs[0, j]):
            continue
        shuffled = xs.copy()
        shuffled[:, j] = rng.permutation(shuffled[:, j])
        result.append((name, float(((ys - model.predict(shuffled)) ** 2).mean()) - base))
    result.sort(key=lambda kv: -kv[1])
    return result[:n]
