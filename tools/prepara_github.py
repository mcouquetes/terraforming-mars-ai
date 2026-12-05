"""Prepara la copia del progetto da caricare su GitHub.

Uso (dalla cartella del progetto):
    python tools/prepara_github.py            # crea ..\\terraforming-mars-ai-github

La copia pubblica NON contiene le parti per giocare una partita intera contro le IA
(play.py e il riquadro "Gioca contro l'IA" della finestra): il progetto deve servire a
studiare il gioco e ad affiancare il gioco ufficiale, non a sostituirlo. Restano fuori
anche i risultati delle tue partite (risultati/) e i file temporanei.
Nel README spariscono le righe "python play.py ..." e i pezzi tra
<!-- privato --> e <!-- /privato -->.
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE_FILES = {"play.py", "tm_sim/gui/play_box.py"}
SKIPPED_DIRS = {"risultati", "__pycache__", ".pytest_cache", ".ruff_cache", ".git", ".venv", "venv",
                "terraforming-mars-ai", "terraforming-mars-ai-github"}
SKIPPED_SUFFIXES = {".pyc", ".tmp", ".zip"}


def public_readme(text: str) -> str:
    text = re.sub(r"<!-- privato -->.*?<!-- /privato -->\n?", "", text, flags=re.S)
    lines = [line for line in text.split("\n")
             if not line.startswith("python play.py") and not line.startswith("play.py ")]
    return "\n".join(lines)


def public_pyproject(text: str) -> str:
    return text.replace('"play", ', "")


def files_to_copy(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIPPED_DIRS for part in rel.parts[:-1]) or (path.is_dir() and rel.name in SKIPPED_DIRS):
            continue
        if path.is_dir() or path.suffix in SKIPPED_SUFFIXES or rel.as_posix() in PRIVATE_FILES:
            continue
        yield path, rel


def export(destination: Path) -> int:
    if destination.exists():
        # Svuota la cartella ma tiene .git: così può essere la copia di GitHub Desktop.
        for child in destination.iterdir():
            if child.name == ".git":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    count = 0
    for path, rel in files_to_copy(ROOT):
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == "README.md":
            target.write_text(public_readme(path.read_text(encoding="utf-8")), encoding="utf-8")
        elif rel.as_posix() == "pyproject.toml":
            target.write_text(public_pyproject(path.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            shutil.copy2(path, target)
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepara la copia pubblica per GitHub.")
    parser.add_argument("--cartella", type=Path, default=ROOT.parent / "terraforming-mars-ai-github",
                        help="dove crearla (viene svuotata e rifatta, tranne .git: può essere "
                             "la cartella di GitHub Desktop)")
    args = parser.parse_args()
    count = export(args.cartella)
    print(f"Copia pubblica pronta: {args.cartella} ({count} file).")
    print("Senza: " + ", ".join(sorted(PRIVATE_FILES)) + ", risultati/.")


if __name__ == "__main__":
    main()
