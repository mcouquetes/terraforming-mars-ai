"""I mattoni della grafica: colori, carte disegnate, icone dei tag, riquadri scorrevoli.

Le carte sono disegnate con uno stile nostro (niente illustrazioni ufficiali):
cornice colorata per tipo (verde automatica, blu attiva, rossa evento, viola
preludio, grigia corporazione), costo in alto a sinistra, tag in alto a destra,
requisiti, effetto e punti vittoria in basso a destra.
"""

from __future__ import annotations

import math
import sys
import tkinter as tk
from tkinter import ttk

from tm_sim.cards import Tag
from tm_sim.gui.logic import CardFace

# --- Colori e caratteri -------------------------------------------------------

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "helvetica"


def font(size: int, bold: bool = False) -> tuple:
    return (FONT_FAMILY, size, "bold" if bold else "normal")


BG = "#1c1618"          # sfondo: marrone scurissimo
PANEL = "#2a2125"
PANEL_LIGHT = "#3a2e33"
TEXT = "#f2ece6"
MUTED = "#b2a39a"
ACCENT = "#d9773f"      # ruggine marziana
ACCENT_DARK = "#a9542a"
GOOD = "#82c785"
BAD = "#e0705f"
SELECT = "#ffd34d"      # bordo delle carte scelte

CARD_BODY = "#f7f2e8"
CARD_BODY_DIM = "#cfc7bb"
CARD_TEXT = "#2b2420"
KIND_COLORS = {
    "automatica": "#3d8b4d",
    "attiva": "#2f6cae",
    "evento": "#b6423a",
    "preludio": "#a54f8b",
    "corporazione": "#5a524e",
}
KIND_LABELS = {"automatica": "AUTOMATICA", "attiva": "ATTIVA", "evento": "EVENTO",
               "preludio": "PRELUDIO", "corporazione": "CORPORAZIONE"}

CARD_W, CARD_H = 156, 216


def darken(color: str, factor: float) -> str:
    """Lo stesso colore, più scuro (factor < 1) o più chiaro (factor > 1)."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (max(0, min(255, int(c * factor))) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def style_ttk(root: tk.Tk) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TScrollbar", background=PANEL_LIGHT, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=TEXT)
    style.configure("TCombobox", fieldbackground="#fbf7f0", background=PANEL_LIGHT)


def button(parent, text: str, command, primary: bool = False, width: int | None = None,
           small: bool = False, state: str = "normal") -> tk.Button:
    bg = ACCENT if primary else PANEL_LIGHT
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=TEXT,
                  activebackground=ACCENT_DARK if primary else "#4a3c42", activeforeground=TEXT,
                  relief="flat", bd=0, padx=10, pady=3 if small else 6, cursor="hand2",
                  font=font(9 if small else 10, bold=primary), state=state,
                  disabledforeground="#7a6d68", highlightthickness=0, anchor="w", justify="left")
    if width:
        b.configure(width=width)
    return b


def label(parent, text: str = "", size: int = 10, bold: bool = False, color: str = TEXT,
          bg: str = BG, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=font(size, bold), fg=color, bg=bg, **kw)


# --- Icone dei tag (disegni semplici, nostri) ---------------------------------

TAG_COLORS = {
    Tag.BUILDING: "#8a5a2c", Tag.SPACE: "#1f1f24", Tag.SCIENCE: "#f4f4f4",
    Tag.POWER: "#7a3e9e", Tag.EARTH: "#2e6db4", Tag.JOVIAN: "#c97f3e",
    Tag.PLANT: "#3d9a4b", Tag.MICROBE: "#9cc23f", Tag.ANIMAL: "#2e6a3b",
    Tag.CITY: "#77797d", Tag.EVENT: "#2d2d2d", Tag.WILD: "#c7a63a",
}


def draw_tag(canvas: tk.Canvas, tag: Tag, cx: float, cy: float, r: float) -> None:
    """Un tag: un cerchio colorato con un piccolo disegno."""
    c = TAG_COLORS.get(tag, "#888")
    canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=c, outline="#111", width=1)
    s = r * 0.62
    white = "#ffffff"
    if tag is Tag.BUILDING:               # casetta
        canvas.create_polygon(cx - s, cy + s * 0.7, cx - s, cy - s * 0.1, cx, cy - s * 0.9,
                              cx + s, cy - s * 0.1, cx + s, cy + s * 0.7, fill=white, outline="")
    elif tag is Tag.SPACE:                # stella
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = s if i % 2 == 0 else s * 0.42
            pts += [cx + rad * math.cos(ang), cy + rad * math.sin(ang)]
        canvas.create_polygon(pts, fill=white, outline="")
    elif tag is Tag.SCIENCE:              # atomo
        canvas.create_oval(cx - s, cy - s * 0.38, cx + s, cy + s * 0.38, outline="#333", width=1)
        canvas.create_oval(cx - s * 0.38, cy - s, cx + s * 0.38, cy + s, outline="#333", width=1)
        canvas.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill="#333", outline="")
    elif tag is Tag.POWER:                # fulmine
        canvas.create_polygon(cx + s * 0.25, cy - s, cx - s * 0.55, cy + s * 0.15,
                              cx - s * 0.05, cy + s * 0.15, cx - s * 0.3, cy + s,
                              cx + s * 0.6, cy - s * 0.2, cx + s * 0.05, cy - s * 0.2,
                              fill="#ffd84a", outline="")
    elif tag is Tag.EARTH:                # pianeta con continenti
        canvas.create_oval(cx - s * 0.5, cy - s * 0.6, cx + s * 0.2, cy, fill="#5fb85a", outline="")
        canvas.create_oval(cx, cy + s * 0.05, cx + s * 0.6, cy + s * 0.6, fill="#5fb85a", outline="")
    elif tag is Tag.JOVIAN:               # bande
        for dy in (-0.45, 0.0, 0.45):
            canvas.create_line(cx - s * 0.85, cy + s * dy, cx + s * 0.85, cy + s * dy,
                               fill="#f6e2c4", width=2)
    elif tag is Tag.PLANT:                # foglia
        canvas.create_oval(cx - s * 0.75, cy - s * 0.45, cx + s * 0.75, cy + s * 0.45,
                           fill="#c9f0b5", outline="")
        canvas.create_line(cx - s * 0.8, cy + s * 0.4, cx + s * 0.6, cy - s * 0.3, fill=c, width=1)
    elif tag is Tag.MICROBE:              # tre puntini
        for dx, dy in ((-0.45, 0.3), (0.45, 0.3), (0, -0.4)):
            canvas.create_oval(cx + s * dx - s * 0.28, cy + s * dy - s * 0.28,
                               cx + s * dx + s * 0.28, cy + s * dy + s * 0.28, fill="#24410f", outline="")
    elif tag is Tag.ANIMAL:               # zampa
        canvas.create_oval(cx - s * 0.5, cy - s * 0.05, cx + s * 0.5, cy + s * 0.8, fill=white, outline="")
        for dx in (-0.65, -0.22, 0.22, 0.65):
            canvas.create_oval(cx + s * dx - s * 0.18, cy - s * 0.7, cx + s * dx + s * 0.18,
                               cy - s * 0.3, fill=white, outline="")
    elif tag is Tag.CITY:                 # palazzi
        canvas.create_rectangle(cx - s * 0.8, cy - s * 0.2, cx - s * 0.2, cy + s * 0.8, fill=white, outline="")
        canvas.create_rectangle(cx - s * 0.1, cy - s * 0.85, cx + s * 0.45, cy + s * 0.8, fill=white, outline="")
        canvas.create_rectangle(cx + s * 0.55, cy - s * 0.4, cx + s * 0.85, cy + s * 0.8, fill=white, outline="")
    elif tag is Tag.EVENT:                # freccia in giù
        canvas.create_polygon(cx - s * 0.3, cy - s * 0.85, cx + s * 0.3, cy - s * 0.85,
                              cx + s * 0.3, cy, cx + s * 0.7, cy, cx, cy + s * 0.85,
                              cx - s * 0.7, cy, cx - s * 0.3, cy, fill="#ffcf4d", outline="")
    else:                                 # jolly
        canvas.create_text(cx, cy, text="?", fill="#222", font=font(max(int(r), 6), True))


# --- Le carte -----------------------------------------------------------------

def wrap(canvas: tk.Canvas, text: str, fnt: tuple, width: int) -> list[str]:
    """Spezza il testo in righe larghe al massimo `width` pixel."""
    measure = canvas.tk.call
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if int(measure("font", "measure", fnt, trial)) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


class CardView(tk.Canvas):
    """Una carta disegnata. Clic sinistro: on_click; clic destro o doppio clic: ingrandisce."""

    def __init__(self, parent, face: CardFace, on_click=None, selected: bool = False,
                 dim: bool = False, badges: list[tuple[str, str]] | None = None,
                 scale: float = 1.0, extra: str = "", bg: str = BG):
        self.w, self.h = int(CARD_W * scale), int(CARD_H * scale)
        super().__init__(parent, width=self.w, height=self.h, bg=bg, highlightthickness=0,
                         cursor="hand2" if on_click else "arrow")
        self.face, self.on_click, self.scale = face, on_click, scale
        self.selected, self.dim, self.badges, self.extra = selected, dim, badges or [], extra
        self.draw()
        self.bind("<Button-1>", self._click)
        self.bind("<Button-3>", lambda e: zoom_card(self, self.face, self.extra))
        self.bind("<Double-Button-1>", lambda e: zoom_card(self, self.face, self.extra))

    def _click(self, _event) -> None:
        if self.on_click:
            self.on_click()

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self.draw()

    def set_badges(self, badges: list[tuple[str, str]]) -> None:
        self.badges = badges
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        f, k, w, h = self.face, self.scale, self.w, self.h
        frame = KIND_COLORS.get(f.kind, "#666")
        body = CARD_BODY_DIM if self.dim else CARD_BODY
        pad = 3
        outline, ow = (SELECT, 4) if self.selected else ("#0e0b0c", 1)
        self.create_rectangle(pad, pad, w - pad, h - pad, fill=frame, outline=outline, width=ow)
        # testata: costo e tag
        top = 6 * k
        head_h = 26 * k
        if f.cost is not None:
            r = 12 * k
            cx, cy = 8 * k + r, top + r
            self.create_rectangle(cx - r, cy - r, cx + r, cy + r, fill="#f2c94c", outline="#7a5a10")
            self.create_text(cx, cy, text=str(f.cost), font=font(int(11 * k), True), fill="#2a1d05")
        elif f.money is not None:
            self.create_text(10 * k, top + 12 * k, text=f"{f.money} M€", anchor="w",
                             font=font(int(10 * k), True), fill="#f2c94c")
        tr = 9 * k
        x = w - 8 * k - tr
        for tag in reversed(f.tags[:4]):
            draw_tag(self, tag, x, top + 12 * k, tr)
            x -= 2 * tr + 2
        # nome
        name_top = top + head_h
        name_font = font(max(int(9 * k), 7), True)
        name_lines = wrap(self, f.name, name_font, int(w - 16 * k))[:2]
        name_h = (14 * len(name_lines) + 6) * k
        self.create_rectangle(pad + 1, name_top, w - pad - 1, name_top + name_h,
                              fill=darken(frame, 0.72), outline="")
        for i, line in enumerate(name_lines):
            self.create_text(w / 2, name_top + (10 + 14 * i) * k, text=line, font=name_font, fill="#ffffff")
        # corpo
        y = name_top + name_h + 2 * k
        self.create_rectangle(7 * k, y, w - 7 * k, h - 7 * k, fill=body, outline="")
        y += 4 * k
        small = font(max(int(8 * k), 7))
        text_w = int(w - 20 * k)
        if f.requirement:
            req_lines = wrap(self, "Richiede " + f.requirement, font(max(int(7 * k), 6), True), text_w - 6)
            box_h = (12 * len(req_lines) + 4) * k
            self.create_rectangle(10 * k, y, w - 10 * k, y + box_h, fill="#f0c89a", outline="#c08040")
            for i, line in enumerate(req_lines):
                self.create_text(w / 2, y + (8 + 12 * i) * k, text=line,
                                 font=font(max(int(7 * k), 6), True), fill="#5a3410")
            y += box_h + 4 * k
        bottom = h - (30 if f.vp or self.badges else 14) * k
        lines = []
        for part in f.lines:
            lines += wrap(self, part, small, text_w)
            lines.append("")          # piccola pausa tra i pezzi
        lines = [l for l in lines[:-1]] if lines else []
        line_h = 12 * k
        room = max(int((bottom - y) // line_h), 0)
        if len(lines) > room:
            lines = lines[:max(room - 1, 0)] + ["… (doppio clic per leggere tutto)"]
        for line in lines:
            if line:
                self.create_text(11 * k, y, text=line, anchor="nw", font=small,
                                 fill="#7a7068" if self.dim else CARD_TEXT)
            y += line_h if line else line_h * 0.45
        # punti vittoria
        if f.vp:
            r = 13 * k
            cx, cy = w - 10 * k - r, h - 10 * k - r
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#8a5a2c", outline="#3e2410")
            self.create_text(cx, cy, text=f.vp, font=font(int(10 * k) if len(f.vp) < 3 else int(8 * k), True),
                             fill="#ffffff")
        # tipo, in basso a sinistra
        self.create_text(11 * k, h - 12 * k, text=KIND_LABELS.get(f.kind, ""), anchor="w",
                         font=font(max(int(6 * k), 6), True), fill=frame)
        # etichette (es. "BOT", "★", "giocabile"), in basso a sinistra
        bx = 9 * k
        by = h - 22 * k
        for text, color in self.badges:
            tw = int(self.tk.call("font", "measure", font(8, True), text)) + 10
            self.create_rectangle(bx, by - 16, bx + tw, by, fill=color, outline="#111")
            self.create_text(bx + tw / 2, by - 8, text=text, font=font(8, True), fill="#111")
            bx += tw + 3


def zoom_card(widget, face: CardFace, extra: str = "") -> None:
    """La carta in grande, in una finestrella (con il testo completo)."""
    top = tk.Toplevel(widget)
    top.title(face.name)
    top.configure(bg=BG)
    top.transient(widget.winfo_toplevel())
    big = CardView(top, face, scale=1.8)
    big.pack(padx=12, pady=(12, 6))
    full = [f"Richiede {face.requirement}"] if face.requirement else []
    full += face.lines
    if extra:
        full.append(extra)
    msg = tk.Message(top, text="\n".join(full), width=int(CARD_W * 1.8), bg=BG, fg=TEXT, font=font(10))
    msg.pack(padx=12, pady=(0, 6))
    button(top, "Chiudi", top.destroy).pack(pady=(0, 12))
    top.bind("<Escape>", lambda e: top.destroy())


# --- Riquadri scorrevoli -------------------------------------------------------

class ScrollFrame(tk.Frame):
    """Un riquadro con contenuto scorrevole (orizzontale o verticale).
    Metti i widget dentro .inner."""

    def __init__(self, parent, horizontal: bool = False, height: int | None = None,
                 width: int | None = None, bg: str = BG):
        super().__init__(parent, bg=bg)
        self.horizontal = horizontal
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, height=height, width=width)
        orient = "horizontal" if horizontal else "vertical"
        self.bar = ttk.Scrollbar(self, orient=orient,
                                 command=self.canvas.xview if horizontal else self.canvas.yview)
        if horizontal:
            self.canvas.configure(xscrollcommand=self.bar.set)
            self.canvas.pack(side="top", fill="both", expand=True)
            self.bar.pack(side="bottom", fill="x")
        else:
            self.canvas.configure(yscrollcommand=self.bar.set)
            self.bar.pack(side="right", fill="y")
            self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._update)
        if not horizontal:
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._window, width=e.width))
        for widget in (self.canvas, self.inner):
            widget.bind("<Enter>", self._bind_wheel)
            widget.bind("<Leave>", self._unbind_wheel)

    def _update(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _wheel(self, event) -> None:
        delta = -1 if (getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4) else 1
        if self.horizontal:
            self.canvas.xview_scroll(delta * 2, "units")
        else:
            self.canvas.yview_scroll(delta * 2, "units")

    def _bind_wheel(self, _event) -> None:
        self.canvas.bind_all("<MouseWheel>", self._wheel)
        self.canvas.bind_all("<Button-4>", self._wheel)
        self.canvas.bind_all("<Button-5>", self._wheel)

    def _unbind_wheel(self, _event) -> None:
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def clear(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)


class Tooltip:
    """Un suggerimento che compare passando sopra a un widget."""

    def __init__(self, widget, text: str):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _event=None) -> None:
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, bg="#fffbe8", fg="#222", font=font(9), justify="left",
                 wraplength=380, relief="solid", bd=1, padx=6, pady=4).pack()

    def hide(self, _event=None) -> None:
        if self.tip:
            self.tip.destroy()
            self.tip = None
