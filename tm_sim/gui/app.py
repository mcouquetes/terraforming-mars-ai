"""La finestra principale: il menù e il passaggio tra le schermate."""

from __future__ import annotations

import sys
import tkinter as tk

from tm_sim.gui.widgets import ACCENT, BG, MUTED, PANEL, TEXT, button, font, label, style_ttk

try:        # la partita contro le IA c'è solo nella copia privata, non su GitHub
    from tm_sim.gui.play_box import add_play_box
except ImportError:
    add_play_box = None

def _sharp_on_windows() -> None:
    """Su Windows con lo schermo "ingrandito" (125%, 150%) le finestre Tk sono
    sfocate: così Windows sa che la finestra si disegna da sola, nitida."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def opponents_status(n_players: int = 5) -> str:
    """Cosa troverai come avversario, senza caricare niente."""
    from tm_sim.card_power import resolve_corrections
    from tm_sim.value import latest_model
    model = next((latest_model(n) for n in sorted(range(2, 6), key=lambda k: abs(k - n_players))
                  if latest_model(n).exists()), None)
    try:
        corrections = resolve_corrections("ultime", n_players, True)
    except SystemExit:
        corrections = None
    if model:
        return f"Avversari: bot valore campione ({model.name}), correzioni: " \
               f"{corrections.name if corrections else 'nessuna'}"
    return ("Avversari: bot a regole" + (f" con le correzioni ({corrections.name})" if corrections else "")
            + " — per l'IA più forte lancia prima valore.py")


class App:
    def __init__(self):
        _sharp_on_windows()
        self.root = tk.Tk()
        self.root.title("Terraforming Mars AI")
        self.root.configure(bg=BG)
        self.root.geometry("1500x940")
        self.root.minsize(1280, 800)
        if sys.platform == "win32":
            try:
                self.root.state("zoomed")
            except tk.TclError:
                pass
        style_ttk(self.root)
        self.screen: tk.Frame | None = None
        self.players = tk.IntVar(value=5)
        self.speed = tk.StringVar(value="Normale")
        self.opponent_kind = tk.StringVar(value="piani")
        self.teach_players = tk.IntVar(value=5)
        self.show_menu()

    def _switch(self, screen: tk.Frame) -> None:
        if self.screen is not None:
            self.screen.destroy()
        self.screen = screen
        screen.pack(fill="both", expand=True)

    # --- menù ---------------------------------------------------------------------

    def show_menu(self) -> None:
        menu = tk.Frame(self.root, bg=BG)
        self._switch(menu)
        label(menu, "TERRAFORMING MARS AI", 30, True, ACCENT).pack(pady=(60, 4))
        subtitle = ("Gioca contro le IA che hai allenato, o insegna loro le tue scelte"
                    if add_play_box is not None else
                    "Insegna all'IA le tue scelte, o falla giocare con te sul gioco ufficiale")
        label(menu, subtitle, 12, False, MUTED).pack(pady=(0, 30))
        boxes = tk.Frame(menu, bg=BG)
        boxes.pack()

        column = 0
        if add_play_box is not None:          # solo nella copia privata (vedi play_box.py)
            add_play_box(self, boxes)
            column = 1

        teach = tk.Frame(boxes, bg=PANEL, padx=24, pady=18)
        teach.grid(row=0, column=column, padx=14, sticky="n")
        label(teach, "Insegna all'IA", 15, True, bg=PANEL).pack(anchor="w")
        label(teach, "Guardi una mano iniziale e dici cosa faresti: accoppiate\ne carte "
              "fortissime finiscono nelle lezioni di learn.py.", 10, False, MUTED, bg=PANEL,
              justify="left").pack(anchor="w", pady=(2, 10))
        label(teach, "Mani distribuite come al tavolo da:", 10, True, bg=PANEL).pack(anchor="w")
        row = tk.Frame(teach, bg=PANEL)
        row.pack(anchor="w", pady=4)
        for n in range(2, 6):
            tk.Radiobutton(row, text=f"{n} giocatori", value=n, variable=self.teach_players, bg=PANEL,
                           fg=TEXT, selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT,
                           font=font(10)).pack(side="left", padx=4)
        button(teach, "Mani iniziali", self.show_teach, primary=True).pack(fill="x", pady=(14, 4))
        button(teach, "Le mie lezioni (e lezioni senza mano)", self.show_lessons).pack(fill="x", pady=4)

        pilot = tk.Frame(boxes, bg=PANEL, padx=24, pady=18)
        pilot.grid(row=0, column=column + 1, padx=14, sticky="n")
        label(pilot, "Copilota", 15, True, bg=PANEL).pack(anchor="w")
        label(pilot, "La tua IA gioca una partita su Steam:\ntu racconti cosa vedi, lei ti "
              "dice cosa fare.", 10, False, MUTED, bg=PANEL, justify="left").pack(anchor="w", pady=(2, 10))
        button(pilot, "Copilota (partita su Steam)", self.show_copilot, primary=True).pack(fill="x", pady=(14, 4))

        if add_play_box is not None:
            try:
                status = opponents_status(self.players.get())
            except Exception as problem:          # mai bloccare il menù per questo
                status = f"(non riesco a leggere i modelli: {problem})"
            label(menu, status, 9, False, MUTED).pack(pady=(30, 4))
        button(menu, "Esci", self.root.destroy).pack(pady=(8 if add_play_box else 30, 8))

    # --- schermate -------------------------------------------------------------------

    def new_game(self, n_players: int, speed_ms: int, seed: int | None = None,
                 opponents: str = "piani") -> None:
        from tm_sim.gui.game_screen import GameScreen
        screen = GameScreen(self, n_players, speed_ms, seed=seed, opponents=opponents)
        self._switch(screen)
        screen.start()

    def show_copilot(self) -> None:
        from tm_sim.gui.copilot_screen import CopilotSetup
        self._switch(CopilotSetup(self))

    def copilot_game(self, copilot) -> None:
        from tm_sim.gui.copilot_screen import CopilotScreen
        screen = CopilotScreen(self, copilot)
        self._switch(screen)
        screen.start()

    def show_teach(self) -> None:
        from tm_sim.gui.teach_screen import TeachScreen
        self._switch(TeachScreen(self, self.teach_players.get()))

    def show_lessons(self) -> None:
        from tm_sim.gui.teach_screen import LessonsScreen
        self._switch(LessonsScreen(self))

    def toast(self, text: str, ms: int = 2600) -> None:
        """Un messaggio che compare in basso e sparisce da solo."""
        tip = tk.Label(self.root, text=text, bg="#fffbe8", fg="#222", font=font(10), padx=12, pady=6,
                       relief="solid", bd=1, justify="left")
        tip.place(relx=0.5, rely=0.97, anchor="s")
        self.root.after(ms, tip.destroy)

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    App().run()
