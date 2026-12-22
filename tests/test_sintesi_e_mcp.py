"""Prove della sintesi compatta e del server MCP (uso da parte di un'IA)."""

import json
from pathlib import Path

import pytest

from mariapensioni.cli import main

ESEMPI = Path(__file__).parent.parent / "esempi"
MISTO = str(ESEMPI / "sistema_misto.toml")
DATA = ["--data-elaborazione", "2026-12-17"]


def test_sintesi_compatta(capsys):
    assert main(["calcola", MISTO, "--sintesi", "--anonimo", *DATA]) == 0
    sintesi = capsys.readouterr().out
    assert main(["calcola", MISTO, "--json", "--anonimo", *DATA]) == 0
    completo = capsys.readouterr().out
    dati = json.loads(sintesi)
    vecchiaia = dati["esiti"][0]
    assert vecchiaia["lordo_mensile_13"] == 2109.07
    assert vecchiaia["decorrenza"] == "2029-01-01"
    assert dati["posizione"]["sistema"] == "misto"
    assert len(sintesi) < len(completo) / 3  # molti meno token del JSON completo
    assert "Esempio misto" not in sintesi and "1961-09-12" not in sintesi  # anonimo


def test_server_mcp_anonimo_di_base():
    pytest.importorskip("mcp")  # il server è facoltativo: pip install -e ".[mcp]"
    from mariapensioni.server_mcp import calcola_pensione

    risultato = calcola_pensione(MISTO, data_elaborazione="2026-12-17")
    dati = json.loads(risultato)
    assert dati["anonimo"] is True
    assert "Esempio misto" not in risultato
    assert dati["esiti"][0]["lordo_mensile_13"] == 2109.07
    assert calcola_pensione("non_esiste.toml").startswith("Errore")
    assert "mariaPensioni" in calcola_pensione(MISTO, formato="testo", data_elaborazione="2026-12-17")


@pytest.mark.parametrize("formato", ["csv", "", "formato_riservato"])
def test_formato_ia_non_valido(formato, tmp_path):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    pdf = tmp_path / "non_creare.pdf"
    esito = calcola_pensione(MISTO, formato=formato, pdf=str(pdf))
    assert esito.startswith("Errore") and "sintesi" in esito and not pdf.exists()


def test_errore_file_anonimo_non_rivela_percorso(tmp_path):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    mancante = str(tmp_path / "RISERVATO.toml")
    esito = calcola_pensione(mancante)
    assert esito.startswith("Errore") and "RISERVATO" not in esito
    assert "RISERVATO" in calcola_pensione(mancante, anonimo=False)


def test_errore_pdf_anonimo_non_rivela_percorso(tmp_path):
    pytest.importorskip("mcp")
    pytest.importorskip("reportlab")
    from mariapensioni.server_mcp import calcola_pensione

    esito = calcola_pensione(MISTO, pdf=str(tmp_path / "RISERVATO" / "prova.pdf"))
    assert esito.startswith("Errore PDF") and "RISERVATO" not in esito


def test_data_ia_non_valida_non_ripetuta():
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    esito = calcola_pensione(MISTO, data_elaborazione="RISERVATO")
    assert esito.startswith("Errore") and "AAAA-MM-GG" in esito and "RISERVATO" not in esito
