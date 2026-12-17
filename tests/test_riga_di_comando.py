"""Prove della riga di comando sui casi della cartella esempi."""

import json
from pathlib import Path

from mariapensioni.cli import main

ESEMPI = Path(__file__).parent.parent / "esempi"


def test_esempio_contributivo(capsys):
    codice = main(["calcola", str(ESEMPI / "contributivo_puro.toml"), "--data-elaborazione", "2026-12-17"])
    uscita = capsys.readouterr().out
    assert codice == 0
    assert "VERIFICA DEL DIRITTO" in uscita
    assert "Pensione di vecchiaia" in uscita
    # Il nome del programma deve stare in testa e in fondo al resoconto.
    righe = uscita.strip().splitlines()
    assert "mariaPensioni" in righe[1]
    assert "mariaPensioni" in righe[-1] and "Maria Linciano" in righe[-1]


def test_esempio_misto_in_json(capsys):
    codice = main(["calcola", str(ESEMPI / "sistema_misto.toml"), "--json", "--data-elaborazione", "2026-12-17"])
    dati = json.loads(capsys.readouterr().out)
    assert codice == 0
    assert dati["esiti"][0]["codice"] == "vecchiaia"
    assert dati["programma"]["nome"] == "mariaPensioni"


def test_donazioni_solo_nell_aiuto(capsys):
    # Il link per le donazioni sta nell'aiuto, mai nei resoconti: vanno agli assistiti.
    import pytest

    with pytest.raises(SystemExit):
        main(["--help"])
    assert "paypal.me" in capsys.readouterr().out
    for opzioni in ([], ["--json"], ["--dettaglio"]):
        main(["calcola", str(ESEMPI / "sistema_misto.toml"), *opzioni])
        assert "paypal" not in capsys.readouterr().out.lower()


def test_file_inesistente(capsys):
    assert main(["calcola", "non_esiste.toml"]) == 2
