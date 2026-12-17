"""Prove del resoconto anonimo (opzione --anonimo).

Caso usato: esempi/contributivo_puro.toml, dati inventati. "Esempio contributivo", nata il
20/04/1962, 1 figlio: la vecchiaia matura il 20/07/2029, cioè nel giorno del compleanno.
"""

import json
from pathlib import Path

from mariapensioni.cli import main

ESEMPIO = Path(__file__).parent.parent / "esempi" / "contributivo_puro.toml"
DATA = ["--data-elaborazione", "2026-12-17"]


def test_testo_anonimo(capsys):
    assert main(["calcola", str(ESEMPIO), "--anonimo", *DATA]) == 0
    uscita = capsys.readouterr().out
    assert "Esempio contributivo" not in uscita  # nome
    assert "20/04/1962" not in uscita  # data di nascita
    assert "20/07/2029" not in uscita  # giorno di maturazione = giorno del compleanno
    assert "Maturazione: 07/2029" in uscita  # mese e anno restano
    assert "64 anni e 7 mesi alla data di elaborazione" in uscita  # l'età resta
    assert "Decorrenza: 01/08/2029" in uscita  # la decorrenza resta


def test_json_anonimo(capsys):
    assert main(["calcola", str(ESEMPIO), "--json", "--anonimo", *DATA]) == 0
    testo = capsys.readouterr().out
    dati = json.loads(testo)
    assert dati["anonimo"] is True
    assert dati["caso"]["nome"] is None
    assert dati["caso"]["data_nascita"] is None
    assert dati["caso"]["date_nascita_figli"] == []
    assert dati["caso"]["numero_figli"] == 1
    assert dati["eta_alla_elaborazione_mesi"] == 64 * 12 + 7
    assert dati["esiti"][0]["data_maturazione"] == "2029-07"
    for vietato in ("Esempio contributivo", "1962-04-20", "20/04/1962", "2029-07-20", "20/07/2029"):
        assert vietato not in testo


def test_date_di_legge_restano_intere():
    from mariapensioni.anonimo import senza_giorno

    # nato il 20: si toglie il giorno del compleanno, non le date di legge
    assert senza_giorno("matura il 20/07/2029, primo contributo dopo il 31/12/1995", 20) == (
        "matura il 07/2029, primo contributo dopo il 31/12/1995"
    )
    # nato il 31: a giugno compie gli anni il 30
    assert senza_giorno("matura il 30/06/2029", 31) == "matura il 06/2029"
    assert senza_giorno("matura il 30/06/2029", 15) == "matura il 30/06/2029"


def test_senza_opzione_i_dati_restano(capsys):
    # Senza --anonimo il resoconto per l'operatore resta completo.
    assert main(["calcola", str(ESEMPIO), *DATA]) == 0
    uscita = capsys.readouterr().out
    assert "Esempio contributivo" in uscita
    assert "nato/a il 20/04/1962, 64 anni e 7 mesi" in uscita
    assert "Maturazione: 20/07/2029" in uscita
