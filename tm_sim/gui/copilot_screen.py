"""Il copilota nella finestra: la tua IA ti consiglia le mosse di una partita su Steam.

Tu fai da "occhi e mani": racconti al simulatore cosa vedi (le tue carte, le mosse
degli avversari) e fai nel gioco vero le mosse che l'IA consiglia. Vedi tm_sim/copilot.py.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, ttk

from tm_sim.actions import ActionCategory, ActionType
from tm_sim.copilot import (
    STEAM_COLORS,
    ZONE_KIND,
    ZONE_TITLES,
    Copilot,
    CopilotError,
    last_saved,
    new_save_path,
    normalize,
    search,
)
from tm_sim.gui import logic
from tm_sim.gui.game_screen import GameScreen
from tm_sim.gui.logic import HUMAN, face_of
from tm_sim.gui.widgets import (
    ACCENT,
    BG,
    GOOD,
    MUTED,
    PANEL,
    PANEL_LIGHT,
    SELECT,
    TEXT,
    CardView,
    button,
    font,
    label,
)
from tm_sim.state import Resource

STRENGTHS = {"Veloce (120 simulazioni)": 120, "Forte (400 simulazioni)": 400,
             "Massima (1000 simulazioni)": 1000}
RESOURCE_NAMES = {Resource.MEGACREDITS: "M€", Resource.STEEL: "Acciaio", Resource.TITANIUM: "Titanio",
                  Resource.PLANTS: "Piante", Resource.ENERGY: "Energia", Resource.HEAT: "Calore"}


def suggestion_text(game, action) -> str:
    """Il consiglio dell'IA, detto chiaro."""
    t = action.type
    if t is ActionType.BUY_CARDS:
        if not action.cards:
            return "Non comprare nessuna carta"
        return f"Compra {len(action.cards)} carte ({3 * len(action.cards)} M€): " + ", ".join(action.cards)
    if t is ActionType.CHOOSE_CORPORATION:
        return f"Scegli la corporazione {action.card}"
    if t is ActionType.KEEP_PRELUDE:
        return f"Tieni il preludio {action.card}"
    if t is ActionType.DRAFT_CARD:
        return f"Nel draft tieni {action.card}"
    if t is ActionType.KEEP_CARD:
        return f"Tieni {action.card}"
    if t is ActionType.PLACE_TILE:
        from tm_sim.describe import describe_space
        board = game.state.board
        return f"Piazza qui (cerchio tratteggiato sulla mappa): {describe_space(board, board.spaces[action.space])}"
    text = logic.action_text(game, action)
    if t is ActionType.PLAY_CARD:
        text += logic.metals_note(game, action).replace("paga", "paghi")
    return text


# ---------------------------------------------------------------------------
# Impostazioni della partita
# ---------------------------------------------------------------------------

class CopilotSetup(tk.Frame):
    """Chi gioca, in che ordine, con che colore; quanto pensa l'IA."""

    def __init__(self, app):
        super().__init__(app.root, bg=BG)
        self.app = app
        self.count = tk.IntVar(value=5)
        self.me = tk.IntVar(value=0)
        self.strength = tk.StringVar(value="Forte (400 simulazioni)")
        self.rows: list[tuple[tk.StringVar, tk.StringVar]] = []
        self._build()

    def _build(self) -> None:
        label(self, "COPILOTA", 26, True, ACCENT).pack(pady=(30, 2))
        label(self, "La tua IA gioca una partita su Steam: tu le racconti cosa vedi, lei ti dice cosa fare.",
              12, False, MUTED).pack()
        box = tk.Frame(self, bg=PANEL, padx=24, pady=16)
        box.pack(pady=18)
        label(box, "Su Steam imposta: Era delle Corporazioni + Prelude + draft, mappa Tharsis, "
              "nessun'altra espansione.", 10, True, SELECT, bg=PANEL).pack(anchor="w", pady=(0, 10))
        row = tk.Frame(box, bg=PANEL)
        row.pack(anchor="w")
        label(row, "Giocatori:", 10, True, bg=PANEL).pack(side="left")
        for n in range(2, 6):
            tk.Radiobutton(row, text=str(n), value=n, variable=self.count, command=self._draw_rows,
                           bg=PANEL, fg=TEXT, selectcolor=PANEL, activebackground=PANEL,
                           activeforeground=TEXT, font=font(11)).pack(side="left", padx=6)
        label(box, "In ordine di turno, partendo da chi gioca per primo nella generazione 1. "
              "Chiama gli avversari con il loro colore su Steam.", 9, False, MUTED, bg=PANEL,
              wraplength=620, justify="left").pack(anchor="w", pady=(8, 4))
        self.table = tk.Frame(box, bg=PANEL)
        self.table.pack(anchor="w")
        self._draw_rows()
        label(box, "Quanto pensa l'IA:", 10, True, bg=PANEL).pack(anchor="w", pady=(12, 2))
        row = tk.Frame(box, bg=PANEL)
        row.pack(anchor="w")
        for name in STRENGTHS:
            tk.Radiobutton(row, text=name, value=name, variable=self.strength, bg=PANEL, fg=TEXT,
                           selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT,
                           font=font(10)).pack(side="left", padx=6)
        button(box, "Inizia la partita", self._start, primary=True).pack(fill="x", pady=(16, 4))
        saved = last_saved()
        if saved is not None:
            button(box, f"Riprendi l'ultima partita ({saved.stem.replace('partita_', '')})",
                   lambda: self._resume(saved)).pack(fill="x", pady=4)
        button(box, "Indietro", self.app.show_menu).pack(fill="x", pady=4)

    def _draw_rows(self) -> None:
        old = [(name.get(), color.get()) for name, color in self.rows]
        for child in self.table.winfo_children():
            child.destroy()
        self.rows = []
        colors = list(STEAM_COLORS)
        for i in range(self.count.get()):
            name, color = old[i] if i < len(old) else (colors[i], colors[i])
            name_var, color_var = tk.StringVar(value=name), tk.StringVar(value=color)
            label(self.table, f"{i + 1}°", 10, True, bg=PANEL).grid(row=i, column=0, padx=4, pady=2)
            tk.Entry(self.table, textvariable=name_var, width=16, font=font(10), bg=PANEL_LIGHT,
                     fg=TEXT, insertbackground=TEXT, relief="flat").grid(row=i, column=1, padx=4)
            ttk.Combobox(self.table, textvariable=color_var, values=colors, width=8,
                         state="readonly").grid(row=i, column=2, padx=4)
            tk.Radiobutton(self.table, text="sono io", value=i, variable=self.me, bg=PANEL, fg=TEXT,
                           selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT,
                           font=font(10)).grid(row=i, column=3, padx=8)
            self.rows.append((name_var, color_var))
        if self.me.get() >= self.count.get():
            self.me.set(0)

    def _start(self) -> None:
        names = [name.get().strip() or f"Giocatore {i + 1}" for i, (name, _) in enumerate(self.rows)]
        me = self.me.get()
        names[me] = HUMAN
        if len(set(names)) != len(names):
            messagebox.showwarning("Copilota", "Ogni giocatore deve avere un nome diverso.")
            return
        colors = [STEAM_COLORS.get(color.get(), "#cccccc") for _, color in self.rows]
        copilot = Copilot(names, me, colors, simulations=STRENGTHS[self.strength.get()],
                          save_path=new_save_path())
        self.app.copilot_game(copilot)

    def _resume(self, path) -> None:
        try:
            copilot = Copilot.load(path)
        except Exception as problem:
            messagebox.showerror("Copilota", f"Non riesco a riprendere la partita: {problem}")
            return
        self.app.copilot_game(copilot)


# ---------------------------------------------------------------------------
# La partita
# ---------------------------------------------------------------------------

class CopilotScreen(GameScreen):
    def __init__(self, app, copilot: Copilot):
        super().__init__(app, len(copilot.names), speed_ms=0)
        self.session = copilot
        self._suggestion = None          # (passi fatti, mossa consigliata)
        self._thinking_for = None
        top = self.title_label.master
        button(top, "Correggi i numeri", self._fix_window, small=True).pack(side="right", padx=4, pady=6)
        button(top, "↶ Annulla", self._undo, small=True).pack(side="right", padx=4, pady=6)

    @property
    def copilot(self) -> Copilot:
        return self.session

    def start(self) -> None:
        c = self.copilot
        self._rebuild_log()
        if not c.steps:
            self._log("Copilota: tu racconti cosa succede su Steam, l'IA ti consiglia le tue mosse. "
                      "Se sbagli qualcosa: «↶ Annulla». Se un numero non torna: «Correggi i numeri». "
                      "La partita si salva da sola a ogni passo.", "info")
        self.refresh()
        self._advance()

    def _rebuild_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        for step in self.copilot.steps:
            for line in step.lines:
                self._log(line, self._who(line))

    def _who(self, line: str) -> str:
        for name in self.copilot.names:
            if line.startswith(name):
                return name
        return "info"

    # --- il giro ------------------------------------------------------------------

    def _advance(self) -> None:
        if self._closed:
            return
        c = self.copilot
        self.refresh()
        self._clear_controls()
        if c.is_over():
            self._show_end()
            return
        if c.my_turn():
            unknown = c.unknown_cards()
            if unknown:
                self._prompt_reveal(unknown)
            else:
                self._my_turn()
            return
        need = c.opponent_needs()
        if need == "segreta":
            c.secret_step()
            self.after(1, self._advance)
            return
        {"inizio": self._opp_start, "compra": self._opp_buy, "pesca": self._opp_draw,
         "vende": self._opp_sell, "preludio": self._opp_prelude}.get(need, self._opp_move)()

    def _do(self, action) -> None:
        """Una mossa (tua o dell'avversario di turno), già fatta nel gioco vero."""
        c = self.copilot
        name = c.current.name
        try:
            if c.needs_reveal_result(action):
                found = messagebox.askyesno("Search For Life",
                                            "La carta girata dal mazzo ha un tag microbo?")
                lines = c.apply_revealing(action, found)
            elif c.my_turn():
                lines = c.apply(action)
            else:
                lines = c.apply_like(action)
        except CopilotError as problem:
            messagebox.showwarning("Copilota", str(problem))
            return
        for line in lines:
            self._log(line, name)
        self.selection = set()
        self.after(1, self._advance)

    def _guarded(self, function, *args) -> None:
        """Esegue un passo del copilota; se non va, spiega perché e non cambia niente."""
        name = self.copilot.current.name
        try:
            lines = function(*args)
        except CopilotError as problem:
            messagebox.showwarning("Copilota", str(problem))
            return
        for line in lines or []:
            self._log(line, name)
        self.after(1, self._advance)

    def _show_prompt(self) -> None:          # "◂ Indietro" e simili: si ridisegna il passo
        self._advance()

    def _undo(self) -> None:
        if not self.copilot.undo():
            self.app.toast("Niente da annullare")
            return
        self._suggestion = None
        self._rebuild_log()
        self._log("↶ Annullato l'ultimo passo.", "info")
        self._advance()

    # --- le tue carte ---------------------------------------------------------------

    def _prompt_reveal(self, unknown) -> None:
        c = self.copilot
        self.prompt_label.configure(text="Che carte vedi su Steam? Scrivile qui sotto")
        entries: list[tuple[tuple, tk.StringVar, tk.Entry, str]] = []
        label(self.controls.inner, "Scrivi qualche lettera: a destra compaiono le carte, clicca "
              "quella giusta (o premi Invio per la prima).", 9, False, MUTED, bg=PANEL,
              wraplength=340, justify="left").pack(anchor="w", pady=(0, 4))
        zones = list(dict.fromkeys(z for z, _, _ in unknown))
        for zone in zones:
            slots = [u for u in unknown if u[0] == zone]
            known = [card.name for i, card in enumerate(c._zone(zone, c.me))
                     if (zone, c.me, i) not in slots]
            title = f"{ZONE_TITLES[zone]}: {len(slots)} da scrivere"
            if known:
                title += f" (le altre le sai già: {', '.join(known)})"
            label(self.controls.inner, title, 10, True, ACCENT, bg=PANEL, wraplength=340,
                  justify="left").pack(anchor="w", pady=(8, 2))
            kind = ZONE_KIND.get(zone, "carta")
            for slot in slots:
                var = tk.StringVar()
                entry = tk.Entry(self.controls.inner, textvariable=var, font=font(10), bg=PANEL_LIGHT,
                                 fg=TEXT, insertbackground=TEXT, relief="flat", width=36)
                entry.pack(anchor="w", pady=1, ipady=2)
                entries.append((slot, var, entry, kind))
        state = {"focus": 0}

        def show_results(index: int) -> None:
            state["focus"] = index
            slot, var, entry, kind = entries[index]
            names = [n for n in c.available_names(kind)
                     if n not in {v.get() for k, (s, v, e, _) in enumerate(entries) if k != index}]
            self._card_results(search(var.get(), names, 10),
                               lambda name, i=index: fill(i, name),
                               f"{ZONE_TITLES[slot[0]]}: clicca la carta giusta")

        def fill(index: int, name: str) -> None:
            entries[index][1].set(name)
            check(index)
            if index + 1 < len(entries):
                entries[index + 1][2].focus_set()
                show_results(index + 1)
            else:
                confirm.focus_set()

        def check(index: int) -> None:
            _, var, entry, _ = entries[index]
            entry.configure(fg=GOOD if normalize(var.get()) else TEXT)

        def on_key(event, index: int) -> None:
            if event.keysym == "Return":
                _, var, _, kind = entries[index]
                exact = normalize(var.get())
                if exact:
                    fill(index, exact)
                    return
                names = c.available_names(kind)
                hits = search(var.get(), names, 1)
                if hits:
                    fill(index, hits[0])
                return
            check(index)
            show_results(index)

        for i, (_, var, entry, _) in enumerate(entries):
            entry.bind("<KeyRelease>", lambda e, i=i: on_key(e, i))
            entry.bind("<FocusIn>", lambda e, i=i: show_results(i))

        def submit() -> None:
            answer = {}
            for slot, var, _, _ in entries:
                name = normalize(var.get())
                if not name:
                    messagebox.showwarning("Copilota", f"«{var.get() or '(vuoto)'}» non è il nome di una carta.")
                    return
                answer[slot] = name
            self._guarded(lambda: (c.reveal(answer), [])[1])

        confirm = self._control_button("Conferma le carte", submit, primary=True)
        if entries:
            entries[0][2].focus_set()
            show_results(0)

    def _card_results(self, names: list[str], on_pick, title: str) -> None:
        self.tray.clear()
        self.tray_label.configure(text=title)
        if not names:
            label(self.tray.inner, "Nessuna carta corrisponde.", 10, False, MUTED, bg=PANEL).pack(padx=20, pady=40)
            return
        for name in names:
            CardView(self.tray.inner, face_of(name), bg=PANEL, scale=0.9,
                     on_click=lambda n=name: on_pick(n)).pack(side="left", padx=3, pady=4)

    def _search_box(self, kind: str, on_pick, title: str, hint: str) -> None:
        """Un campo di ricerca (in basso a sinistra) che mostra le carte a destra."""
        c = self.copilot
        label(self.controls.inner, hint, 10, True, ACCENT, bg=PANEL, wraplength=340,
              justify="left").pack(anchor="w", pady=(8, 2))
        var = tk.StringVar()
        entry = tk.Entry(self.controls.inner, textvariable=var, font=font(11), bg=PANEL_LIGHT, fg=TEXT,
                         insertbackground=TEXT, relief="flat", width=34)
        entry.pack(anchor="w", pady=2, ipady=3)

        def update(event=None) -> None:
            names = c.available_names(kind)
            if event is not None and event.keysym == "Return":
                exact = normalize(var.get())
                hits = [exact] if exact in names else search(var.get(), names, 1)
                if hits:
                    on_pick(hits[0])
                return
            self._card_results(search(var.get(), names, 10), on_pick, title)

        entry.bind("<KeyRelease>", update)
        entry.focus_set()
        update()

    # --- il tuo turno ----------------------------------------------------------------

    def _my_turn(self) -> None:
        c = self.copilot
        key = len(c.steps)
        if self._suggestion is not None and self._suggestion[0] == key:
            self._show_my_turn(self._suggestion[1])
            return
        if getattr(self, "_manual", None) == key:
            self._show_my_turn(None)
            return
        self.prompt_label.configure(text="Tocca a te: l'IA sta pensando…")

        def manual() -> None:
            self._manual = key
            self._show_my_turn(None)

        self._control_button("Non aspettare: scelgo io", manual)
        self._show_hand()
        if self._thinking_for == key:
            return
        self._thinking_for = key
        game = c.game.clone()
        game.messages = None
        result = {}

        def think() -> None:
            try:
                bot = c.bot()
                result["action"] = bot.choose(game, game.legal_actions())
            except Exception as problem:      # pragma: no cover - mostrato all'utente
                result["error"] = problem

        def poll() -> None:
            if self._closed:
                return
            if not result:
                self.after(30, poll)
                return
            self._thinking_for = None
            if "error" in result:
                messagebox.showerror("Errore dell'IA", str(result["error"]))
                return
            self._suggestion = (key, result["action"])
            if (len(c.steps) == key and c.my_turn() and not c.unknown_cards()
                    and getattr(self, "_manual", None) != key):
                self._show_my_turn(result["action"])

        threading.Thread(target=think, daemon=True).start()
        self.after(30, poll)

    def _show_my_turn(self, suggestion) -> None:
        c = self.copilot
        GameScreen._show_prompt(self)
        self.prompt_label.configure(text="Tocca a te — " + self.prompt_label.cget("text"))
        if suggestion is None:
            return
        if suggestion.type is ActionType.BUY_CARDS:      # le carte consigliate, già selezionate
            for view in self.tray.inner.winfo_children():
                if isinstance(view, CardView) and view.face.name in suggestion.cards \
                        and view.on_click is not None and view.face.name not in self.selection:
                    view.on_click()
        if suggestion.type is ActionType.PLACE_TILE:
            targets = set(getattr(self, "_place_actions", {}))
            self.board.draw(c.game.state.board, c.colors, targets, suggestion.space)
        children = self.controls.inner.winfo_children()
        box = tk.Frame(self.controls.inner, bg=PANEL_LIGHT, highlightthickness=2,
                       highlightbackground=SELECT)
        box.pack(fill="x", pady=(0, 8), before=children[0] if children else None)
        label(box, "L'IA CONSIGLIA", 9, True, SELECT, bg=PANEL_LIGHT).pack(anchor="w", padx=8, pady=(6, 0))
        label(box, suggestion_text(c.game, suggestion), 11, True, TEXT, bg=PANEL_LIGHT, wraplength=330,
              justify="left").pack(anchor="w", padx=8, pady=4)
        button(box, "✓ Fatto su Steam", lambda: self._do(suggestion), primary=True).pack(
            fill="x", padx=8, pady=(0, 8))
        label(self.controls.inner, "Oppure fai un'altra mossa:", 9, False, MUTED, bg=PANEL).pack(
            anchor="w", before=children[0] if children else None)

    # --- gli avversari ------------------------------------------------------------------

    def _title(self, text: str) -> None:
        name = self.copilot.current.name
        self.prompt_label.configure(text=f"{name}: {text}", fg=self.copilot.colors.get(name, TEXT))

    def _clear_controls(self) -> None:
        super()._clear_controls()
        self.prompt_label.configure(fg=TEXT)

    def _spin(self, text: str, low: int, high: int, value: int) -> tk.IntVar:
        row = tk.Frame(self.controls.inner, bg=PANEL)
        row.pack(anchor="w", pady=4)
        label(row, text, 10, True, bg=PANEL).pack(side="left")
        var = tk.IntVar(value=value)
        tk.Spinbox(row, from_=low, to=high, textvariable=var, width=4, font=font(11),
                   bg=PANEL_LIGHT, fg=TEXT, buttonbackground=PANEL_LIGHT, relief="flat").pack(side="left", padx=6)
        return var

    def _opp_start(self) -> None:
        c = self.copilot
        self._title("quale corporazione ha scelto, e quante carte ha comprato?")
        chosen = tk.StringVar()
        shown = label(self.controls.inner, "Corporazione: (scegli a destra)", 10, True, bg=PANEL)
        shown.pack(anchor="w", pady=4)
        row = tk.Frame(self.controls.inner, bg=PANEL)
        row.pack(anchor="w", pady=3)
        label(row, "Carte comprate all'inizio:", 10, False, bg=PANEL).pack(side="left")
        bought = tk.StringVar(value="")       # niente valore già scritto: va letto su Steam
        tk.Spinbox(row, from_=0, to=10, textvariable=bought, width=4, font=font(11),
                   bg=PANEL_LIGHT, fg=TEXT, buttonbackground=PANEL_LIGHT, relief="flat").pack(side="left", padx=6)
        bought.set("")
        label(self.controls.inner, "(su Steam: il numero di carte che ha in mano, oppure i M€ "
              "spesi: 3 per carta. Sbagliarlo cambia i suoi M€ per tutta la partita!)", 9, False, MUTED,
              bg=PANEL, wraplength=340, justify="left").pack(anchor="w")

        def pick(name: str) -> None:
            chosen.set(name)
            shown.configure(text=f"Corporazione: {name}", fg=GOOD)

        def submit() -> None:
            if not chosen.get():
                messagebox.showwarning("Copilota", "Scegli la corporazione (a destra).")
                return
            try:
                count = int(bought.get())
            except ValueError:
                messagebox.showwarning("Copilota", "Scrivi quante carte ha comprato (guardalo su Steam).")
                return
            self._guarded(c.opponent_start, chosen.get(), count)

        self._control_button("Conferma", submit, primary=True)
        self._search_box("corporazione", pick, "Clicca la corporazione che ha scelto",
                         "Cerca la corporazione:")

    def _opp_buy(self) -> None:
        c = self.copilot
        offered = len(c.current.drafted)
        self._title(f"quante carte ha comprato? (ne ha viste {offered})")
        bought = self._spin("Carte comprate:", 0, offered, min(2, offered))
        self._control_button("Conferma", lambda: self._guarded(c.opponent_buys, int(bought.get())),
                             primary=True)
        self._show_hand()

    def _opp_draw(self) -> None:
        c = self.copilot
        self._title("compra la carta che ha pescato (3 M€)?")
        self._control_button("Sì, l'ha comprata", lambda: self._guarded(c.opponent_draw_choice, True),
                             primary=True)
        self._control_button("No, l'ha scartata", lambda: self._guarded(c.opponent_draw_choice, False))

    def _opp_sell(self) -> None:
        c = self.copilot
        self._title("quante carte ha venduto? (1 M€ l'una)")
        sold = self._spin("Carte vendute:", 1, max(1, len(c.current.hand)) + 5, 1)
        self._control_button("Conferma", lambda: self._guarded(c.opponent_sells, int(sold.get())),
                             primary=True)

    def _opp_prelude(self) -> None:
        c = self.copilot
        self._title("quale preludio gioca?")

        def pick(name: str) -> None:
            options = c.prelude_options(name)
            play = [a for a in options if a.type is ActionType.PLAY_PRELUDE]
            action = (play or options or [None])[0]
            if action is None:
                messagebox.showwarning("Copilota", f"Per il simulatore {c.current.name} non può "
                                       f"giocare {name} adesso.")
                return
            self._guarded(c.opponent_prelude, action)

        self._search_box("preludio", pick, "Clicca il preludio che ha giocato", "Cerca il preludio:")

    def _opp_move(self) -> None:
        c = self.copilot
        game = c.game
        actions = c.opponent_options(game.legal_actions())
        kind = logic.prompt_kind(game, actions)
        name = c.current.name
        if kind == "place":
            self._title("dove ha piazzato la tessera? Clicca la casella sulla mappa")
            self._prompt_place(actions)
            self.prompt_label.configure(fg=c.colors.get(name, TEXT))
            return
        if kind == "menu" or game.bonus_play:
            self._opp_menu(actions)
            return
        self._title(logic.prompt_title(game, actions).replace("vuoi ", "ha voluto ").replace(
            "Scegli", "Cosa ha scelto"))
        for action in actions:
            text = logic.action_text(game, action)
            if c.secret_card_choice(action):
                text = f"{action.card}: scarta una carta (segreta) e ne pesca una"
            self._control_button(text, lambda a=action: self._do(a))
        self._show_hand()

    def _opp_menu(self, actions) -> None:
        c = self.copilot
        game = c.game
        self._title("cosa ha fatto? (una carta: scrivila qui sotto)")
        groups = logic.menu_groups(actions)
        turn = groups.pop(ActionCategory.TURN, [])
        groups.pop(ActionCategory.PLAY_CARD, None)
        for action in turn:
            self._control_button(logic.action_text(game, action).replace("Passa", "Ha passato"),
                                 lambda a=action: self._do(a))
        for action in actions:
            if action.type is ActionType.SKIP_BONUS_PLAY and action not in turn:
                self._control_button("Non gioca nessuna carta", lambda a=action: self._do(a))
        for category, options in groups.items():
            if category is ActionCategory.PLAY_CARD:
                continue
            if len(options) == 1:
                self._control_button(logic.action_text(game, options[0]), lambda a=options[0]: self._do(a))
            else:
                self._control_button(f"{category.value} ({len(options)}) ▸",
                                     lambda cat=category, o=options: self._open_category(cat, o))
        self._search_box("carta", self._opp_card, f"Clicca la carta giocata da {c.current.name}",
                         "Ha giocato una carta? Cercala:")

    def _opp_card(self, name: str) -> None:
        c = self.copilot
        options = c.card_options(name)
        if not options:
            if messagebox.askyesno("Copilota", f"Per il simulatore {c.current.name} non può giocare "
                                   f"{name}: {c.why_not(name)}.\n\nVuoi correggere i numeri?"):
                self._fix_window()
            return
        if len(options) == 1:
            self._guarded(c.opponent_plays, options[0][0])
            return
        top = tk.Toplevel(self)
        top.title(name)
        top.configure(bg=BG)
        top.transient(self.winfo_toplevel())
        CardView(top, face_of(name), scale=1.2).pack(padx=12, pady=8)
        label(top, "Come l'ha pagata / cosa ha scelto?", 11, True).pack(padx=12, pady=4)
        for action, text in options:
            button(top, text.split("→")[-1].strip() if "→" in text else text,
                   lambda a=action: (top.destroy(), self._guarded(c.opponent_plays, a))).pack(
                fill="x", padx=12, pady=2)
        button(top, "Annulla", top.destroy).pack(fill="x", padx=12, pady=(4, 12))
        top.grab_set()

    # --- correzioni -----------------------------------------------------------------------

    def _fix_window(self) -> None:
        c = self.copilot
        top = tk.Toplevel(self)
        top.title("Correggi i numeri")
        top.configure(bg=BG)
        top.transient(self.winfo_toplevel())
        label(top, "Se un numero non coincide con Steam, correggilo qui.", 11, True).pack(padx=12, pady=(10, 4))
        who = tk.StringVar(value=c.current.name)
        ttk.Combobox(top, textvariable=who, values=c.names, state="readonly", width=16).pack(pady=4)
        grid = tk.Frame(top, bg=BG)
        grid.pack(padx=12, pady=6)
        fields: dict = {}

        def load(*_):
            for child in grid.winfo_children():
                child.destroy()
            fields.clear()
            index = c.names.index(who.get())
            player = c.game.state.players[index]
            label(grid, "", 10).grid(row=0, column=0)
            label(grid, "Quantità", 10, True).grid(row=0, column=1)
            label(grid, "Produzione", 10, True).grid(row=0, column=2)
            for r, resource in enumerate(RESOURCE_NAMES, start=1):
                label(grid, RESOURCE_NAMES[resource], 10).grid(row=r, column=0, sticky="w")
                for col, (what, values) in enumerate((("risorsa", player.resources),
                                                      ("produzione", player.production)), start=1):
                    var = tk.IntVar(value=values[resource])
                    tk.Spinbox(grid, from_=-5, to=999, textvariable=var, width=5, font=font(10)).grid(
                        row=r, column=col, padx=4, pady=1)
                    fields[(index, what, resource.name)] = (var, values[resource])
            r = len(RESOURCE_NAMES) + 1
            label(grid, "TR", 10).grid(row=r, column=0, sticky="w")
            var = tk.IntVar(value=player.terraform_rating)
            tk.Spinbox(grid, from_=0, to=99, textvariable=var, width=5, font=font(10)).grid(row=r, column=1)
            fields[(index, "tr", "")] = (var, player.terraform_rating)
            if index != c.me:
                r += 1
                label(grid, "Carte in mano", 10).grid(row=r, column=0, sticky="w")
                var = tk.IntVar(value=len(player.hand))
                tk.Spinbox(grid, from_=0, to=99, textvariable=var, width=5, font=font(10)).grid(row=r, column=1)
                fields[(index, "mano", "")] = (var, len(player.hand))
            for card in player.played:
                if card.resource_type is None:
                    continue
                r += 1
                value = player.card_resources.get(card.name, 0)
                label(grid, f"{card.name} ({card.resource_type.value})", 10).grid(row=r, column=0, sticky="w")
                var = tk.IntVar(value=value)
                tk.Spinbox(grid, from_=0, to=99, textvariable=var, width=5, font=font(10)).grid(row=r, column=1)
                fields[(index, "su carta", card.name)] = (var, value)
            planet = c.game.state.planet
            for what, value in (("temperatura", planet.temperature), ("ossigeno", planet.oxygen)):
                r += 1
                label(grid, what.capitalize(), 10).grid(row=r, column=0, sticky="w")
                var = tk.IntVar(value=value)
                tk.Spinbox(grid, from_=-30, to=14, textvariable=var, width=5, font=font(10)).grid(row=r, column=1)
                fields[(index, what, "")] = (var, value)

        def save() -> None:
            events = []
            for (index, what, key), (var, old) in fields.items():
                try:
                    value = int(var.get())
                except (tk.TclError, ValueError):
                    continue
                if value != old:
                    events.append(("fix", index, what, key, value))
            top.destroy()
            if events:
                c.do(events)
                self._log(f"Correzione: {len(events)} numeri cambiati.", "info")
                self._suggestion = None
                self._advance()

        who.trace_add("write", load)
        load()
        button(top, "Salva le correzioni", save, primary=True).pack(fill="x", padx=12, pady=4)
        button(top, "Annulla", top.destroy).pack(fill="x", padx=12, pady=(0, 12))

    # --- fine -------------------------------------------------------------------------------

    def _show_end(self) -> None:
        c = self.copilot
        ranking = logic.final_ranking(c.game)
        self.prompt_label.configure(text="Partita finita! Confronta i punti con Steam")
        self._clear_controls()
        for i, (name, score) in enumerate(ranking, 1):
            label(self.controls.inner, f"{i}. {name}: {score} punti", 12, True,
                  c.colors.get(name, TEXT), bg=PANEL).pack(anchor="w")
        label(self.controls.inner, "Se i punti di Steam sono diversi, usa «Correggi i numeri» "
              "o «Annulla» per trovare il passo sbagliato.", 9, False, MUTED, bg=PANEL,
              wraplength=340, justify="left").pack(anchor="w", pady=8)
        self._control_button("Torna al menu", self._back_to_menu, primary=True)
        self._show_hand()

    def _back_to_menu(self) -> None:
        self._closed = True
        self.app.show_menu()
