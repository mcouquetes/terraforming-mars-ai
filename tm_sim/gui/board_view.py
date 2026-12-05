"""La mappa di Marte disegnata: caselle esagonali, tessere, bonus.

Le caselle dove puoi piazzare la tessera in attesa sono evidenziate e cliccabili.
"""

from __future__ import annotations

import math
import tkinter as tk

from tm_sim.board import Bonus, SpaceType, TileType
from tm_sim.gui.widgets import BG, MUTED, SELECT, TEXT, darken, font

LAND = "#b8673f"
LAND_VOLCANIC = "#9c4f33"
OCEAN_SPACE = "#5f8fb0"
OCEAN_TILE = "#1f5d93"
GREENERY = "#3f8f45"
CITY = "#5b5e66"
SPECIAL = "#7a4a2e"

SPECIAL_CODES = {
    TileType.CAPITAL: "Cap", TileType.COMMERCIAL_DISTRICT: "Com", TileType.ECOLOGICAL_ZONE: "Eco",
    TileType.LAVA_FLOWS: "Lav", TileType.MINING_AREA: "Min", TileType.MINING_RIGHTS: "Min",
    TileType.MOHOLE_AREA: "Moh", TileType.NATURAL_PRESERVE: "Nat", TileType.NUCLEAR_ZONE: "Nuc",
    TileType.RESTRICTED_AREA: "Res", TileType.INDUSTRIAL_CENTER: "Ind",
}


class BoardView(tk.Canvas):
    def __init__(self, parent, on_click=None, radius: int = 30, on_info=None):
        self.r = radius
        hex_w = math.sqrt(3) * radius
        width = int(9 * hex_w + 40)
        height = int(radius * (1.5 * 8 + 2) + 70)
        super().__init__(parent, width=width, height=height, bg=BG, highlightthickness=0)
        self.on_click = on_click
        self.on_info = on_info          # clic su una tessera già posata
        self.targets: set[str] = set()
        self.tiled: set[str] = set()
        self._bound: set[str] = set()
        self.positions: dict[str, tuple[float, float]] = {}

    def _hex(self, cx: float, cy: float, r: float) -> list[float]:
        pts = []
        for i in range(6):
            ang = math.pi / 6 + i * math.pi / 3
            pts += [cx + r * math.cos(ang), cy + r * math.sin(ang)]
        return pts

    def draw(self, board, colors: dict[str, str], targets: set[str] | None = None,
             last_space: str | None = None) -> None:
        self.delete("all")
        self.targets = set(targets or ())
        self.tiled: set[str] = set()
        r = self.r
        hex_w = math.sqrt(3) * r
        rows = board.rows()
        longest = max(len(row) for row in rows)
        x0, y0 = 20 + hex_w / 2, 20 + r
        for i, row in enumerate(rows):
            indent = (longest - len(row)) * hex_w / 2
            for j, space in enumerate(row):
                cx = x0 + indent + j * hex_w
                cy = y0 + i * 1.5 * r
                self._space(space, cx, cy, colors, last_space)
        # le caselle fuori da Marte, in basso
        off = [s for s in board.spaces.values() if not s.on_mars]
        y = y0 + len(rows) * 1.5 * r + 8
        for k, space in enumerate(off):
            cx = 20 + hex_w / 2 + k * (hex_w + 90)
            self._space(space, cx, y, colors, last_space, small=True)
            self.create_text(cx + r, y, text=space.id.capitalize(), anchor="w", fill=MUTED, font=font(9))

    def _space(self, space, cx, cy, colors, last_space, small: bool = False) -> None:
        r = self.r * (0.75 if small else 1.0)
        tile = space.tile
        if tile is TileType.OCEAN:
            fill = OCEAN_TILE
        elif tile is TileType.GREENERY:
            fill = GREENERY
        elif tile in (TileType.CITY, TileType.CAPITAL):
            fill = CITY
        elif tile is not None:
            fill = SPECIAL
        elif space.type is SpaceType.OCEAN:
            fill = OCEAN_SPACE
        elif space.type is SpaceType.OFF_MAP:
            fill = "#3a3340"
        else:
            fill = LAND_VOLCANIC if space.volcanic else LAND
        target = space.id in self.targets
        outline, width = ("#2a1a14", 1)
        if target:
            outline, width = (SELECT, 3)
        tag = f"s:{space.id}"
        self.positions[space.id] = (cx, cy)
        self.create_polygon(self._hex(cx, cy, r - 1.5), fill=fill, outline=outline, width=width,
                            tags=(tag,))
        owner = space.owner
        if tile is None:
            self._bonuses(space, cx, cy, r, tag)
            if space.reserved and not small:
                self.create_text(cx, cy + r * 0.55, text=space.reserved[:10], fill="#f6e6da",
                                 font=font(6), tags=(tag,))
            if space.claimed_by:
                self.create_text(cx, cy - r * 0.55, text=f"riserv. {space.claimed_by}", fill="#fff",
                                 font=font(6), tags=(tag,))
            if space.volcanic and not small:
                self.create_polygon(cx + r * 0.45, cy - r * 0.62, cx + r * 0.62, cy - r * 0.32,
                                    cx + r * 0.28, cy - r * 0.32, fill="#5a2a18", outline="", tags=(tag,))
        elif tile is TileType.OCEAN:
            for dy in (-0.2, 0.15):
                self.create_line(cx - r * 0.5, cy + r * dy, cx - r * 0.15, cy + r * dy - 4,
                                 cx + r * 0.15, cy + r * dy, cx + r * 0.5, cy + r * dy - 4,
                                 fill="#a9d4f5", smooth=True, width=2, tags=(tag,))
        elif tile is TileType.GREENERY:
            self.create_polygon(cx, cy - r * 0.55, cx - r * 0.4, cy + r * 0.2, cx + r * 0.4, cy + r * 0.2,
                                fill="#6cc46f", outline="", tags=(tag,))
            self.create_rectangle(cx - 2, cy + r * 0.2, cx + 2, cy + r * 0.38, fill="#4b2e1a", outline="",
                                  tags=(tag,))
        elif tile in (TileType.CITY, TileType.CAPITAL):
            for dx, top in ((-0.38, -0.2), (-0.08, -0.5), (0.22, -0.32)):
                self.create_rectangle(cx + r * dx, cy + r * top, cx + r * (dx + 0.26), cy + r * 0.4,
                                      fill="#d9dbe0", outline="", tags=(tag,))
            if tile is TileType.CAPITAL:
                self.create_text(cx, cy + r * 0.62, text="Capital", fill="#fff", font=font(6, True), tags=(tag,))
        else:
            self.create_text(cx, cy, text=SPECIAL_CODES.get(tile, "?"), fill="#fff", font=font(9, True),
                             tags=(tag,))
        if owner and tile is not TileType.OCEAN:
            color = colors.get(owner, "#ccc")
            self.create_oval(cx + r * 0.32, cy + r * 0.3, cx + r * 0.66, cy + r * 0.64, fill=color,
                             outline="#111", tags=(tag,))
        if space.id == last_space:
            self.create_oval(cx - r * 0.95, cy - r * 0.95, cx + r * 0.95, cy + r * 0.95,
                             outline="#ffffff", width=2, dash=(4, 3), tags=(tag,))
        if tile is not None:
            self.tiled.add(space.id)
        if space.id not in self._bound:            # i collegamenti dei tag restano tra un disegno e l'altro
            self._bound.add(space.id)
            self.tag_bind(tag, "<Button-1>", lambda e, sid=space.id: self._clicked(sid))
            self.tag_bind(tag, "<Enter>", lambda e, sid=space.id: self.configure(
                cursor="hand2" if sid in self.targets or sid in self.tiled else "arrow"))
            self.tag_bind(tag, "<Leave>", lambda e: self.configure(cursor="arrow"))

    def _clicked(self, space_id: str) -> None:
        """Clic su una casella: piazzi lì (se è una casella possibile) oppure, su una
        tessera già posata, scopri chi l'ha messa, quando e come."""
        if space_id in self.targets:
            if self.on_click:
                self.on_click(space_id)
        elif space_id in self.tiled and self.on_info:
            self.on_info(space_id)

    def _bonuses(self, space, cx, cy, r, tag) -> None:
        icons = list(space.bonuses)
        if not icons:
            return
        size = r * 0.26
        total = len(icons) * (2 * size + 3) - 3
        x = cx - total / 2 + size
        for bonus in icons:
            if bonus is Bonus.STEEL:
                self.create_rectangle(x - size, cy - size, x + size, cy + size, fill="#8a5a2c",
                                      outline="#3a2410", tags=(tag,))
            elif bonus is Bonus.TITANIUM:
                self.create_polygon(x, cy - size, x + size, cy, x, cy + size, x - size, cy,
                                    fill="#2a2a30", outline="#ddd", tags=(tag,))
            elif bonus is Bonus.PLANT:
                self.create_oval(x - size, cy - size * 0.6, x + size, cy + size * 0.6, fill="#7fd36f",
                                 outline="#2c5f22", tags=(tag,))
            elif bonus is Bonus.CARD:
                self.create_rectangle(x - size * 0.7, cy - size, x + size * 0.7, cy + size, fill="#f4f0e6",
                                      outline="#555", tags=(tag,))
            x += 2 * size + 3


class GlobalsView(tk.Canvas):
    """Temperatura, ossigeno e oceani: tre barre."""

    def __init__(self, parent, width: int = 520, bg: str = BG):
        super().__init__(parent, width=width, height=34, bg=bg, highlightthickness=0)
        self.bg = bg

    def draw(self, temperature: int, oxygen: int, oceans: int) -> None:
        from tm_sim.state import MAX_OCEANS, MAX_OXYGEN, MAX_TEMPERATURE, MIN_TEMPERATURE
        self.delete("all")
        bars = [("Temperatura", f"{temperature:+d}°C", (temperature - MIN_TEMPERATURE) /
                 (MAX_TEMPERATURE - MIN_TEMPERATURE), "#e0703a"),
                ("Ossigeno", f"{oxygen}%", oxygen / MAX_OXYGEN, "#5fb36a"),
                ("Oceani", f"{oceans}/{MAX_OCEANS}", oceans / MAX_OCEANS, "#3f87c6")]
        w = int(self["width"]) // 3
        for i, (name, value, share, color) in enumerate(bars):
            x = i * w + 4
            self.create_text(x, 9, text=f"{name} {value}", anchor="w", fill=TEXT, font=font(9, True))
            self.create_rectangle(x, 20, x + w - 14, 30, fill="#3a2e33", outline="")
            self.create_rectangle(x, 20, x + (w - 14) * max(0.0, min(1.0, share)), 30, fill=color,
                                  outline="")
            if share >= 1:
                self.create_text(x + w - 18, 25, text="✓", anchor="e", fill="#fff", font=font(8, True))
