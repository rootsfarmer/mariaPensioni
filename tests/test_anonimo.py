"""Prove del resoconto anonimo (opzione --anonimo).

Caso usato: esempi/contributivo_puro.toml, dati inventati. "Esempio contributivo", nata il
20/04/1962, 1 figlio: la vecchiaia matura il 20/07/2029, cioè nel giorno del compleanno.
"""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cli import main
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import ContributiAnno
from mariapensioni.simulazione import simula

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


@pytest.fixture
def cumulo_con_appunti(tmp_path):
    testo = ESEMPIO.with_name("cumulo.toml").read_text(encoding="utf-8")
    testo = testo.replace('"Gestione Separata"', '"GS: RISERVATO1"')
    testo = testo.replace('gestione = "GS"', 'gestione = "RISERVATO2"', 1)
    percorso = tmp_path / "inventato.toml"
    percorso.write_text(testo, encoding="utf-8")
    return percorso


@pytest.mark.parametrize("formato", [[], ["--json"], ["--sintesi"]])
def test_appunti_nelle_gestioni(cumulo_con_appunti, formato, capsys):
    args = ["calcola", str(cumulo_con_appunti), *DATA, *formato]
    assert main(args) == 0
    assert "RISERVATO1" in capsys.readouterr().out
    assert main([*args, "--anonimo"]) == 0
    testo = capsys.readouterr().out
    assert "RISERVATO" not in testo
    assert "ETICHETTA AMBIGUA" in testo


def test_ia_senza_appunti_per_impostazione_predefinita(cumulo_con_appunti):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    testo = calcola_pensione(str(cumulo_con_appunti), data_elaborazione=DATA[1])
    assert json.loads(testo)["anonimo"] is True
    assert "RISERVATO" not in testo
    assert "ETICHETTA AMBIGUA" in testo


def test_etichetta_breve_non_altera_le_frasi():
    c = leggi_caso(ESEMPIO)
    c.altre_gestioni = ["e"]
    r = simula(c)
    a = anonimizza(replace(r, avvisi=["Controllare date e contributi"]))
    assert a.avvisi == ["Controllare date e contributi"]
    assert "Contributi anche in: GESTIONE NON RICONOSCIUTA." in str(a.verifiche)


def test_pdf_senza_appunti(cumulo_con_appunti, tmp_path):
    pytest.importorskip("reportlab")
    reader = pytest.importorskip("pypdf").PdfReader
    pdf = tmp_path / "inventato.pdf"
    assert main(["calcola", str(cumulo_con_appunti), *DATA, "--anonimo", "--pdf", str(pdf)]) == 0
    testo = " ".join(p.extract_text() for p in reader(pdf).pages)
    assert "RISERVATO" not in testo
    assert "FPLD" in testo


def test_anonimo_righe_e_avvisi():
    c = leggi_caso(ESEMPIO)
    c.date_nascita_figli = [date(1990, 3, 12)]
    c.altre_gestioni = ["CPDEL", "Gestione Separata: 52 settimane (2020-2020)", "RISERVATO: 2 settimane"]
    c.note_importazione = ["Contributi in RISERVATO: 2 settimane. Esempio contributivo "
                           "1962-04-20 20/04/1962 1990-03-12 12/03/1990"]
    c.contributi_per_anno = [ContributiAnno(anno=2020, gestione="RISERVATO")]
    c.retribuzioni[0].gestione = "RISERVATO"
    r = simula(c)
    a = anonimizza(r)
    assert a.caso.altre_gestioni[:2] == c.altre_gestioni[:2]
    for vietato in ("RISERVATO", "Esempio contributivo", "1962-04-20", "20/04/1962", "1990-03-12", "12/03/1990"):
        assert vietato not in repr(a)
    assert "Contributi in" in a.caso.note_importazione[0]
    assert a.caso.note_importazione[0] in a.avvisi
    assert c.retribuzioni[0].gestione == "RISERVATO"
    assert c.note_importazione[0] in r.avvisi
    assert anonimizza(a) == a


def test_data_errata_non_blocca_avvisi():
    r = simula(leggi_caso(ESEMPIO))
    r = replace(r, avvisi=["Controllare 25/14/2020 e 20/07/2029"])
    assert anonimizza(r).avvisi == ["Controllare 25/14/2020 e 07/2029"]
