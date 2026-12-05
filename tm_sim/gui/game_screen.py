"""La partita contro le IA, nella finestra.

In alto: generazione, fase, temperatura/ossigeno/oceani. A sinistra la mappa, a
destra i giocatori e il registro delle mosse. In basso: a sinistra cosa devi
decidere (pulsanti), a destra le carte (la tua mano, o le carte tra cui scegliere).
Le IA pensano in un thread a parte, così la finestra non si blocca.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox

from tm_sim.actions import ActionCategory, ActionType
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.gui import logic
from tm_sim.gui.board_view import BoardView, GlobalsView
from tm_sim.gui.logic import HUMAN, RESOURCE_ORDER, RESOURCE_SHORT, Session, face_of
from tm_sim.gui.widgets import (
    ACCENT,
    BG,
    BAD,
    GOOD,
    MUTED,
    PANEL,
    PANEL_LIGHT,
    SELECT,
    TEXT,
    CardView,
    ScrollFrame,
    button,
    font,
    label,
)
from tm_sim.milestones import AWARDS, MILESTONES
from tm_sim.state import Resource

RESOURCE_COLORS = {Resource.MEGACREDITS: "#f2c94c", Resource.STEEL: "#a8703a",
                   Resource.TITANIUM: "#9aa0a8", Resource.PLANTS: "#5fb36a",
                   Resource.ENERGY: "#b07cd8", Resource.HEAT: "#e0703a"}


class GameScreen(tk.Frame):
    def __init__(self, app, n_players: int, speed_ms: int, seed: int | None = None,
                 opponents: str = "forte"):
        super().__init__(app.root, bg=BG)
        self.app, self.n_players, self.speed = app, n_players, speed_ms
        self.seed = seed
        self.opponents = opponents          # "forte" (bot valore) o "piani" (un piano ciascuno)
        self.session: Session | None = None
        self._pending = None
        self._error = None
        self._closed = False
        self.selection: set[str] = set()
        self._build()

    def destroy(self) -> None:
        self._closed = True          # niente più mosse in arrivo su una schermata chiusa
        super().destroy()

    # --- costruzione della finestra ------------------------------------------

    def _build(self) -> None:
        top = tk.Frame(self, bg=PANEL)
        top.pack(side="top", fill="x")
        self.title_label = label(top, "Preparazione della partita…", 13, True, bg=PANEL)
        self.title_label.pack(side="left", padx=12, pady=6)
        button(top, "Menu", self._back_to_menu, small=True).pack(side="right", padx=8, pady=6)
        button(top, "Traguardi e riconoscimenti", self._show_milestones, small=True).pack(
            side="right", padx=4, pady=6)
        self.globals_view = GlobalsView(top, width=480, bg=PANEL)
        self.globals_view.pack(side="right", padx=12, pady=4)

        middle = tk.Frame(self, bg=BG)
        middle.pack(side="top", fill="both", expand=True)
        self.board = BoardView(middle, on_click=self._board_click, radius=29,
                               on_info=self._tile_info)
        self.board.pack(side="left", padx=(8, 4), pady=4, anchor="n")
        right = tk.Frame(middle, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(4, 8), pady=4)
        self.players_frame = tk.Frame(right, bg=BG)
        self.players_frame.pack(side="top", fill="x")
        log_box = tk.Frame(right, bg=PANEL)
        log_box.pack(side="top", fill="both", expand=True, pady=(6, 0))
        label(log_box, "Registro delle mosse", 9, True, MUTED, bg=PANEL).pack(anchor="w", padx=8, pady=(4, 0))
        self.log = tk.Text(log_box, bg=PANEL, fg=TEXT, font=font(9), relief="flat", wrap="word",
                           height=8, state="disabled", padx=8, pady=4, highlightthickness=0)
        bar = tk.Scrollbar(log_box, command=self.log.yview)
        self.log.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

        bottom = tk.Frame(self, bg=PANEL)
        bottom.pack(side="bottom", fill="x")
        self.controls_box = tk.Frame(bottom, bg=PANEL, width=380)
        self.controls_box.pack(side="left", fill="y")
        self.controls_box.pack_propagate(False)
        self.prompt_label = label(self.controls_box, "", 11, True, bg=PANEL, wraplength=360, justify="left")
        self.prompt_label.pack(anchor="w", padx=10, pady=(8, 4))
        self.controls = ScrollFrame(self.controls_box, bg=PANEL)
        self.controls.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        tray_box = tk.Frame(bottom, bg=PANEL)
        tray_box.pack(side="left", fill="both", expand=True)
        self.tray_label = label(tray_box, "La tua mano", 9, True, MUTED, bg=PANEL)
        self.tray_label.pack(anchor="w", padx=8, pady=(6, 0))
        self.tray = ScrollFrame(tray_box, horizontal=True, height=228, bg=PANEL)
        self.tray.pack(fill="both", expand=True, padx=4, pady=(0, 4))

    # --- avvio ----------------------------------------------------------------

    def start(self) -> None:
        self.prompt_label.configure(text="Carico le IA (il modello del campione)…")
        self.update_idletasks()
        self.after(30, self._create)

    def _create(self) -> None:
        bots, description = (logic.plan_opponents(self.n_players) if self.opponents == "piani"
                             else (None, ""))
        self.session = Session(self.n_players, seed=self.seed, bots=bots, description=description)
        self._log(f"Partita a {self.n_players} giocatori, Prelude e draft. Avversari: "
                  f"{self.session.opponents}.", "info")
        self._log("Tu sei il giallo. Clic destro o doppio clic su una carta per leggerla in grande.", "info")
        self.refresh()
        self._advance()

    # --- il giro delle mosse --------------------------------------------------

    def _advance(self) -> None:
        if self._closed:
            return
        session = self.session
        if session.is_over():
            self.refresh()
            self._show_end()
            return
        if session.human_to_move():
            self.refresh()
            self._show_prompt()
            return
        name = session.game.current_player.name
        self.prompt_label.configure(text=f"{name} sta pensando…")
        self._clear_controls()
        self._pending, self._error = None, None
        threading.Thread(target=self._think, daemon=True).start()
        self.after(15, self._poll)

    def _think(self) -> None:
        try:
            self._pending = self.session.bot_choice()
        except Exception as problem:        # pragma: no cover - mostrato all'utente
            self._error = problem

    def _poll(self) -> None:
        if self._closed:
            return
        if self._error is not None:
            messagebox.showerror("Errore dell'IA", str(self._error))
            return
        if self._pending is None:
            self.after(15, self._poll)
            return
        action, self._pending = self._pending, None
        phase = self.session.game.phase
        name = self.session.game.current_player.name
        for line in self.session.apply(action):
            self._log(line, name)
        pause = self.session.pause_after(action, phase)
        if pause:
            self.refresh()
        self.after(self.speed if pause else 1, self._advance)

    def _do(self, action) -> None:
        """Esegue una tua mossa."""
        for line in self.session.apply(action):
            self._log(line, HUMAN)
        self.selection = set()
        self.refresh()
        self.after(1, self._advance)

    # --- disegno dello stato --------------------------------------------------

    def refresh(self, targets: set[str] | None = None) -> None:
        game = self.session.game
        planet = game.state.planet
        self.title_label.configure(text=f"Generazione {game.state.generation} · fase: {game.phase.value}")
        self.globals_view.draw(planet.temperature, planet.oxygen, planet.oceans)
        self.board.draw(game.state.board, self.session.colors, targets, self.session.last_space)
        self._draw_players()

    def _draw_players(self) -> None:
        for child in self.players_frame.winfo_children():
            child.destroy()
        game = self.session.game
        for player in game.state.players:
            info = logic.player_summary(game, player)
            color = self.session.colors[player.name]
            box = tk.Frame(self.players_frame, bg=PANEL, highlightthickness=2,
                           highlightbackground=SELECT if player is game.current_player else PANEL)
            box.pack(side="left", fill="y", padx=3)
            tk.Frame(box, bg=color, height=5).pack(fill="x")
            head = f"{player.name}" + ("  (ha passato)" if info["passed"] else "")
            label(box, head, 10, True, color, bg=PANEL).pack(anchor="w", padx=6)
            label(box, info["corporation"] or "—", 8, False, MUTED, bg=PANEL).pack(anchor="w", padx=6)
            plan = logic.plan_of(self.session, player)
            if plan:
                label(box, f"piano: {plan}", 8, True, ACCENT, bg=PANEL).pack(anchor="w", padx=6)
            label(box, f"TR {info['tr']}   PV {info['score']}", 10, True, bg=PANEL).pack(anchor="w", padx=6)
            grid = tk.Frame(box, bg=PANEL)
            grid.pack(anchor="w", padx=6, pady=2)
            for i, resource in enumerate(RESOURCE_ORDER):
                cell = tk.Frame(grid, bg=PANEL)
                cell.grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 6))
                tk.Frame(cell, bg=RESOURCE_COLORS[resource], width=8, height=8).pack(side="left", padx=(0, 3))
                prod = info["production"][resource]
                label(cell, f"{info['resources'][resource]}", 9, True, bg=PANEL).pack(side="left")
                label(cell, f"({prod:+d})", 8, False, MUTED, bg=PANEL).pack(side="left")
            label(box, f"mano {info['hand']} · città {info['cities']} · foreste {info['greeneries']}",
                  8, False, MUTED, bg=PANEL).pack(anchor="w", padx=6)
            tags = ", ".join(f"{t.value} {n}" for t, n in info["tags"].items())
            label(box, tags or "nessun tag", 8, False, MUTED, bg=PANEL, wraplength=165,
                  justify="left").pack(anchor="w", padx=6)
            button(box, f"Carte giocate ({info['played']})",
                   lambda p=player: self._show_tableau(p), small=True).pack(anchor="w", padx=6, pady=4)

    def _log(self, text: str, who: str = "") -> None:
        self.log.configure(state="normal")
        tag = None
        if who in self.session.colors:
            tag = f"p:{who}"
            self.log.tag_configure(tag, foreground=self.session.colors[who] if who != HUMAN else TEXT)
        elif who == "info":
            tag = "info"
            self.log.tag_configure(tag, foreground=MUTED)
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    # --- le tue decisioni -----------------------------------------------------

    def _clear_controls(self) -> None:
        self.controls.clear()

    def _control_button(self, text: str, command, primary: bool = False, state: str = "normal"):
        b = button(self.controls.inner, text, command, primary=primary, state=state)
        b.configure(wraplength=330)
        b.pack(fill="x", pady=2)
        return b

    def _show_prompt(self) -> None:
        game = self.session.game
        actions = self.session.legal()
        kind = logic.prompt_kind(game, actions)
        self.prompt_label.configure(text=logic.prompt_title(game, actions))
        self._clear_controls()
        self.selection = set()
        if kind == "place":
            self._prompt_place(actions)
        elif kind == "buy":
            self._prompt_buy(actions)
        elif kind == "pick":
            self._prompt_pick(actions)
        elif kind == "sell":
            self._prompt_sell(actions)
        elif kind == "menu":
            self._prompt_menu(actions)
        else:
            self._prompt_list(actions)

    def _show_hand(self, playable: dict | None = None, title: str = "La tua mano") -> None:
        self.tray.clear()
        self.tray_label.configure(text=title)
        hand = self.session.human.hand
        if not hand:
            label(self.tray.inner, "(nessuna carta in mano)", 10, False, MUTED, bg=PANEL).pack(padx=20, pady=40)
            return
        game = self.session.game
        for card in sorted(hand, key=lambda c: (playable is None or c.name not in playable, c.name)):
            ways = (playable or {}).get(card.name)
            badges = [("giocabile", GOOD)] if ways else []
            cost = game.card_cost(self.session.human, card)
            extra = f"Costo per te adesso: {cost} M€" if cost != card.cost else ""
            view = CardView(self.tray.inner, face_of(card.name), bg=PANEL,
                            on_click=(lambda w=ways: self._play_card(w)) if ways else None,
                            dim=playable is not None and not ways, badges=badges, extra=extra)
            view.pack(side="left", padx=3, pady=4)

    def _append_hand(self, drafting: bool = False) -> None:
        """In fondo alla striscia, dopo una riga verticale: le carte che hai già in mano
        (e, nel draft, quelle già tenute), per scegliere sapendo cosa hai."""
        player = self.session.human
        groups = [("in mano", "#cfc7bb", [c.name for c in player.hand])]
        if drafting:
            groups.insert(0, ("già scelta", ACCENT, [c.name for c in player.drafted]))
        for badge, color, names in groups:
            if not names:
                continue
            tk.Frame(self.tray.inner, bg=MUTED, width=2, height=200).pack(side="left", padx=8)
            title = "LA TUA\nMANO" if badge == "in mano" else "GIÀ\nSCELTE"
            label(self.tray.inner, title, 9, True, MUTED, bg=PANEL, justify="center").pack(
                side="left", padx=(0, 6))
            for name in names:
                CardView(self.tray.inner, face_of(name), bg=PANEL, scale=0.85,
                         badges=[(badge, color)]).pack(side="left", padx=2, pady=4)

    # posa di una tessera
    def _prompt_place(self, actions) -> None:
        targets = logic.place_targets(actions)
        self._place_actions = targets
        self.refresh(targets=set(targets))
        label(self.controls.inner, "Oppure scegli dall'elenco:", 9, False, MUTED, bg=PANEL).pack(anchor="w")
        from tm_sim.describe import describe_space
        board = self.session.game.state.board
        for space_id, action in sorted(targets.items()):
            self._control_button(describe_space(board, board.spaces[space_id]),
                                 lambda a=action: self._do(a))
        self._show_hand()

    def _board_click(self, space_id: str) -> None:
        action = getattr(self, "_place_actions", {}).get(space_id)
        if action is not None and self.session.human_to_move():
            self._place_actions = {}
            self._do(action)

    def _tile_info(self, space_id: str) -> None:
        """Clic su una tessera già posata: chi l'ha messa, quando e come."""
        if self.session is None:
            return
        record = self.session.tiles.get(space_id)
        space = self.session.game.state.board.spaces[space_id]
        if record is not None:
            text = record.describe(space_id)
            color = self.session.colors.get(record.player, TEXT)
        else:
            text = f"{space.tile.value.capitalize()} (casella {space_id})\nStoria sconosciuta."
            color = TEXT
        old = getattr(self, "_info_window", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        top = tk.Toplevel(self)
        self._info_window = top
        top.title("Tessera")
        top.configure(bg=PANEL)
        top.transient(self.winfo_toplevel())
        x, y = self.winfo_pointerxy()
        top.geometry(f"+{x + 12}+{y + 12}")
        tk.Frame(top, bg=color, height=6).pack(fill="x")
        label(top, text, 11, False, bg=PANEL, justify="left").pack(padx=14, pady=10, anchor="w")
        button(top, "Chiudi", top.destroy, small=True).pack(pady=(0, 10))
        top.bind("<Escape>", lambda e: top.destroy())
        top.focus_set()

    # acquisto di più carte insieme
    def _prompt_buy(self, actions) -> None:
        player = self.session.human
        cards = list(player.drafted)
        money = player.resources[Resource.MEGACREDITS]
        info = label(self.controls.inner, "", 10, False, bg=PANEL, wraplength=340, justify="left")
        info.pack(anchor="w", pady=(0, 6))
        buy_button = self._control_button("Compra", lambda: None, primary=True)
        self._control_button("Non comprare niente", lambda: self._do(logic.buy_action(actions, set())))
        if player.corporation is not None:
            extra = f"La tua corporazione: {player.corporation.name}"
            if player.preludes:
                extra += "\nI tuoi preludi: " + ", ".join(p.name for p in player.preludes)
            label(self.controls.inner, extra, 9, False, MUTED, bg=PANEL, wraplength=340,
                  justify="left").pack(anchor="w", pady=6)
        views = {}

        def update() -> None:
            n = len(self.selection)
            action = logic.buy_action(actions, self.selection)
            info.configure(text=f"Hai {money} M€. Selezionate {n} carte: {3 * n} M€."
                           + ("" if action else "  Troppe per i tuoi soldi!"))
            buy_button.configure(state="normal" if action and n else "disabled",
                                 command=lambda: self._do(action) if action else None,
                                 text=f"Compra {n} {'carta' if n == 1 else 'carte'} ({3 * n} M€)")

        def toggle(name: str) -> None:
            self.selection ^= {name}
            views[name].set_selected(name in self.selection)
            update()

        self.tray.clear()
        self.tray_label.configure(text="Carte pescate: clicca quelle da comprare (le altre si scartano)")
        for card in cards:
            view = CardView(self.tray.inner, face_of(card.name), bg=PANEL,
                            on_click=lambda n=card.name: toggle(n))
            view.pack(side="left", padx=3, pady=4)
            views[card.name] = view
        self._append_hand()
        update()

    # scegli una carta (corporazione, preludio, draft...)
    def _prompt_pick(self, actions) -> None:
        game = self.session.game
        player = self.session.human
        by_name = {a.card: a for a in actions}
        views = {}
        confirm = self._control_button("Conferma", lambda: None, primary=True, state="disabled")

        def choose(name: str) -> None:
            for other, view in views.items():
                view.set_selected(other == name)
            confirm.configure(state="normal", text=f"Conferma: {name}",
                              command=lambda: self._do(by_name[name]))

        self.tray.clear()
        first = actions[0].type
        if first is ActionType.DRAFT_CARD:
            kept = ", ".join(c.name for c in player.drafted) or "nessuna"
            label(self.controls.inner, f"Hai {player.resources[Resource.MEGACREDITS]} M€.\nGià scelte in "
                  f"questo draft: {kept}", 9, False, MUTED, bg=PANEL, wraplength=340,
                  justify="left").pack(anchor="w", pady=6)
        self.tray_label.configure(text="Clicca la tua scelta, poi Conferma")
        for name, action in by_name.items():
            view = CardView(self.tray.inner, face_of(name), bg=PANEL, on_click=lambda n=name: choose(n))
            view.pack(side="left", padx=3, pady=4)
            views[name] = view
        # All'inizio: si vede tutta l'offerta, come al tavolo.
        if first is ActionType.CHOOSE_CORPORATION or (first is ActionType.KEEP_PRELUDE and player.preludes == []):
            extra = []
            if first is ActionType.CHOOSE_CORPORATION:
                extra = [p.name for p in player.prelude_choices]
            extra += [c.name for c in player.drafted]
            if extra:
                tk.Frame(self.tray.inner, bg=MUTED, width=2, height=200).pack(side="left", padx=8)
                for name in extra:
                    CardView(self.tray.inner, face_of(name), bg=PANEL, dim=True,
                             badges=[("offerta", "#cfc7bb")]).pack(side="left", padx=3, pady=4)
            label(self.controls.inner, "A destra, in grigio, il resto della tua offerta iniziale "
                  "(preludi e 10 carte, che comprerai dopo).", 9, False, MUTED, bg=PANEL,
                  wraplength=340, justify="left").pack(anchor="w", pady=6)
        else:
            self._append_hand(drafting=first is ActionType.DRAFT_CARD)

    # vendita di brevetti
    def _prompt_sell(self, actions) -> None:
        sell = {a.card: a for a in actions if a.type is ActionType.SELL_CARD}
        stop = [a for a in actions if a.type is ActionType.STOP_SELLING]
        label(self.controls.inner, "Clicca a destra le carte da vendere, una alla volta. "
              "Ogni carta venduta vale 1 M€.", 9, False, MUTED, bg=PANEL, wraplength=340,
              justify="left").pack(anchor="w", pady=4)
        if stop:
            self._control_button("Basta così", lambda: self._do(stop[0]), primary=True)
        self.tray.clear()
        self.tray_label.configure(text="Clicca una carta per venderla (1 M€)")
        for card in self.session.human.hand:
            action = sell.get(card.name)
            CardView(self.tray.inner, face_of(card.name), bg=PANEL,
                     on_click=(lambda a=action: self._do(a)) if action else None,
                     dim=action is None).pack(side="left", padx=3, pady=4)

    # elenco semplice
    def _prompt_list(self, actions) -> None:
        game = self.session.game
        if game.bonus_play and any(a.type is ActionType.PLAY_CARD for a in actions):
            # Gioca subito una carta (per esempio con uno sconto): dalla mano, come al solito.
            for action in actions:
                if action.type is not ActionType.PLAY_CARD:
                    self._control_button(logic.action_text(game, action),
                                         lambda a=action: self._do(a))
            label(self.controls.inner, "Clicca una carta verde a destra per giocarla.", 9, False,
                  GOOD, bg=PANEL, wraplength=340, justify="left").pack(anchor="w", pady=6)
            self._show_hand(logic.playable_cards(actions), "Gioca una carta dalla tua mano")
            return
        for action in actions:
            self._control_button(logic.action_text(game, action), lambda a=action: self._do(a))
        names = [a.card for a in actions if a.card in CARDS_BY_NAME and a.type in (
            ActionType.PLAY_CARD, ActionType.BUY_CARD, ActionType.SKIP_CARD)]
        if names:
            self.tray.clear()
            self.tray_label.configure(text="Le carte di questa scelta")
            for name in dict.fromkeys(names):
                CardView(self.tray.inner, face_of(name), bg=PANEL).pack(side="left", padx=3, pady=4)
        else:
            self._show_hand()

    # il tuo turno
    def _prompt_menu(self, actions) -> None:
        game = self.session.game
        groups = logic.menu_groups(actions)
        playable = logic.playable_cards(actions)
        turn = groups.pop(ActionCategory.TURN, [])
        groups.pop(ActionCategory.PLAY_CARD, None)
        for action in turn:
            self._control_button(logic.action_text(game, action), lambda a=action: self._do(a),
                                 primary=action.type is ActionType.PASS)
        if playable:
            label(self.controls.inner, f"Giocare una carta: clicca una carta verde a destra "
                  f"({len(playable)} giocabili)", 9, False, GOOD, bg=PANEL, wraplength=340,
                  justify="left").pack(anchor="w", pady=(6, 2))
        for category, options in groups.items():
            if len(options) == 1 and category in (ActionCategory.RAISE_TEMPERATURE,
                                                  ActionCategory.BUILD_GREENERY):
                self._control_button(category.value, lambda a=options[0]: self._do(a))
                continue
            self._control_button(f"{category.value} ({len(options)}) ▸",
                                 lambda c=category, o=options: self._open_category(c, o))
        self._show_hand(playable)

    def _open_category(self, category, options) -> None:
        game = self.session.game
        self._clear_controls()
        self._control_button("◂ Indietro", self._show_prompt)
        label(self.controls.inner, category.value, 10, True, bg=PANEL).pack(anchor="w", pady=4)
        for action in options:
            self._control_button(logic.action_text(game, action), lambda a=action: self._do(a))

    def _play_card(self, ways) -> None:
        """Conferma prima di giocare una carta, e scegli quanto acciaio e titanio usare."""
        game = self.session.game
        top = tk.Toplevel(self)
        top.title(ways[0].card)
        top.configure(bg=BG)
        top.transient(self.winfo_toplevel())
        CardView(top, face_of(ways[0].card), scale=1.3).pack(padx=12, pady=10)
        self._payment_choice(top, ways, "Gioca")
        button(top, "Annulla", top.destroy).pack(fill="x", padx=12, pady=(2, 12))
        top.grab_set()

    def _payment_choice(self, top, ways, verb: str) -> None:
        """I modi di pagare: un pulsante per ognuno se sono pochi, altrimenti due
        selettori (acciaio e titanio) con il conto del resto in M€."""
        game = self.session.game
        parts = {logic.payment_parts(game, a): a for a in ways}
        if len(ways) <= 8 or None in parts:
            for action in ways:
                text = logic.action_text(game, action).split("→")[-1].strip()
                b = button(top, f"{verb}: {text}", lambda a=action: (top.destroy(), self._do(a)),
                           primary=True)
                b.pack(fill="x", padx=12, pady=2)
            return
        by_metals = {(steel, titanium): (mc, a) for (mc, steel, titanium), a in parts.items()}
        default = logic.payment_parts(game, logic.default_payment(game, ways))
        steel_values = sorted({s for s, _ in by_metals})
        titanium_values = sorted({t for _, t in by_metals})
        box = tk.Frame(top, bg=BG)
        box.pack(fill="x", padx=12, pady=4)
        steel_var = tk.IntVar(value=default[1])
        titanium_var = tk.IntVar(value=default[2])
        summary = label(top, "", 11, True, SELECT)
        go = button(top, verb, lambda: None, primary=True)

        def update(*_):
            choice = by_metals.get((steel_var.get(), titanium_var.get()))
            if choice is None:
                summary.configure(text="Combinazione non valida (troppo metallo o "
                                       "M€ insufficienti)", fg=BAD)
                go.configure(state="disabled", command=lambda: None)
            else:
                mc, action = choice
                summary.configure(text=f"Paghi {mc} M€ + {steel_var.get()} acciaio + "
                                       f"{titanium_var.get()} titanio", fg=SELECT)
                go.configure(state="normal", command=lambda: (top.destroy(), self._do(action)))

        for name, var, values in (("Acciaio", steel_var, steel_values),
                                  ("Titanio", titanium_var, titanium_values)):
            if len(values) < 2:
                continue
            row = tk.Frame(box, bg=BG)
            row.pack(fill="x", pady=2)
            label(row, name, 10, True).pack(side="left")
            tk.Scale(row, from_=values[0], to=values[-1], orient="horizontal", variable=var,
                     command=update, bg=BG, fg=TEXT, troughcolor=PANEL, highlightthickness=0,
                     length=260).pack(side="right")
        summary.pack(padx=12, pady=4)
        go.pack(fill="x", padx=12, pady=2)
        update()

    # --- finestre in più ------------------------------------------------------

    def _show_tableau(self, player) -> None:
        top = tk.Toplevel(self)
        top.title(f"Carte giocate da {player.name}")
        top.configure(bg=BG)
        top.geometry("1100x540")
        frame = ScrollFrame(top, horizontal=False)
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        row = None
        items = []
        if player.corporation is not None:
            items.append((player.corporation.name, ""))
        items += [(p.name, "") for p in player.preludes]
        for card in player.played:
            stored = player.card_resources.get(card.name, 0)
            note = f"{stored} {card.resource_type.value}" if card.resource_type else ""
            items.append((card.name, note))
        if not items:
            label(frame.inner, "Nessuna carta giocata.", 11).pack(padx=20, pady=20)
        for i, (name, note) in enumerate(items):
            if i % 6 == 0:
                row = tk.Frame(frame.inner, bg=BG)
                row.pack(anchor="w")
            badges = [(note, "#f2c94c")] if note else []
            CardView(row, face_of(name), badges=badges).pack(side="left", padx=3, pady=3)
        button(top, "Chiudi", top.destroy).pack(pady=6)

    def _show_milestones(self) -> None:
        if self.session is None:
            return
        game = self.session.game
        players = game.state.players
        top = tk.Toplevel(self)
        top.title("Traguardi e riconoscimenti")
        top.configure(bg=BG)
        claimed = game.state.claimed_milestones
        funded = game.state.funded_awards
        label(top, f"Traguardi ({len(claimed)}/3 reclamati, 8 M€)", 12, True).pack(anchor="w", padx=12, pady=(10, 2))
        for m in MILESTONES:
            who = claimed.get(m.name)
            progress = ", ".join(f"{p.name} {m.progress(p)}" for p in players)
            text = f"{m.name} — {m.description}: " + (f"preso da {who}" if who else progress)
            label(top, text, 10, False, ACCENT if who else TEXT).pack(anchor="w", padx=20)
        cost = game.next_award_cost()
        label(top, f"Riconoscimenti ({len(funded)}/3 finanziati" + (f", il prossimo costa {cost} M€)" if cost else ")"),
              12, True).pack(anchor="w", padx=12, pady=(12, 2))
        for a in AWARDS:
            values = ", ".join(f"{p.name} {a.score(p)}" for p in players)
            mark = " (finanziato)" if a.name in funded else ""
            label(top, f"{a.name}{mark} — {a.description}: {values}", 10, False,
                  ACCENT if mark else TEXT).pack(anchor="w", padx=20)
        button(top, "Chiudi", top.destroy).pack(pady=10)

    def _show_end(self) -> None:
        game = self.session.game
        ranking = logic.final_ranking(game)
        winners = game.winners()
        self.prompt_label.configure(text="Partita finita!")
        self._clear_controls()
        for i, (name, score) in enumerate(ranking, 1):
            color = self.session.colors[name]
            label(self.controls.inner, f"{i}. {name}: {score} punti", 12, True, color, bg=PANEL).pack(anchor="w")
        verdict = ("Hai vinto!" if winners == [HUMAN] else
                   "Pareggio!" if HUMAN in winners else f"Vince {' e '.join(winners)}.")
        label(self.controls.inner, verdict, 12, True, ACCENT, bg=PANEL).pack(anchor="w", pady=8)
        self._control_button("Nuova partita", lambda: self.app.new_game(self.n_players, self.speed, opponents=self.opponents),
                             primary=True)
        self._control_button("Torna al menu", self._back_to_menu)
        self._log("Partita finita: " + ", ".join(f"{n} {s}" for n, s in ranking), "info")
        self._show_hand()

    def _back_to_menu(self) -> None:
        if self.session is not None and not self.session.is_over():
            if not messagebox.askyesno("Torna al menu", "Abbandoni la partita?"):
                return
        self._closed = True
        self.app.show_menu()
