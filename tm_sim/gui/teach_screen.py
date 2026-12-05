"""Le lezioni nella finestra: "Mani iniziali" (come insegna.py) e "Le mie lezioni".

Mani iniziali, in due passi:
1. scegli corporazione, 2 preludi e le carte da comprare (clic sulle carte);
2. vedi cosa avrebbe scelto il bot e spieghi perché: clic sulle carte per segnarle
   come FORTISSIME DA SOLE (★) o, in modalità accoppiata, clic su due carte per
   un'ACCOPPIATA. Salva: la lezione va in risultati/insegnamenti.json, come con
   insegna.py, e learn.py la mette alla prova.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from tm_sim.gui import logic
from tm_sim.gui.logic import TeachHand, face_of
from tm_sim.gui.widgets import (
    ACCENT,
    BG,
    GOOD,
    MUTED,
    PANEL,
    SELECT,
    TEXT,
    CardView,
    ScrollFrame,
    button,
    font,
    label,
)
from tm_sim.teaching import (
    TEACH_FILE,
    all_names,
    direct_lesson,
    find_name,
    load_lessons,
    pair_key,
    save_lessons,
    split_pair,
)

MINE = ("TU", SELECT)
BOT = ("BOT", "#7fb6ef")
STRONG = ("★ forte", "#ffb347")


class TeachScreen(tk.Frame):
    def __init__(self, app, n_players: int = 5, path=TEACH_FILE):
        super().__init__(app.root, bg=BG)
        self.app, self.n_players, self.path = app, n_players, path
        self.lessons = load_lessons(path)
        self.corrections = logic.teaching_corrections(n_players)
        self.taught_now = 0
        self.seed = logic.next_teaching_seed(self.lessons)
        self._build()
        self._new_hand(self.seed)

    def _build(self) -> None:
        top = tk.Frame(self, bg=PANEL)
        top.pack(side="top", fill="x")
        self.title_label = label(top, "", 13, True, bg=PANEL)
        self.title_label.pack(side="left", padx=12, pady=6)
        button(top, "Menu", self.app.show_menu, small=True).pack(side="right", padx=8, pady=6)
        self.count_label = label(top, "", 10, False, MUTED, bg=PANEL)
        self.count_label.pack(side="right", padx=12)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        self.cards_area = ScrollFrame(body)
        self.cards_area.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        self.side = tk.Frame(body, bg=PANEL, width=430)
        self.side.pack(side="right", fill="y")
        self.side.pack_propagate(False)

    # --- una mano nuova -------------------------------------------------------

    def _new_hand(self, seed: int) -> None:
        self.seed = seed
        self.hand = TeachHand(seed, self.n_players, self.corrections)
        self.stage = "scelta"
        self.corp: str | None = None
        self.chosen_preludes: set[str] = set()
        self.chosen_cards: set[str] = set()
        self.bot: dict | None = None
        self.pairs: list[str] = []
        self.strong: list[str] = []
        self.pair_first: str | None = None
        self.mode = tk.StringVar(value="forte")
        self.title_label.configure(text=f"Mani iniziali — mano {self.taught_now + 1} (seed {seed})")
        self.count_label.configure(text=f"Lezioni salvate: {len(self.lessons)}")
        self._draw_cards()
        self._draw_side()

    # --- le carte ---------------------------------------------------------------

    def _badges(self, name: str) -> list[tuple[str, str]]:
        out = []
        mine = name == self.corp or name in self.chosen_preludes or name in self.chosen_cards
        if self.stage == "perché":
            if mine:
                out.append(MINE)
            bot = self.bot or {}
            if (name == bot.get("corporazione") or name in bot.get("preludi", [])
                    or name in bot.get("carte", [])):
                out.append(BOT)
            if name in self.strong:
                out.append(STRONG)
        return out

    def _selected(self, name: str) -> bool:
        if self.stage == "scelta":
            return name == self.corp or name in self.chosen_preludes or name in self.chosen_cards
        return name == self.pair_first

    def _draw_cards(self) -> None:
        self.cards_area.clear()
        inner = self.cards_area.inner
        self.views: dict[str, CardView] = {}
        hand = self.hand

        def group(parent, title: str, names: list[str]) -> None:
            box = tk.Frame(parent, bg=BG)
            box.pack(side="left", padx=(0, 18), anchor="n")
            label(box, title, 10, True, MUTED).pack(anchor="w", padx=2)
            row = tk.Frame(box, bg=BG)
            row.pack(anchor="w")
            for name in names:
                view = CardView(row, face_of(name), on_click=lambda n=name: self._click(n),
                                selected=self._selected(name), badges=self._badges(name))
                view.pack(side="left", padx=3, pady=3)
                self.views[name] = view

        first = tk.Frame(inner, bg=BG)
        first.pack(anchor="w", pady=(4, 6))
        group(first, "Corporazioni (ne scegli 1)", hand.corporations)
        group(first, "Preludi (ne tieni 2)", hand.preludes)
        label(inner, "Le 10 carte (3 M€ l'una): clicca quelle che compreresti", 10, True, MUTED).pack(
            anchor="w", padx=2)
        for start in (0, 5):
            row = tk.Frame(inner, bg=BG)
            row.pack(anchor="w")
            for name in hand.cards[start:start + 5]:
                view = CardView(row, face_of(name), on_click=lambda n=name: self._click(n),
                                selected=self._selected(name), badges=self._badges(name))
                view.pack(side="left", padx=3, pady=3)
                self.views[name] = view

    def _redraw_marks(self) -> None:
        for name, view in self.views.items():
            view.selected = self._selected(name)
            view.set_badges(self._badges(name))

    def _click(self, name: str) -> None:
        hand = self.hand
        if self.stage == "scelta":
            if name in hand.corporations:
                self.corp = None if self.corp == name else name
            elif name in hand.preludes:
                if name in self.chosen_preludes:
                    self.chosen_preludes.discard(name)
                elif len(self.chosen_preludes) < 2:
                    self.chosen_preludes.add(name)
            else:
                self.chosen_cards ^= {name}
            self._redraw_marks()
            self._update_status()
            return
        # passo 2: perché?
        if self.mode.get() == "forte":
            if name in self.strong:
                self.strong.remove(name)
            else:
                self.strong.append(name)
        else:
            if self.pair_first is None:
                self.pair_first = name
            elif self.pair_first == name:
                self.pair_first = None
            else:
                key = pair_key(self.pair_first, name)
                if key not in self.pairs:
                    self.pairs.append(key)
                self.pair_first = None
        self._redraw_marks()
        self._draw_side()

    # --- il pannello a destra --------------------------------------------------

    def _clear_side(self) -> None:
        for child in self.side.winfo_children():
            child.destroy()

    def _side_text(self, text: str, size: int = 10, bold: bool = False, color: str = TEXT) -> tk.Label:
        widget = label(self.side, text, size, bold, color, bg=PANEL, wraplength=400, justify="left")
        widget.pack(anchor="w", padx=12, pady=2)
        return widget

    def _draw_side(self) -> None:
        self._clear_side()
        if self.stage == "scelta":
            self._side_text("1. La tua scelta", 13, True)
            self._side_text("Clicca la corporazione, 2 preludi e le carte che compreresti. "
                            "Poi confronta con il bot.", 10, False, MUTED)
            self.status = self._side_text("", 10, True)
            self.compare = button(self.side, "Confronta con il bot", self._compare, primary=True)
            self.compare.pack(fill="x", padx=12, pady=(10, 4))
            button(self.side, "Salta questa mano", self._skip).pack(fill="x", padx=12, pady=4)
            self._update_status()
            return
        bot = self.bot
        self._side_text("2. Perché?", 13, True)
        self._side_text(f"Il bot avrebbe scelto: {bot['corporazione']}, preludi "
                        f"{', '.join(bot['preludi'])}.", 10)
        self._side_text("Carte del bot: " + (", ".join(bot["carte"]) or "nessuna"), 9, False, MUTED)
        only_mine = [c for c in self.chosen_cards if c not in bot["carte"]]
        only_bot = [c for c in bot["carte"] if c not in self.chosen_cards]
        if only_mine:
            self._side_text("Tu sì, il bot no: " + ", ".join(only_mine), 9, False, GOOD)
        if only_bot:
            self._side_text("Il bot sì, tu no: " + ", ".join(only_bot), 9, False, "#7fb6ef")
        if not only_mine and not only_bot and self.corp == bot["corporazione"]:
            self._side_text("Stesse scelte del bot!", 10, True, GOOD)
        self._side_text("Sulle carte: TU = la tua scelta, BOT = quella del bot.", 9, False, MUTED)
        self._side_text("Clic su una carta:", 10, True)
        for value, text in (("forte", "★ è fortissima da sola"),
                            ("coppia", "accoppiata: clicca due carte, una dopo l'altra")):
            tk.Radiobutton(self.side, text=text, value=value, variable=self.mode, bg=PANEL, fg=TEXT,
                           selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT,
                           font=font(10), command=self._mode_changed).pack(anchor="w", padx=16)
        if self.pair_first:
            self._side_text(f"Prima carta dell'accoppiata: {self.pair_first} — ora clicca la seconda",
                            9, True, SELECT)
        self._side_text(f"Fortissime da sole ({len(self.strong)}):", 10, True)
        for name in self.strong:
            self._removable(f"★ {name}", lambda n=name: self._remove_strong(n))
        self._side_text(f"Accoppiate ({len(self.pairs)}):", 10, True)
        for key in self.pairs:
            self._removable(key, lambda k=key: self._remove_pair(k))
        if not self.strong and not self.pairs:
            self._side_text("Se non indichi niente, le accoppiate le deduco dalle differenze con "
                            "il bot (con meno fiducia).", 9, False, MUTED)
        button(self.side, "Salva la lezione e passa alla mano dopo", self._save, primary=True).pack(
            fill="x", padx=12, pady=(12, 4))
        button(self.side, "Modifica la mia scelta", self._back_to_choice).pack(fill="x", padx=12, pady=4)
        button(self.side, "Salta questa mano", self._skip).pack(fill="x", padx=12, pady=4)

    def _removable(self, text: str, command) -> None:
        row = tk.Frame(self.side, bg=PANEL)
        row.pack(anchor="w", padx=16, fill="x")
        label(row, text, 9, False, bg=PANEL, wraplength=330, justify="left").pack(side="left")
        tk.Button(row, text="✕", command=command, bg=PANEL, fg=MUTED, relief="flat", bd=0,
                  cursor="hand2", font=font(9, True)).pack(side="right", padx=4)

    def _update_status(self) -> None:
        if self.stage != "scelta":
            return
        problems = self.hand.problems(self.corp, self.chosen_preludes, self.chosen_cards)
        n = len(self.chosen_cards)
        money = f" — {self.corp}: {self.hand.money(self.corp)} M€" if self.corp else ""
        text = f"Carte scelte: {n} ({3 * n} M€){money}"
        if problems:
            text += "\nManca: " + "; ".join(problems)
        self.status.configure(text=text, fg=ACCENT if problems else GOOD)
        self.compare.configure(state="disabled" if problems else "normal")

    def _mode_changed(self) -> None:
        self.pair_first = None
        self._redraw_marks()
        self._draw_side()

    def _remove_strong(self, name: str) -> None:
        self.strong.remove(name)
        self._redraw_marks()
        self._draw_side()

    def _remove_pair(self, key: str) -> None:
        self.pairs.remove(key)
        self._draw_side()

    # --- i passi ----------------------------------------------------------------

    def _compare(self) -> None:
        self.bot = self.hand.bot_choice()
        self.stage = "perché"
        self._redraw_marks()
        self._draw_side()

    def _back_to_choice(self) -> None:
        self.stage = "scelta"
        self.pair_first = None
        self._redraw_marks()
        self._draw_side()

    def _skip(self) -> None:
        self._new_hand(logic.next_teaching_seed(self.lessons, after=self.seed))

    def _save(self) -> None:
        lesson = self.hand.lesson(self.corp, sorted(self.chosen_preludes), sorted(self.chosen_cards),
                                  self.bot, self.pairs, self.strong)
        self.lessons = load_lessons(self.path) + [lesson]       # rilette: niente si perde
        save_lessons(self.lessons, self.path)
        self.taught_now += 1
        extra = ""
        if lesson["coppie_dedotte"]:
            extra = "\nAccoppiate dedotte: " + ", ".join(lesson["coppie_dedotte"])
        self.app.toast(f"Lezione salvata ({len(self.lessons)} in tutto).{extra}")
        self._new_hand(logic.next_teaching_seed(self.lessons, after=self.seed))


class LessonsScreen(tk.Frame):
    """Le lezioni salvate, e le lezioni "senza mano" (--forte, --coppia di insegna.py)."""

    def __init__(self, app, path=TEACH_FILE):
        super().__init__(app.root, bg=BG)
        self.app, self.path = app, path
        self.new_strong: list[str] = []
        self.new_pairs: list[str] = []
        self.names = all_names()
        self._build()
        self._refresh()

    def _build(self) -> None:
        top = tk.Frame(self, bg=PANEL)
        top.pack(side="top", fill="x")
        label(top, "Le mie lezioni", 13, True, bg=PANEL).pack(side="left", padx=12, pady=6)
        button(top, "Menu", self.app.show_menu, small=True).pack(side="right", padx=8, pady=6)
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        self.summary = tk.Text(body, bg=PANEL, fg=TEXT, font=font(10), relief="flat", wrap="word",
                               padx=12, pady=10, highlightthickness=0)
        self.summary.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        side = tk.Frame(body, bg=PANEL, width=440)
        side.pack(side="right", fill="y", padx=(0, 8), pady=8)
        side.pack_propagate(False)
        self.side = side
        label(side, "Senza mano", 13, True, bg=PANEL).pack(anchor="w", padx=12, pady=(10, 2))
        label(side, "Una carta, un preludio o una corporazione che il bot snobba e secondo te "
              "è fortissima, o un'accoppiata: scrivi il nome (si completa da solo).", 9, False, MUTED,
              bg=PANEL, wraplength=410, justify="left").pack(anchor="w", padx=12)
        self.strong_box = self._combo(side)
        button(side, "Aggiungi come fortissima ★", self._add_strong).pack(fill="x", padx=12, pady=(2, 10))
        label(side, "Accoppiata:", 10, True, bg=PANEL).pack(anchor="w", padx=12)
        self.pair_a = self._combo(side)
        self.pair_b = self._combo(side)
        button(side, "Aggiungi l'accoppiata", self._add_pair).pack(fill="x", padx=12, pady=(2, 10))
        self.pending = label(side, "", 9, False, TEXT, bg=PANEL, wraplength=410, justify="left")
        self.pending.pack(anchor="w", padx=12, pady=4)
        self.save_button = button(side, "Salva come lezione", self._save, primary=True, state="disabled")
        self.save_button.pack(fill="x", padx=12, pady=(6, 2))

    def _combo(self, parent) -> ttk.Combobox:
        box = ttk.Combobox(parent, values=self.names, font=font(10))
        box.pack(fill="x", padx=12, pady=2)

        def filter_names(_event=None) -> None:
            typed = box.get().strip().lower()
            box.configure(values=[n for n in self.names if typed in n.lower()][:300] if typed else self.names)

        box.bind("<KeyRelease>", filter_names)
        return box

    def _resolve(self, text: str) -> str | None:
        name, similar = find_name(text)
        if name is None:
            hint = f"\nForse: {', '.join(similar)}?" if similar else ""
            messagebox.showwarning("Nome sconosciuto", f"Non conosco «{text}».{hint}")
        return name

    def _add_strong(self) -> None:
        name = self._resolve(self.strong_box.get())
        if name and name not in self.new_strong:
            self.new_strong.append(name)
            self.strong_box.set("")
        self._update_pending()

    def _add_pair(self) -> None:
        a, b = self._resolve(self.pair_a.get()), self._resolve(self.pair_b.get())
        if a and b and a != b:
            key = pair_key(a, b)
            if key not in self.new_pairs:
                self.new_pairs.append(key)
            self.pair_a.set("")
            self.pair_b.set("")
        self._update_pending()

    def _update_pending(self) -> None:
        items = [f"★ {n}" for n in self.new_strong] + [f"{a} + {b}" for a, b in map(split_pair, self.new_pairs)]
        self.pending.configure(text=("Da salvare:\n" + "\n".join(items)) if items else "")
        self.save_button.configure(state="normal" if items else "disabled")

    def _save(self) -> None:
        lessons = load_lessons(self.path)
        lessons.append(direct_lesson(lessons, self.new_strong, self.new_pairs))
        save_lessons(lessons, self.path)
        self.new_strong, self.new_pairs = [], []
        self._update_pending()
        self.app.toast("Salvato. Al prossimo learn.py il bot ne terrà conto.")
        self._refresh()

    def _refresh(self) -> None:
        lines = logic.lessons_summary(load_lessons(self.path))
        self.summary.configure(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("end", "\n".join(lines))
        self.summary.configure(state="disabled")
