"""L'anatomia dei punti: le fonti sommano al punteggio, e l'analisi gira."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import anatomia  # noqa: E402


def test_points_by_source_add_up_and_types_are_found():
    rows = anatomia.play_chunk(([11, 12, 13, 14, 15, 16], 4, "regole"))
    assert len(rows) == 24
    for row in rows:
        assert sum(row[s] for s in anatomia.SOURCES) == row["punti"]
    assert abs(sum(r["vince"] for r in rows) - 6) < 1e-9
    report = anatomia.analyse(rows, 4, 3)
    assert set(report["miscela"]["vincitori"]) == set(anatomia.GROUPS)
    assert len(report["tipi"]) == 3
