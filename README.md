# Terraforming Mars AI

[![Test](https://github.com/mcouquetes/terraforming-mars-ai/actions/workflows/test.yml/badge.svg)](https://github.com/mcouquetes/terraforming-mars-ai/actions/workflows/test.yml)
[![Licenza: GPL v3](https://img.shields.io/badge/licenza-GPLv3-blue.svg)](LICENSE)

**In English:** a Python game engine for the board game *Terraforming Mars*
(base game + Corporate Era + Prelude, Tharsis, 2–5 players, with draft), built to simulate
hundreds of thousands of games, and a family of AI players that learn from them:

- **Bots of increasing strength**: rule-based heuristics, a bot driven by a learned value
  function (gradient boosting, `valore.py`), Monte Carlo Tree Search with determinized
  hidden information (`tm_sim/mcts.py`), and "strategy-planning" bots that pick a game plan
  (e.g. plants + cities, science + cities) from their opening hand (`tm_sim/plans.py`).
- **What wins, measured**: the strength of every card, prelude, corporation and card/plan
  pair is estimated with a ridge regression over 150,000+ simulated games (`learn.py`,
  `learn_piani.py`); every change is validated with mirrored-seat A/B tests and confidence
  intervals (`tools/ab_test.py`); K-means clustering finds the winning game archetypes
  (`tools/anatomia.py`). Example finding: terraform rating barely separates winners from
  losers, while cities, milestones and awards do.
- **Copilot mode**: a Tkinter GUI that mirrors a live game against the AI of the official
  digital edition and suggests moves in real time (MCTS + learned value), with exact undo
  and save/resume.
- 400+ automated tests (pytest), parallel simulation (multiprocessing).

The documentation below is in Italian.

---

Un motore di gioco per Terraforming Mars scritto in Python, pensato per
simulare moltissime partite e ricavare **statistiche su carte, corporazioni
e preludi**: quali carte vincono di più, e quanto. Contiene anche le IA che
giocano: a regole, MCTS (che prova le mosse con simulazioni), a piani e una che
impara dalle simulazioni e dalle tue lezioni.

> Progetto amatoriale, non affiliato a FryxGames, Stronghold Games o Asmodee.
> Il repository contiene solo codice che implementa le regole, i dati numerici
> delle carte e brevi descrizioni scritte da noi: nessuna immagine né testo
> ufficiale delle carte. Non è un modo per giocare a Terraforming Mars: per giocare
> serve il gioco ufficiale (da tavolo o digitale), e il copilota lavora accanto a quello.

## Stato del progetto

- [x] Stato della partita: giocatori, risorse, produzioni, parametri globali
- [x] Azioni e turni (`legal_actions` / `apply`): progetti standard, conversioni, passa
- [x] Da 2 a 5 giocatori
- [x] Mappa Tharsis: piazzamento di oceani, città e foreste, bonus, punti delle città
- [x] Traguardi e riconoscimenti (mappa Tharsis)
- [x] Importazione automatica delle carte: **tutte** (215 carte progetto e 35 preludi)
- [x] Le 17 corporazioni di base, Corporate Era e Prelude, con i loro poteri
- [x] Preparazione vera: scelta di corporazione, preludi e carte iniziali
- [x] Carte che piazzano oceani, città e foreste "normali"
- [x] Tessere speciali (Capital, Mohole Area, Lava Flows...) e piazzamenti particolari
      (vulcani, città isolate, Noctis City, Ganymede e Phobos fuori da Marte)
- [x] Carte blu con effetti permanenti (sconti, metalli, requisiti, effetti a scatto)
- [x] Risorse sulle carte e punti vittoria variabili
- [x] Attacchi agli avversari (togliere piante, ridurre produzioni, rubare) e protezioni
- [x] Carte con scelte (Imported Hydrogen, Large Convoy, Artificial Photosynthesis...),
      risorse su altre carte (Imported Nitrogen...), "guarda N carte e tienine K",
      effetti con scelta (Viral Enhancers, Mars University, Olympus Conference)
- [x] Carte "di potenziale" con effetti variabili (Satellites, Insects, Toll Station...),
      tag jolly, effetti sulla carta successiva (Indentured Workers, Special Design),
      Land Claim, Robotic Workforce, Insulation, Eccentric Sponsor, Ecology Experts
- [x] Draft nella fase di ricerca (predefinito; `--senza-draft` per toglierlo)
- [x] Acquisto delle carte come al tavolo: le 10 carte iniziali (e le 4 di ogni
      generazione) si guardano tutte insieme e si decide in un colpo solo quali comprare
- [x] Vendita di brevetti
- [x] Scelta del pagamento, come da regolamento: si sceglie esattamente quanto acciaio e
      quanto titanio usare (costo 10 e 3 titanio: 3 titanio + 1 M€, 2 + 4, 1 + 7 oppure
      10 M€), sia tu sia i bot. Tra le mosse c'è il modo solito (None: i metalli che
      servono) e ogni altra quantità ("metalli 1/2" = 1 acciaio e 2 titanio); il metallo
      sprecato (che paga più del costo anche togliendone un'unità) non si può usare. I bot
      valore e MCTS provano al massimo 2 modi di pagare la stessa carta tra le candidate
- [x] Azioni delle carte blu (una volta per generazione), comprese Restricted Area e Industrial Center
- [x] Bot a regole (batte il bot casuale nel 100% delle partite): difende i riconoscimenti
      Miner e Thermalist a fine partita, vende brevetti quando serve e all'ultima generazione; aspetta a giocare
      le carte che mettono animali e microbi se in mano ha un buon bersaglio
      (parametri `combo_patience` e `combo_hope` di RuleBot) e quelle "di potenziale"
      finché più avanti renderanno chiaramente di più (`potential_patience`)
- [x] IA che "pensa avanti" (MCTS: `tm_sim/mcts.py`), più forte del bot a regole
- [x] Statistiche su carte, preludi e corporazioni (prima versione: correlazioni)
- [x] Simulazioni in parallelo su più core (sempre 2 core lasciati liberi)
- [x] Statistiche che separano l'effetto della carta dal contesto (regressione: `learn.py`)
- [x] Simulazioni a round che si passano le stime sulle carte: il bot corregge i suoi errori
- [x] Lezioni da un giocatore umano (`insegna.py`): accoppiate forti messe alla prova da `learn.py`
- [x] Mani forzate: mano iniziale imposta e comprata tutta, classifica delle mani iniziali
      e "mani campione" (`mani_campione.py`)
- [x] Funzione di valore (gradient boosting) e bot che sceglie le mosse in base alla
      situazione (`valore.py`)

Il resoconto dell'importazione è in [`tools/import_report.md`](tools/import_report.md)
(le uniche "escluse" sono le corporazioni, scritte a mano in `tm_sim/corporations.py`).

## Installazione

```bash
git clone https://github.com/mcouquetes/terraforming-mars-ai.git
cd terraforming-mars-ai
python -m venv .venv
source .venv/bin/activate      # su Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Serve Python 3.10 o più recente; le librerie esterne sono NumPy e scikit-learn (più pytest
per i test). Con Anaconda ci sono già.

## La versione con le finestre (gioca.py)

```bash
python gioca.py
```

Si apre una finestra (Tkinter, già incluso in Python per Windows e in Anaconda) con il
menù principale:

- **Mani iniziali**: come `insegna.py`, ma cliccando. Scegli corporazione, 2 preludi e le
  carte, confronti con il bot (le carte mostrano TU e BOT), poi clicchi le carte
  **fortissime da sole** (★) o due carte per un'**accoppiata**. Le lezioni vanno nello
  stesso file (`risultati/insegnamenti.json`) e `learn.py` le usa come sempre.
- **Le mie lezioni**: il riassunto delle lezioni e le lezioni "senza mano" (una carta che
  il bot snobba, un'accoppiata), come `insegna.py --forte` e `--coppia`.
- **Copilota (partita su Steam)**: la tua IA gioca una partita che si svolge altrove, per
  esempio contro le IA del Terraforming Mars digitale. Tu fai da "occhi e mani": racconti
  cosa vedi, l'IA (MCTS con il modello del bot valore) ti consiglia le tue mosse e tu le
  fai nel gioco vero. Niente di "hackerato": il programma sa solo quello che gli scrivi.
  Vedi la sezione [Il copilota](#il-copilota-partita-su-steam).

Le carte sono disegnate con uno stile nostro, senza le illustrazioni ufficiali: cornice
verde (automatica), blu (attiva), rossa (evento), viola (preludio), grigia
(corporazione); costo in alto a sinistra, tag in alto a destra, requisiti, effetto e
punti vittoria in basso a destra.

## Anatomia dei punti (tools/anatomia.py)

Da dove vengono i punti di chi vince? Gioca partite tra i bot più forti e divide i
punti di ogni giocatore per fonte (TR, foreste, città, carte, traguardi,
riconoscimenti); poi raggruppa i giocatori per tag giocati e fonti dei punti
(k-means) e dice quanto vince ogni gruppo: i "tipi di partita" (scienza, Giove,
piante + animali...) li trova dai dati.

```bash
python tools/anatomia.py 2000 --giocatori 5 --processi 4     # con il bot valore campione
python tools/anatomia.py 2000 --giocatori 4 --bot regole     # più veloce
```

Primo risultato (400 partite a 5, bot valore campione, 7,4 generazioni): vincitori e
perdenti hanno lo **stesso TR** (29,7 contro 29,9). Chi vince si distingue per le
**città** (+3,1 punti), i **traguardi** (+3,1) e i **riconoscimenti** (+2,9). Le
**carte** danno pochissimo a tutti (4-5 punti): i bot non costruiscono quasi mai un
motore di punti sulle carte (animali, Giove, scienza), e le partite corte (si
terraforma in fretta) lo rendono ancora meno conveniente.

## Il bot a piani (tm_sim/plans.py)

Idea di Marco: un giocatore forte sceglie un PIANO adatto alla mano, e i piani forti
sono coppie di temi (Giove + spazio, piante + città...). I temi e le carte chiave (★),
utili (✓) e fuori tema (✕), e le coppie buone e molto forti, sono in `tm_sim/temi.json`.

Il bot a piani (sopra il bot a regole, con tutte le correzioni): sceglie la coppia di
temi che la mano sostiene di più (rispetto a carte prese a caso, così i temi grandi e
piccoli partono alla pari), con un po' di caso tra coppie quasi pari; la ricontrolla a
ogni generazione ma la cambia solo se un'altra è chiaramente meglio; dà più valore
alle carte del piano (di più se ne ha già giocate altre dello stesso tema) e sceglie la
corporazione guardando quanto la mano sostiene il suo tema (Point Luna con tante
carte Terra).

```bash
python tools/ab_test.py 2000 --giocatori 5 --processi 4 --a-bot piani --a card_power=ultime random_corporation=False plan_strength=0.5 --b card_power=ultime random_corporation=False
python tools/anatomia.py 3000 --giocatori 5 --bot piani --processi 4   # quanto vince ogni piano
```

**Imparare dentro i piani** (`learn_piani.py`): partite tra bot a piani; la regressione
di learn.py riceve due colonne nuove, "carta|tema" (quanto rende una carta giocata DENTRO
un piano con quel tema, partendo dalle tue ★ = 1,5 PV e ✓ = 0,5 PV) e "tema" (quanto
vale seguire quel tema, a parità di carte). Le correzioni normali restano quelle di
learn.py. Il bot a piani usa i valori imparati con `plan_power=ultime`.

```bash
python learn_piani.py --giocatori 5 --round 3 --partite 20000 --processi 4
python tools/ab_test.py 2000 --giocatori 5 --processi 4 --a-bot piani --a card_power=ultime plan_power=ultime plan_strength=1.0 random_corporation=False --b card_power=ultime random_corporation=False
```

**Ritmo** (`tempo=1.0`, `learn_piani.py --ritmo 1`): con un piano "motore" (senza
terraformazione) i progetti standard asteroide e acquifero valgono 1 PV in meno fino
alla generazione 5: non accelerano una partita che a loro conviene lunga.

**Il piano segue anche ciò che hai costruito**: produzione di acciaio sostiene "edifici",
di titanio "spazio" (e un po' "Giove"), di calore ed energia "calore", di piante "piante";
ogni tua città sostiene "città". Così, se il draft ti porta tanti edifici e produci
acciaio, il piano gira verso gli edifici.

**Rallentare se sei indietro** (`pace=0.5`): alzare i parametri globali avvicina la fine
della partita. Chi è indietro (punti + reddito futuro, rispetto al migliore degli altri)
dà fino a 0,5 PV in meno a ogni passo di temperatura, ossigeno e oceani; chi è avanti
fino a 0,5 PV in più (accelera). Dalla generazione 3. Misurato contro bot a piani senza:
neutro in punti (0,00 ± 0,14), un po' più di vittorie (20,6% e 21,1% con 1,0: non ancora
dimostrato).


Primi numeri (5 giocatori): con forza 0,5 il bot a piani è alla pari con il bot a regole
(+0,15 ± 0,17 punti), con forza 1 un po' più debole (−0,21 ± 0,21). Tra i piani scelti,
quelli con le **città** vincono di più (città + spazio, piante + città, terra + città,
scienza + città), quelli di **terraformazione** di meno.

## Il copilota (partita su Steam)

Dal menù di `gioca.py`: **Copilota (partita su Steam)**.

1. Su Steam imposta **Era delle Corporazioni + Prelude + draft, mappa Tharsis**, nessun'altra
   espansione (sono le regole del simulatore).
2. Nel copilota scrivi i giocatori **in ordine di turno** (dal primo della generazione 1),
   con il colore che hanno su Steam, e segna quale sei tu. Scegli quanto pensa l'IA:
   Veloce (120 simulazioni), Forte (400), Massima (1000); anche Massima risponde in pochi
   secondi.
3. **Le tue carte**: quando le vedi (corporazioni, preludi e 10 carte iniziali, i pacchetti
   del draft, le carte che peschi) il copilota te le chiede: scrivi qualche lettera, a
   destra compaiono le carte, clic su quella giusta (o Invio per la prima).
4. **Il tuo turno**: in alto a sinistra il riquadro **L'IA CONSIGLIA** (per una tessera,
   la casella è cerchiata sulla mappa; per gli acquisti, le carte sono già selezionate).
   Fai la mossa su Steam e premi **✓ Fatto su Steam**. Puoi anche fare un'altra mossa
   (sotto, come nella partita normale).
5. **Gli avversari**: il copilota chiede solo ciò che si vede. All'inizio: corporazione
   scelta e carte comprate; nella ricerca: quante carte comprano; poi le loro mosse
   (pulsanti per passare, progetti standard, conversioni, azioni delle carte blu,
   traguardi e riconoscimenti; una **carta giocata** la cerchi per nome; una **tessera**
   la metti cliccando la mappa; chi attaccano, quale preludio giocano, quante carte
   vendono...). Le scelte **segrete** (draft, preludi tenuti, carte tenute tra quelle
   guardate) le fa il simulatore da solo: non le conosci e non contano finché quelle carte
   non vengono giocate.
6. **↶ Annulla** toglie l'ultimo passo; **Correggi i numeri** sistema risorse,
   produzioni, TR, risorse sulle carte, temperatura e ossigeno se qualcosa non coincide
   con Steam. La partita si salva da sola a ogni passo in `risultati/copilota/` e si
   riprende dal menù del copilota.

Come funziona dentro (`tm_sim/copilot.py`): il simulatore tiene una copia della partita
vera. Le carte che non conosci (mazzo, mani degli avversari) sono carte "finte" prese a
caso; quando una carta si rivela (la vedi tu, o un avversario la gioca) prende il posto
di una finta. Quando pensa, l'MCTS rimescola comunque tutto ciò che non puoi vedere:
non sbircia mai. Tutto è una lista di eventi rigiocabile dallo stesso seed, quindi
"annulla" e "riprendi" sono esatti.

Verificato (`tests/test_copilot.py`): una partita "vera" giocata dai bot, raccontata al
copilota solo con ciò che si vede al tavolo, coincide con la copia **mossa per mossa**
(risorse, produzioni, TR, carte giocate, mappa, punti finali): 60 partite su 60. E
quattro partite intere giocate attraverso la finestra, facendo nella partita vera le
mosse consigliate: tutte valide.

Search For Life gira la prima carta del mazzo: il copilota ti chiede se aveva un tag
microbo. Mars University (scarta una carta per pescarne una) per gli avversari è una
scelta sola: quale carta scartano non si sa.

## Uso

```bash
python gioca.py                      # la versione con le finestre (vedi sopra)
python simulate.py 1000 5            # 1000 partite tra 5 bot a regole, con statistiche
python simulate.py 1000 2 standard   # varianti: principiante, standard, prelude
python simulate.py 10000 --processi 4   # quanti core usare (predefinito: tutti meno 2)
python simulate.py 1000 3 --senza-draft   # il draft è predefinito ovunque: così lo togli
python simulate.py --help            # tutte le opzioni (tipo di bot, scelta corporazioni...)
python learn.py --round 5 --partite 3000   # potenza delle carte, imparata a round
python insegna.py                    # insegna al bot le accoppiate forti (20 mani iniziali)
python learn.py --mani-forzate --da-zero --giocatori 5 --round 1 --partite 50000   # mani forzate
python mani_campione.py              # quanto è forte davvero la mano di chi vince (20 giri)
python valore.py --giocatori 5 --cicli 5 --partite 5000   # il bot che impara le situazioni
python tools/ab_test.py 2000 --a potential_patience=1.2   # test A/B: una modifica aiuta?
```

## Le statistiche

`simulate.py` stampa, alla fine, le classifiche di corporazioni, preludi e carte
progetto e salva i dati completi nella cartella `risultati/`:

- `carte.csv`, `preludi.csv`, `corporazioni.csv`: una riga per elemento, con
  quante volte è stato offerto, comprato e giocato, la % di vittorie di chi l'ha
  giocato, il **vantaggio** (rispetto alla % attesa), il **margine** di errore,
  la generazione media e la % di vittorie di chi l'ha comprato senza giocarlo;
- `giocatori.csv`: i dati grezzi, una riga per giocatore per partita.

Sono **correlazioni**: una carta giocata soprattutto da chi è già in vantaggio
sembra più forte di quanto è. Il confronto con "comprata ma non giocata" aiuta
a riconoscere questi casi.

Le partite si giocano **in parallelo** su tutti i core del processore tranne 2
(che restano liberi per usare il computer): con 8 core, 6 partite alla volta.
I risultati sono identici a quelli su un core solo, solo più veloci.

## La potenza delle carte (learn.py)

Le percentuali di vittoria di `simulate.py` sono correlazioni: una carta giocata
soprattutto da chi è già in vantaggio sembra forte anche se non lo è.
`learn.py` fa un passo in più:

1. **Regressione** (`tm_sim/card_power.py`): per ogni carta stima quanti punti
   vale *a parità di contesto* (le altre carte giocate, la corporazione, il posto).
   Il risultato è la **potenza**: "+3" = vale 3 punti più di una carta media.
2. **Round che si parlano**: dopo ogni round confronta i punti che il bot si
   aspettava da ogni carta con quelli ottenuti davvero. Le **correzioni** passano
   ai bot del round dopo, che sopravvalutano e sottovalutano meno le carte.
3. **Verifica**: dopo ogni round, un test A/B a specchio misura se il bot con le
   correzioni batte quello di base.

I risultati di ogni round sono in `risultati/apprendimento/G_giocatori/round_N/`
(`potenza_carte.csv` e `correzioni.json`).

**Il bot continua a imparare.** Ogni volta che lanci `learn.py` riparte da dove era
arrivato per quel numero di giocatori (la prima volta, dalle correzioni in `dati/`),
e i round continuano la numerazione. Ciò che sapeva fa da punto di partenza: le carte
viste poche volte nelle partite nuove tengono la stima di prima. `--da-zero`
ricomincia dal bot di base. A un numero di giocatori mai provato parte dalle
correzioni del numero più vicino.

**Gli altri programmi usano il bot istruito solo se glielo chiedi**, così il bot di
base resta un riferimento fisso per i confronti:

```bash
python simulate.py 1000 2 --correzioni ultime     # statistiche con il bot che ha imparato
python tools/ab_test.py 2000 --a card_power=ultime   # quanto è più forte del bot di base?
```

**Velocità.** Una partita di apprendimento dura circa 115 ms per core (prima ~200):
nelle simulazioni il motore non ricontrolla la legalità di mosse scelte dalla lista
delle mosse legali appena calcolata (`apply(..., check=False)`); le ipotesi "e se
comprassi queste carte?" copiano la partita senza la mappa; i tag in gioco si
ricontano solo quando entra in gioco una carta nuova. Le ottimizzazioni non cambiano
nessuna decisione: 40 partite di controllo danno risultati identici prima e dopo.
La regressione di fine round pesa poco (circa 20 secondi con 100.000 partite).

**Esplorazione (`--esplorazione`).** Con il campionamento di Thompson, in ogni partita
di allenamento il bot aggiunge a ogni correzione un "dubbio" casuale grande quanto la
sua incertezza, così prova anche le carte che conosce poco. Misurato (3 round da 2000
partite da zero, poi 4000 partite a specchio contro lo stesso allenamento senza
esplorazione): le carte meno viste ricevono il 30% di dati in più, ma il bot non
diventa più forte (esplorazione 1: −1,00 ± 0,41 punti; 0,3: −0,18 ± 0,41). Una carta
comprata "per curiosità" spesso si gioca nel momento sbagliato, e la regressione la
scambia per debole. Per questo è spenta di default (0).

**Fasi della partita.** La stessa carta può valere molto giocata presto e poco alla
fine (Arctic Algae), o il contrario (le carte che danno punti per tag). Per questo ogni
carta ha il suo valore generale più uno **scostamento per ogni fase**, secondo la
generazione in cui viene giocata:

| Fase | inizio | presto | metà | fine |
|---|---|---|---|---|
| Generazioni | 1 | 2-3 | 4-5 | 6 e oltre |
| Carte giocate (5 giocatori) | 24% | 23% | 24% | 29% |

Le fasi hanno più o meno lo stesso numero di carte giocate: con 5 giocatori i bot
finiscono in media in **6,9 generazioni** (il 59% delle partite ne dura 7; misurato su
300 partite con le correzioni). Gli scostamenti sono più prudenti del valore generale:
con pochi dati restano vicini a zero, e la carta vale il suo valore generale. Il bot
usa lo scostamento della fase in cui si trova quando gioca o compra una carta. A fine
round `learn.py` mostra le carte che cambiano di più tra inizio e fine, e salva la
classifica per fase in `potenza_carte_per_fase.csv` (copia comoda in
`risultati/potenza_carte_per_fase_G_giocatori.csv`): per ogni carta la potenza
generale e quella in ognuna delle 4 fasi, con il margine di errore.
Per misurare quanto aiutano: `python tools/ab_test.py 1000 --giocatori 5 --a card_power=ultime
--b card_power=ultime phase_weight=0` (B usa le stesse correzioni ma ignora le fasi).

"ultime" = le correzioni più recenti per quel numero di giocatori (o del più vicino).
Il draft è predefinito: l'apprendimento con il draft si salva in
`risultati/apprendimento/draft/`, quello senza (`--senza-draft`) in `risultati/apprendimento/`.
Con `--potenziale 0.4` i bot giocano 60/40 (valore effettivo/potenziale) e l'apprendimento,
salvato in `risultati/apprendimento/potenziale_0.4/`, impara carta per carta quanto di quel
potenziale si realizza davvero. Il file di correzioni ricorda il peso con cui è stato
imparato, e il bot che lo carica usa lo stesso peso.

### Risultati a mani forzate (5 giocatori, 50.000 partite) — i più recenti

`learn.py --mani-forzate --da-zero --giocatori 5 --round 1 --partite 50000`, bot a regole
di base, bonus mano iniziale 10 M€, con draft. Registro completo in
[`dati/mani_forzate/draft/apprendimento_5_giocatori.txt`](dati/mani_forzate/draft/apprendimento_5_giocatori.txt);
classifica completa delle mani iniziali in
[`dati/mani_forzate/draft/classifica_mani_iniziali_5_giocatori.csv`](dati/mani_forzate/draft/classifica_mani_iniziali_5_giocatori.csv).

**Il bot con le correzioni imparate batte il bot di base**: vittorie 28,7% ± 2,3 (atteso
20%), +1,86 ± 0,36 punti (1500 partite a specchio). Sono le correzioni predefinite
("ultime") a 5 giocatori: `dati/mani_forzate/draft/correzioni_5_giocatori.json`.

Quanto vale ricevere un elemento nella mano iniziale, rispetto alla media del suo tipo
(punti vittoria; margine al 95%: corporazioni ±0,56, preludi ±0,39, carte ±0,18):

| Corporazioni migliori | | Corporazioni peggiori | |
|---|---|---|---|
| Tharsis Republic | +2,89 | United Nations Mars Initiative | −2,79 |
| Saturn Systems | +2,46 | Robinson Industries | −2,02 |
| Cheung Shing MARS | +2,02 | Mining Guild | −1,73 |
| EcoLine | +1,57 | Point Luna | −1,59 |

| Preludi migliori | | Preludi peggiori | |
|---|---|---|---|
| UNMI Contractor | +1,59 | Ecology Experts | −1,68 |
| Experimental Forest | +1,33 | Research Network | −1,35 |
| Mining Operations | +1,22 | Society Support | −1,32 |

| Carte migliori nella mano iniziale | | Carte peggiori | |
|---|---|---|---|
| Kelp Farming | +1,73 | Aquifer Pumping | −2,46 |
| Research Outpost | +1,63 | Steelworks | −2,10 |
| Protected Valley | +1,57 | Ore Processor | −2,06 |
| Mining Rights | +1,33 | Underground Detonations | −1,91 |
| Nuclear Zone | +1,28 | Ironworks | −1,83 |

PhoboLog (−1,07) parte con 23 M€ e a mani forzate compra solo 7 carte: è svantaggiata
dal metodo stesso. In fondo alla classifica delle carte ci sono quasi solo carte blu
che trasformano energia in altro: ricevute all'inizio rendono poco.

### Risultati con il draft (2 giocatori, variante Prelude)

> Questi risultati (e le correzioni in `dati/draft/`) sono stati calcolati prima che
> l'acquisto delle carte diventasse "tutte insieme". Restano come riferimento.

5 round da 3000 partite, partendo dalle correzioni senza draft. Registro completo in
[`dati/draft/apprendimento_2_giocatori.txt`](dati/draft/apprendimento_2_giocatori.txt),
classifica in [`dati/draft/potenza_carte_2_giocatori.csv`](dati/draft/potenza_carte_2_giocatori.csv).

| Round | Bot con le correzioni contro bot di base |
|---|---|
| 1 | +10,52 ± 0,99 punti a partita (vince il 74,6%) |
| 2 | +10,93 ± 1,01 |
| 3 | +11,91 ± 0,90 (77,0%) |
| 4 | +11,33 ± 0,91 |
| 5 | +10,92 ± 1,01 |

Con il draft saper valutare le carte conta il doppio: prendi la migliore e la togli
all'avversario. Lo stesso apprendimento con `--potenziale 0.4` (60/40) arriva a
+9,00 ± 1,01 contro il bot di base, ma contro il bot che ha imparato senza potenziale
perde: −1,46 ± 0,47 punti a partita (3000 partite a specchio). File in `dati/potenziale_0.4/draft/`.

### Primi risultati senza draft (2 giocatori, variante Prelude)

5 round da 3000 partite (`python learn.py --round 5 --partite 3000 --verifica 500`).
Il registro completo è in [`dati/apprendimento_2_giocatori.txt`](dati/apprendimento_2_giocatori.txt).

| Round | Bot con le correzioni contro bot di base |
|---|---|
| 1 | +0,99 ± 0,83 punti a partita |
| 2 | +3,00 ± 0,91 |
| 3 | +4,26 ± 0,86 |
| 4 | +4,13 ± 0,89 |
| 5 | +5,58 ± 0,88 (vince il 64,5% delle partite) |

Le correzioni imparate a 2 giocatori (senza draft) funzionano anche a 3: +3,92 ± 0,46 punti,
48,6% di vittorie (la parte "giusta" sarebbe il 33,3%).

La classifica completa di carte, preludi e corporazioni è in
[`dati/potenza_carte_2_giocatori.csv`](dati/potenza_carte_2_giocatori.csv), le
correzioni in [`dati/correzioni_2_giocatori.json`](dati/correzioni_2_giocatori.json):

```python
from tm_sim.bots import RuleBot
bot = RuleBot(card_power="dati/correzioni_2_giocatori.json")
```

## Valore effettivo e potenziale delle carte

Ogni carta ha due stime: il **valore effettivo** (ipotesi realistiche) e il
**potenziale**, cioè quanto può dare se ci costruisci intorno (più carte giocate dopo
uno sconto, azioni blu usate ogni generazione, più tag in arrivo, un buon bersaglio
per gli animali). Con `RuleBot(potential_weight=0.4)` il bot usa 60% valore effettivo
+ 40% potenziale; da riga di comando: `tools/ab_test.py --a potential_weight=0.4`.

Misurato contro il bot con solo il valore effettivo (3000 partite a specchio ciascuno):

| Valore effettivo / potenziale | Scarto di punti a partita |
|---|---|
| 80 / 20 | −1,81 ± 0,42 |
| 60 / 40 | −3,49 ± 0,48 |
| 40 / 60 | −4,11 ± 0,47 |

Per ora il potenziale peggiora il bot: le carte "motore" il bot le sopravvaluta già
(lo conferma `learn.py`), e dar loro più peso gliele fa comprare senza saperle
sfruttare. Per questo il peso predefinito è 0, e l'opzione resta disponibile.

## I test A/B (tools/ab_test.py)

Per sapere se una modifica rende il bot più forte: due versioni del bot (A e B)
giocano partite **a specchio** (la stessa distribuzione di carte giocata con A in
ogni posto, così la fortuna si annulla), e si misura lo **scarto di punti** con il
suo margine di errore. Le opzioni dei bot si danno da riga di comando, per esempio
`--a sell_patents=False`.

## Tornare alle partite normali (dopo le mani forzate)

Le correzioni imparate a mani forzate si usano anche nelle partite normali (la verifica
di `learn.py` e i test A/B si giocano sempre con partite normali). Per continuare a
imparare **senza** mani forzate:

```bash
python learn.py --giocatori 5 --round 1 --partite 20000 --processi 4                  # partite normali
python learn.py --giocatori 5 --round 1 --partite 20000 --processi 4 --minimo-carte 3 # almeno 3 carte all'inizio
python valore.py --giocatori 5 --cicli 3 --processi 4 --minimo-carte 3
```

- `learn.py` senza `--mani-forzate` riparte dalle correzioni **più recenti**, anche se
  imparate a mani forzate (non da vecchi apprendimenti normali), e numera i round dopo
  quelli già presenti nella cartella: niente viene sovrascritto.
- "ultime" (in `ab_test.py`, `valore.py`, `simulate.py`...) è il file di correzioni salvato
  **per ultimo**, a mani forzate o in partite normali.
- `--minimo-carte N`: all'inizio ognuno deve comprare almeno N delle 10 carte (se i soldi
  bastano); il bot tiene le migliori. Dopo l'inizio, acquisti liberi. Serve a non far
  sparire dai dati le carte che il bot non comprerebbe mai.
- Le accoppiate delle lezioni ancora da verificare vengono messe nel 30% delle mani
  (`--prova-coppie 0.3`); con `--prova-coppie 0` le partite sono del tutto normali.

## Mani forzate e mani campione

Nella modalità **mani forzate** ognuno riceve a caso 1 corporazione, 2 preludi e 10
carte, senza scelta, e deve comprare tutte le carte (PhoboLog, che parte con 23 M€,
al massimo 7). Il bot è fortemente spinto a giocare tutta la mano iniziale: un bonus
di 10 M€ per ogni carta della mano che gioca (`--bonus-mano`), e niente vendita delle
carte della mano finché si possono ancora giocare. Con il bonus gioca il 79% delle
carte iniziali (62% senza); il resto sono carte i cui requisiti non arrivano in tempo.
Dopo l'inizio, draft e acquisti restano liberi.

Perché serve: nelle partite normali il bot compra solo le carte che crede buone, e la
classifica ne risente. Con le mani forzate ogni carta arriva in mano **a caso**: il
confronto tra carte, preludi e corporazioni è alla pari.

**La simulazione lunga** (sul tuo PC):

```bash
python learn.py --mani-forzate --da-zero --giocatori 5 --round 1 --partite 50000
python learn.py --mani-forzate --giocatori 5 --round 2 --partite 20000   # continua
```

Dalle stesse partite escono due cose, salvate in
`risultati/apprendimento/mani_forzate/draft/5_giocatori/round_N/`:

1. **la classifica delle mani iniziali** (`mano_iniziale/potenza_carte.csv`): quanti
   punti vale *ricevere all'inizio* una corporazione, un preludio o una carta, rispetto
   alla media. È stampata alla fine;
2. **le correzioni per il bot** (`correzioni.json`), imparate come sempre sulle carte
   *giocate*, con la stima del bot al momento di giocarle.

Le correzioni NON si imparano dalla mano iniziale: misurato a 5 giocatori, così il bot
peggiora (−6,35 ± 0,66 punti con 3000 partite; −1,54 ± 0,37 anche ridotte a un quarto).
Con le mani forzate tutti iniziano senza soldi, e le carte care (Soletta,
Underground Detonations...) sembrano pessime: in una partita normale non lo sono.
Imparate sulle carte giocate, invece, il bot migliora: +1,81 ± 0,50 punti, 29% di
vittorie contro il 20% atteso (3000 partite, poi 750 partite a specchio).

Dopo questo apprendimento, "ultime" (in `simulate.py --correzioni ultime`, `tools/ab_test.py --a card_power=ultime`) usa queste correzioni.

**Le mani campione** (`mani_campione.py`): quanto era forte davvero la mano di chi ha
vinto? A ogni giro si gioca una partita nuova a mani forzate (5 giocatori); la mano di
chi vince viene rigiocata 500 volte (a turno in ogni posto) contro 4 mani avversarie
sempre diverse. Risultato: % di vittorie (una mano media vince il 20%), punti sopra la
media del tavolo, posizione media. Dopo 20 giri, la classifica delle mani campione e
quanto della vittoria era merito della mano e quanto fortuna.

```bash
python mani_campione.py                        # 20 giri x 500 partite (~10.000 partite)
python mani_campione.py --giri 5 --partite 100 # prova veloce
python mani_campione.py --correzioni ultime    # con il bot che ha imparato
```

I risultati sono in `risultati/mani_campione/<data_ora>/` (`mani.csv` e `mani.json`).

## Le tue lezioni: accoppiate forti (insegna.py)

Le simulazioni imparano bene quanto vale ogni carta *da sola*; le combinazioni
sono più difficili da scoprire, perché una coppia precisa capita raramente nella
stessa mano. Qui entra in gioco l'esperienza di un giocatore umano:

```bash
python insegna.py              # 20 mani iniziali: scegli corporazione, preludi e carte
python insegna.py --elenco     # le lezioni salvate e le accoppiate da verificare
python insegna.py --forte "Earth Catapult"                   # senza mano: carta fortissima
python insegna.py --coppia "Earth Catapult + Point Luna"      # senza mano: accoppiata
python learn.py                # mette alla prova le tue accoppiate
```

Per ogni mano vedi 2 corporazioni (C1, C2), 4 preludi (P1-P4) e 10 carte, scegli
cosa faresti, vedi cosa avrebbe fatto il bot e indichi le **accoppiate** che ti
hanno guidato (per esempio `C1+3 3+7 P2+5`) e, sulla stessa riga, gli elementi che
reputi **fortissimi da soli**, anche senza sinergie (per esempio `4`, `C2`, `P1`).
Esempio completo: `C1+3 3+7 4 P1`. Se non indichi niente, il programma deduce alcune
accoppiate: le carte che compri tu e il bot no, insieme alla tua corporazione.
Le lezioni si salvano in `risultati/insegnamenti.json` dopo ogni mano.

`learn.py` tratta ogni accoppiata come un'**ipotesi da verificare**:

1. il bot parte fidandosi di te (bonus iniziale di 3 PV, 1,5 per quelle dedotte),
   così compra e gioca davvero l'accoppiata;
2. nel 30% dei casi (`--prova-coppie`) un giocatore riceve apposta un'accoppiata
   nella mano iniziale: senza questo aiuto capiterebbe troppo di rado;
3. la regressione misura la **sinergia**: quanti punti in più fanno le due metà
   giocate insieme, oltre a quanto vale ciascuna da sola. Con pochi dati il bonus
   resta vicino alla tua fiducia, con tanti dati decidono le partite.

**Quanto pesano le tue lezioni.** Al primo round di `learn.py` dopo una lezione nuova,
la tua indicazione pesa **quanto i dati** di quel round su quell'elemento (50 e 50); nei
round successivi il suo peso resta fisso mentre i dati crescono, quindi conta sempre
meno (circa 50% → 37% → 30% → 25%): se le partite ti danno ragione la correzione resta
dalla tua parte, altrimenti il bot impara altro. Oltre alle accoppiate contano anche le
tue **scelte**: ciò che hai preso tu e il bot no (carte, preludi, corporazione) riceve
una spinta di +1,5 PV, ciò che ha preso il bot e tu no −1,5 PV (sommando più lezioni, al
massimo ±4). Un elemento indicato come **fortissimo da solo** riceve +3 PV a lezione
(fino a +6 se lo indichi in più lezioni), con lo stesso peso che poi cala: se i dati non
ti danno ragione, la correzione torna dove dicono le partite. Le lezioni spostano solo le **correzioni** del bot:
la potenza e la sinergia misurate nelle classifiche, e i loro margini, vengono solo
dalle partite (così una lezione non fa sembrare più sicuro un verdetto). Un elemento "fortissimo" parte almeno da
zero più la spinta, anche se il bot l'aveva bocciato: altrimenti non lo giocherebbe mai e
non scoprirebbe mai di sbagliare (Earth Catapult: −4,8 PV di correzione, giocata 4 volte
in 30.000 partite normali). La lezione pesa almeno quanto il doppio di ciò che il bot
sapeva prima, anche su una carta che non si gioca quasi mai; e le carte mai giocate in un
round tengono la correzione di prima (o quella della lezione) invece di tornare a zero. Ogni lezione conta così una volta sola: le lezioni già usate sono elencate
in `lezioni_usate` nel file delle correzioni, e il loro effetto resta nelle correzioni.

Dopo ogni round una tabella dice, per ogni accoppiata, quante volte è stata
giocata insieme, la sinergia misurata con il suo margine e il verdetto:
CONFERMATA, SMENTITA o da verificare. Il bot usa il bonus imparato quando valuta
le carte: per intero se l'altra metà è già giocata (o è la tua corporazione o
un tuo preludio), per metà se è solo in mano o tra le carte che sta comprando.

## L'acquisto delle carte: tutte insieme

Come al tavolo, le carte pescate (10 a inizio partita, 4 a ogni generazione dopo
il draft) si guardano **tutte insieme** e si decide in un colpo solo quali
comprare: per il motore è un'unica mossa, "compra queste carte", scelta tra tutti
i gruppi che ci si può permettere (fino a 1024 con 10 carte). Dal terminale
scrivi i numeri delle carte che vuoi, per esempio `2 5 7`; prima di scegliere la
corporazione vedi già preludi e carte.

Il bot a regole sceglie il gruppo così: valuta ogni carta come se in mano ci
fossero anche le altre (Fish vale di più insieme a Large Convoy), le ordina e
tiene le migliori finché convengono, tenendo conto dei soldi e della mano già
piena, poi ricalcola con il gruppo scelto finché la scelta è stabile. Se i soldi
non bastano restano fuori le peggiori, non le ultime arrivate. Nel draft ogni
carta si valuta insieme a quelle già scelte nei giri precedenti.

Opzioni di RuleBot per i test A/B: `joint_buying=False` (il vecchio metodo, una
carta alla volta) e `setup_package=True` (scegliere la corporazione pensando
anche a preludi e carte: per ora non aiuta, −0,23 ± 0,37 punti, quindi è spenta).

**Dopo questa modifica conviene ri-allenare** il bot (`learn.py --da-zero`, vedi
sotto): le correzioni in `dati/` sono state imparate con il vecchio acquisto.

## Il bot che impara le situazioni (valore.py)

Le correzioni di `learn.py` danno a ogni carta un valore fisso. Ma una carta debole in
media può essere ottima in una certa situazione. Qui il bot impara il valore delle
**situazioni** (una *funzione di valore*):

1. durante le partite si scattano "fotografie" della partita in momenti a caso della
   fase azioni, dal punto di vista di ogni giocatore (150 numeri: pianeta, punti, TR,
   risorse, produzioni, tag, carte in mano, avversari, corporazione, carte blu in gioco;
   qualità della mano; vedi `tm_sim/features.py`), e alla fine si registra il risultato (punti meno la media
   degli avversari);
2. un modello di **gradient boosting** (`HistGradientBoostingRegressor` di scikit-learn:
   tanti piccoli alberi "se... allora...", ognuno corregge gli errori dei precedenti)
   impara a prevedere il risultato dalla fotografia;
3. il bot **valore** prova le 6 mosse migliori secondo le regole su una copia della
   partita e sceglie quella che porta alla situazione con la previsione più alta, più
   metà del giudizio delle regole (`rule_weight`, che fa da paracadute finché il
   modello è impreciso).

**La qualità della mano.** La fotografia contiene anche 9 numeri su ciò che il bot ha
imparato con `learn.py` (`features.quality`): quanto valgono adesso le carte in mano
(stima delle regole + correzione + scostamento della fase, in PV: in totale e le 3
migliori), quante sono buone, quante si possono giocare subito, quante non si
potranno giocare mai, quanto rendono in più del previsto le carte già giocate (mie e
dell'avversario migliore) e le accoppiate confermate completate. I modelli addestrati
con la fotografia vecchia funzionano ancora: ricevono solo i numeri che conoscevano.
Con `--campione` un modello vecchio può restare campione e sfidare i modelli nuovi;
le fotografie vecchie dei cicli passati non si mescolano a quelle nuove.
Prima misura (3000 partite dei bot a regole, stesso addestramento con e senza questi 9
numeri): R² uguale (0,436 contro 0,436; a inizio partita 0,159 contro 0,158) e, faccia
a faccia, +0,18 ± 0,33 punti per il modello con la fotografia nuova: nessun vantaggio
dimostrato. La sfida al campione dei cicli di `valore.py` dirà se con più dati serve.

`valore.py` ripete il ciclo: partite → modello → bot valore → nuove partite giocate
anche dal bot valore. Il modello si addestra solo sugli ultimi cicli (`--finestra`,
predefinito 2), così segue il bot che migliora invece di restare legato ai dati vecchi.

**Campione contro sfidante** (come AlphaZero): a fine ciclo il modello nuovo gioca
contro il campione, il migliore finora (`--sfida` distribuzioni a specchio, predefinito
100), e prende il suo posto solo se lo batte. Il campione gioca la raccolta del ciclo
dopo ed è il modello "ultimo" usato da `ab_test.py` e dal copilota: un ciclo andato male non
rovina niente. Con `--campione <file>` scegli tu il modello da cui ripartire.

```bash
python valore.py --giocatori 5 --cicli 5 --partite 5000 --processi 3
python valore.py --giocatori 5 --cicli 3 --campione risultati/valore/draft/5_giocatori/ciclo_3/modello.pkl
python tools/ab_test.py 200 --giocatori 5 --a-bot valore --a model=ultimo card_power=ultime --b card_power=ultime
```

Prime misure (5 giocatori, modello addestrato su 3000 partite, 300 partite a specchio
contro il bot a regole con le correzioni a mani forzate):

| Bot valore | Scarto di punti |
|---|---|
| solo il modello | −0,24 ± 0,53 |
| **modello + ½ regole** (predefinito) | **+1,08 ± 0,66** |
| modello + regole intere | +0,94 ± 0,60 |

Primo allenamento completo (5 cicli da 5000 partite a 5 giocatori, 3 core, prima della
sfida al campione; verifica di ogni ciclo con 750 partite a specchio contro il bot a
regole con le correzioni a mani forzate):

| Ciclo | Vittorie (atteso 20%) | Scarto di punti |
|---|---|---|
| 1 (dati dei bot a regole) | 25,3% ± 3,1 | +1,13 ± 0,43 |
| 2 | 28,2% ± 3,1 | +1,89 ± 0,41 |
| **3** | **30,1% ± 3,2** | **+2,35 ± 0,39** |
| 4 | 28,8% ± 2,8 | +2,08 ± 0,41 |
| 5 | 23,6% ± 2,9 | +1,46 ± 0,38 |

Il bot valore batte il bot a regole in tutti i cicli, e migliora passando dalle partite
dei bot a regole alle sue (cicli 1-3). Dopo il terzo ciclo cala un po': imparando dalle
proprie partite, a volte il bot "si insegue la coda". Per questo ora c'è la sfida al
campione. Un ciclo da 5000 partite dura circa 26 minuti con 3 core (il primo, giocato
dai bot a regole, 10).

Il modello spiega circa il 45% delle differenze tra i risultati finali: il 18% a
inizio partita, l'80% verso la fine (R² su partite mai viste). Guarda soprattutto il
distacco di punti dagli avversari, la generazione, le produzioni di piante, acciaio e
titanio, il TR e alcune carte blu (Arctic Algae in testa).

Tempi: una partita a 5 con un bot valore dura circa 0,5 secondi per core, con cinque
circa 1,3. Le previsioni usano un valutatore degli alberi scritto con numpy
(`FastForest`), con le stesse previsioni di scikit-learn ma 4 volte più veloce. Un ciclo
da 5000 partite con 3 core dura circa mezz'ora. I risultati sono in
`risultati/valore/draft/5_giocatori/ciclo_N/` (fotografie, modello, resoconto).

### Il passo "alla AlphaZero": obiettivo TD(λ) con il campione (`--td`)

Il ciclo di `valore.py` è già quello di AlphaGo Zero in piccolo: il bot gioca contro
sé stesso, impara un modello di valore, e il nuovo modello diventa campione solo se
batte il vecchio. Il limite è il **rumore**: ogni fotografia impara dal risultato
finale, e a inizio partita tra la fotografia e la fine ci sono 6 generazioni di
pescate a caso (R² a inizio partita circa 0,3).

Con `--td λ` ogni fotografia impara invece un misto tra la **previsione del campione
alla fotografia successiva dello stesso giocatore** e il risultato vero, come fanno
MuZero e gli algoritmi TD:

    G(t) = (1 − λ) · V(t+1) + λ · G(t+1),     G(ultima fotografia) = risultato finale

- λ = 1 è il metodo di prima (solo il risultato finale); λ = 0 è solo la previsione
  del momento dopo. Più λ è basso, meno caso e più fiducia nel campione.
- Le previsioni si rifanno a ogni ciclo con il campione **più recente**, anche sui dati
  dei cicli precedenti della finestra ("reanalyse" di MuZero).
- Il voto (R² su partite mai viste) si dà sempre contro il risultato finale vero, così
  i due metodi si confrontano alla pari.
- Servono i dati nuovi: da questa versione `dati.npz` registra anche momento e posto
  di ogni fotografia; i cicli registrati prima usano il risultato finale.

Prima prova (4000 partite a 5 giocatori con il campione del ciclo 20 nel 60% dei posti,
correzioni del giro 6, almeno 3 carte all'inizio; stesse fotografie per tutti i modelli):

| Obiettivo | R² su partite mai viste | a inizio partita | verso la fine |
|---|---|---|---|
| risultato finale (prima) | 0,493 | 0,274 | 0,836 |
| TD λ = 0,85 | 0,500 | 0,288 | 0,840 |
| **TD λ = 0,7** | **0,501** | **0,289** | **0,840** |
| TD λ = 0,5 | 0,501 | 0,287 | 0,839 |

Faccia a faccia (300 distribuzioni a specchio, bot valore contro bot valore): il modello
TD λ = 0,7 batte quello addestrato sul risultato finale di **+0,29 ± 0,26 punti**
(dimostrato, di poco). Il guadagno è piccolo ma va nella direzione giusta, e a ogni ciclo
si somma: il campione migliore dà obiettivi migliori al ciclo dopo.

```bash
python valore.py --giocatori 5 --cicli 3 --processi 4 --minimo-carte 3 --td 0.7
```

## Il bot MCTS (tm_sim/mcts.py)

Il bot a regole sceglie la mossa che *sembra* migliore secondo le sue stime.
Il bot MCTS invece le **prova**: per ogni decisione importante della fase azioni
prende le 5 mosse migliori secondo il bot a regole e, per ognuna, gioca il
seguito fino alla fine della generazione in tante simulazioni veloci (30 in tutto).
Sceglie la mossa che in media lascia la posizione migliore: i suoi punti più
risorse, produzioni, TR e carte convertiti in punti, meno quelli dell'avversario
più forte.

Due accorgimenti lo rendono onesto e preciso:

- **niente trucchi**: prima di ogni simulazione rimescola tutto ciò che non può
  vedere (il mazzo e le mani degli avversari), quindi gioca "con carte plausibili";
- **confronto alla pari**: tutte le mosse candidate si provano sugli *stessi*
  rimescolamenti, come le partite a specchio dei test A/B.

Risultati (test A/B a specchio, 2 giocatori, Prelude, con draft):

| Confronto | Scarto di punti | Vittorie |
|---|---|---|
| MCTS contro il bot a regole di base (80 partite) | **+4.83 ± 2.65** | 58.8% |
| MCTS con le correzioni imparate contro il bot che ha imparato (320 partite) | **+2.1 ± 1.5** | 55.8% |

Per ogni simulazione la partita va copiata: la copia è scritta a mano
(`Game.clone`), copia solo ciò che può cambiare e condivide carte e forma della
mappa, ed è 7 volte più veloce della copia generica di Python. Una partita contro
MCTS dura così circa 9 secondi per core (prima ~20-30). Resta comunque molto più
lento del bot a regole, per questo si usa per giocare e per test A/B da poche centinaia di
partite, non per le statistiche da milioni di partite.

Con `--a smart=True` le simulazioni si distribuiscono secondo l'"intuito" del bot a
regole: più simulazioni alle mosse che stima forti, scarto progressivo di quelle
chiaramente peggiori, stop quando le rimaste sono praticamente uguali. Misurato
faccia a faccia contro la divisione in parti uguali: −0,58 ± 1,55 punti (nessun
vantaggio), quindi è spento di default. I risultati della tabella sono stati
misurati prima dell'acquisto "tutto insieme": vanno rifatti dopo il ri-allenamento.

### MCTS + funzione di valore

Con un modello di `valore.py` (`--a model=ultimo`) l'MCTS non ha più bisogno di
giocare fino alla fine della generazione per dare un giudizio: fa la mossa, lascia
rispondere gli avversari per un giro del tavolo (`depth`, predefinito = numero di
giocatori) e chiede al modello come finirà la partita. Se la partita finisce durante
la simulazione conta il risultato vero. Le previsioni di tutte le simulazioni di una
mossa si fanno insieme, in un colpo solo.

Rispetto al bot valore, che guarda solo la situazione subito dopo la mossa, l'MCTS
vede anche come rispondono gli avversari, e con quali carte potrebbero farlo (i
rimescolamenti). `rule_weight` aggiunge, come nel bot valore, una parte del giudizio
delle regole.

Prime misure (5 giocatori, modello di prova addestrato su 3000 partite, 30 simulazioni
per decisione, stesse distribuzioni per tutte le righe):

| Contro il bot a regole con le correzioni | Scarto di punti |
|---|---|
| bot valore | +0,97 ± 0,32 (200 distribuzioni) |
| MCTS + valore, giudizio subito dopo la mossa (`depth=0`) | +0,89 ± 0,43 (150) |
| **MCTS + valore, un giro del tavolo + ½ regole** (predefinito) | **+1,24 ± 0,43** (150) |

Faccia a faccia, MCTS + valore contro 4 bot valore con lo stesso modello (120
distribuzioni): **−0,09 ± 0,47**, cioè nessuna differenza dimostrata. Con questo modello
di prova vedere la risposta degli avversari non aggiunge abbastanza da pagare il costo:
una decisione dura circa 100 ms invece di 3 (una partita a specchio a 5, circa 30
secondi per core). Va rimisurato con il modello campione, più preciso.

```bash
python tools/ab_test.py 100 --giocatori 5 --processi 4 --a-bot mcts --a model=ultimo card_power=ultime --b-bot valore --b model=ultimo card_power=ultime
```

```bash
python tools/ab_test.py 200 --a-bot mcts                        # MCTS contro le regole
python tools/ab_test.py 200 --a-bot mcts --a card_power=ultime --b card_power=ultime
python tools/ab_test.py 100 --a-bot mcts --a simulations=60 candidates=6   # più "riflessivo"
python simulate.py 200 2 prelude mcts                           # statistiche giocate da MCTS
```

## Aggiornare le carte

I dati delle carte vengono estratti dal progetto open source
[terraforming-mars/terraforming-mars](https://github.com/terraforming-mars/terraforming-mars):

```bash
git clone --depth 1 https://github.com/terraforming-mars/terraforming-mars.git ../tm-source
python tools/import_cards.py ../tm-source
```

Lo script rigenera `tm_sim/card_data.py` e `tools/import_report.md`.

## Struttura

```
tm_sim/
  state.py       stato della partita: giocatori, risorse, pianeta
  actions.py     descrizione delle azioni possibili e loro categorie
  cards.py       com'è fatta una carta e quando si può giocare
  card_data.py   le carte importate (file generato, non modificare)
  card_list.py   il mazzo usato dal motore
  corporations.py le corporazioni e i loro poteri
  card_effects.py gli effetti a scatto delle carte blu e due azioni speciali
  milestones.py  traguardi e riconoscimenti
  board.py       la mappa: caselle esagonali, bonus, regole di piazzamento
  game.py        il motore: fasi, turni, azioni legali, esecuzione
  bots.py        i giocatori automatici (casuale e a regole)
  heuristics.py  le regole di valutazione del bot a regole
  stats.py       le statistiche raccolte durante le simulazioni
  parallel.py    il calcolo in parallelo (più partite insieme, una per core)
  card_power.py  la potenza delle carte al netto del contesto (regressione)
  mcts.py        il bot che prova le mosse con simulazioni (MCTS)
  copilot.py     il copilota: la copia di una partita giocata altrove (Steam)
  features.py    la "fotografia" numerica di una situazione (150 numeri)
  value.py       funzione di valore: raccolta, addestramento, bot valore
  teaching.py    lezioni dell'umano: accoppiate, fiducia iniziale, mani "truccate"
tools/
  import_cards.py   importazione delle carte dalla fonte open source
  import_report.md  carte escluse e motivo
  ab_test.py        confronto tra due versioni del bot
tests/           i test automatici (pytest)
simulate.py      fa giocare i bot tra loro e stampa statistiche
learn.py         simulazioni a round: potenza delle carte e correzioni per il bot
insegna.py       le tue lezioni: mani iniziali e accoppiate da mettere alla prova
mani_campione.py quanto è forte davvero la mano di chi vince (mani forzate)
valore.py        il bot che impara il valore delle situazioni (cicli di partite e modello)
```

## Licenza

Copyright © 2026 mcouquetes.

Questo programma è software libero: puoi ridistribuirlo e/o modificarlo secondo i
termini della **GNU General Public License** pubblicata dalla Free Software
Foundation, versione 3 o (a tua scelta) qualsiasi versione successiva. È distribuito
nella speranza che sia utile, ma SENZA ALCUNA GARANZIA. Il testo completo è nel
file [LICENSE](LICENSE).

In breve: chiunque può usarlo, studiarlo, modificarlo e ridistribuirlo, anche
modificato, purché lo faccia con la stessa licenza e rendendo disponibile il codice.

## Crediti

I dati numerici delle carte (costi, tag, requisiti, effetti) provengono dal
progetto open source
[terraforming-mars/terraforming-mars](https://github.com/terraforming-mars/terraforming-mars),
distribuito con licenza GPL-3.0. Terraforming Mars è un gioco di FryxGames.
