"""Il bot valore che segue un piano: il più forte (il modello del campione decide le
mosse importanti) e il più vario (draft, acquisti, corporazione e valore delle carte
seguono il suo piano, vedi tm_sim/plans.py)."""

from __future__ import annotations

from tm_sim.plans import PlanBot
from tm_sim.value import ValueBot


class ValuePlanBot(ValueBot, PlanBot):
    """ValueBot sopra PlanBot: il modello sceglie tra le mosse candidate, le regole
    (con il piano) propongono le candidate e fanno le scelte minori."""

    name = "valore a piani"
