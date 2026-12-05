"""La versione con le finestre: gioca contro le IA e insegna le mani iniziali.

Uso (dalla cartella del progetto):
    python gioca.py

Nel menù:
- Copilota: la tua IA gioca accanto al gioco ufficiale (per esempio su Steam).
- Mani iniziali: come insegna.py, ma con le carte da cliccare. Le lezioni vanno in
  risultati/insegnamenti.json e learn.py le mette alla prova.
- Le mie lezioni: il riassunto, e le lezioni "senza mano" (carta fortissima,
  accoppiata), come insegna.py --forte / --coppia.

Serve solo Tkinter, che è già incluso in Python per Windows e in Anaconda.
"""

from tm_sim.gui.app import main

if __name__ == "__main__":
    main()
