"""Parametri di proiezione da terminale e da MCP, solo per esempi inventati."""
import json
from pathlib import Path

import pytest

from mariapensioni.cli import main

ESEMPIO = str(Path(__file__).resolve().parents[1] / "esempi" / "sistema_misto.toml")
BASE = ["calcola", ESEMPIO, "--anonimo", "--data-elaborazione", "2026-12-17"]
IPOTESI = ["--tasso-futuro", "2.75", "--inflazione", "-0.25"]


@pytest.mark.parametrize("opzione", ["tasso-futuro", "inflazione"])
@pytest.mark.parametrize("valore", ["nan", "inf", "-inf", "-100", "-110"])
def test_ipotesi_non_valida(opzione, valore, tmp_path, capsys):
    pdf = tmp_path / "non_creare.pdf"
    assert main([*BASE, f"--{opzione}={valore}", "--json", "--pdf", str(pdf)]) == 2
    esito = capsys.readouterr()
    assert not esito.out and opzione in esito.err and not pdf.exists()


def test_stesse_ipotesi_in_json_e_sintesi(capsys):
    assert main([*BASE, *IPOTESI, "--json"]) == 0
    completo = json.loads(capsys.readouterr().out)
    assert main([*BASE, *IPOTESI, "--sintesi"]) == 0
    sintesi = json.loads(capsys.readouterr().out)
    for campo in ("tasso_capitalizzazione_futuro", "inflazione_futura"):
        assert sintesi["ipotesi"][campo] == completo["ipotesi"][campo]
    assert sintesi["ipotesi"]["tasso_capitalizzazione_futuro"] == 0.0275
    assert sintesi["ipotesi"]["inflazione_futura"] == -0.0025
    assert sintesi["esiti"][0]["lordo_mensile_13"] == round(completo["esiti"][0]["importo_mensile"], 2)


def test_ipotesi_testo_e_pdf(capsys, tmp_path):
    pytest.importorskip("reportlab")
    reader = pytest.importorskip("pypdf").PdfReader
    pdf = tmp_path / "simulazione.pdf"
    assert main([*BASE, *IPOTESI, "--pdf", str(pdf)]) == 0
    for testo in (capsys.readouterr().out, " ".join(p.extract_text() for p in reader(pdf).pages)):
        assert "inflazione -0,25%" in testo and "capitalizzazione 2,75%" in testo


def test_mcp_stesse_ipotesi(capsys):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    assert main([*BASE, *IPOTESI, "--sintesi"]) == 0
    esito = calcola_pensione(ESEMPIO, tasso_futuro=2.75, inflazione=-0.25, data_elaborazione="2026-12-17")
    assert json.loads(esito) == json.loads(capsys.readouterr().out)
    assert "ipotesi" in json.loads(esito)


@pytest.mark.parametrize("campo,valore", [("tasso_futuro", float("nan")), ("inflazione", float("inf")),
                                          ("inflazione", -100), ("tasso_futuro", True)])
def test_mcp_ipotesi_non_valida(campo, valore):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    esito = calcola_pensione(ESEMPIO, **{campo: valore})
    assert esito.startswith("Errore") and campo in esito


def test_tasso_finito_ma_proiezione_fuori_intervallo(capsys, tmp_path):
    pdf = tmp_path / "non_creare.pdf"
    assert main([*BASE, "--tasso-futuro", "1e308", "--sintesi", "--pdf", str(pdf)]) == 2
    uscita = capsys.readouterr()
    assert "fuori intervallo" in uscita.err and not uscita.out and not pdf.exists()
