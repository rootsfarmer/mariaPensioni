"""Confronto fra terminale, JSON per le IA e prima pagina del PDF."""
from datetime import date
import json
from pathlib import Path

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cli import main
from mariapensioni.date_utils import formatta_euro
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.simulazione import simula

ESEMPI = Path(__file__).resolve().parents[1] / "esempi"
DATA = "2026-04-01"
IPOTESI = Ipotesi(data_elaborazione=date.fromisoformat(DATA))


def comando(nome, *extra):
    return ["calcola", str(ESEMPI / f"{nome}.toml"), "--data-elaborazione", DATA, "--anonimo", *extra]


@pytest.mark.parametrize("file", sorted(ESEMPI.glob("*.toml")), ids=lambda f: f.stem)
def test_confronto_sugli_esempi(file, capsys):
    assert main(comando(file.stem, "--opzioni")) == 0
    testo = capsys.readouterr().out
    dati = json.loads(testo)
    c = leggi_caso(file)
    assert c.nome not in testo and c.data_nascita.isoformat() not in testo
    assert dati["anonimo"] and dati["data_elaborazione"] == DATA
    righe = dati["opzioni"]
    date_uscita = [r["decorrenza"] for r in righe]
    assert date_uscita and date_uscita == sorted(date_uscita)
    assert all(not r["maturazione"] or len(r["maturazione"]) == 7 for r in righe)
    assert "retribuzioni" not in dati and "dettaglio_contributivo" not in testo
    assert main(comando(file.stem)) == 0
    rapporto = capsys.readouterr().out
    assert rapporto.index("OPZIONI DI PENSIONAMENTO") < rapporto.index("POSIZIONE")
    quadro = rapporto.split("POSIZIONE")[0]
    for riga in righe:
        assert date.fromisoformat(riga["decorrenza"]).strftime("%d/%m/%Y") in quadro
        if riga["lordo_mensile_13"] is None:
            assert riga["lordo_annuo"] is None and riga["motivo_senza_importo"]
        else:
            assert formatta_euro(riga["lordo_mensile_13"]) in quadro
            assert formatta_euro(riga["lordo_annuo"]) in quadro
    if file.stem == "cumulo":
        prima, seconda = righe[:2]
        assert prima["lordo_annuo"] == 8894.99
        assert prima["lordo_mensile_13"] == 684.23
        esito = next(e for e in simula(c, IPOTESI).esiti_cumulo if e.nome == seconda["prestazione"])
        assert esito.codice.startswith("totalizzazione")
        if esito.importo is None:
            assert seconda["lordo_mensile_13"] is None and seconda["motivo_senza_importo"]
        else:
            assert seconda["lordo_mensile_13"] == round(esito.importo.lordo_mensile_13, 2)
            assert seconda["lordo_annuo"] == round(esito.importo.lordo_annuo, 2)
        assert any("Preventivo" in s["esito"] for s in dati["senza_decorrenza"])
    if file.stem == "misto_con_computo":
        assert any("Computo GS" in r["gruppo"] for r in righe)
    if file.stem == "sistema_misto":
        assert any("Opzione contributiva" in r["gruppo"] for r in righe)


def test_quadro_ia_uguale_al_terminale(capsys):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    assert main(comando("cumulo", "--opzioni")) == 0
    dati = json.loads(capsys.readouterr().out)
    risposta = calcola_pensione(str(ESEMPI / "cumulo.toml"), formato="opzioni", data_elaborazione=DATA)
    assert dati == json.loads(risposta) and "opzioni" in dati


def test_stesse_cifre_con_pdf(tmp_path, capsys):
    pytest.importorskip("reportlab")
    reader = pytest.importorskip("pypdf").PdfReader
    pdf = tmp_path / "confronto.pdf"
    assert main(comando("sistema_misto", "--opzioni", "--pdf", str(pdf))) == 0
    dati = json.loads(capsys.readouterr().out)
    prima = reader(pdf).pages[0].extract_text()
    for r in dati["opzioni"]:
        for campo in ("lordo_mensile_13", "lordo_annuo"):
            assert formatta_euro(r[campo]).split()[0] in prima


def test_segnala_le_stime_parziali_anche_nel_quadro():
    from mariapensioni.opzioni import confronto

    c = leggi_caso(ESEMPI / "cumulo.toml")
    c.anni_incompleti_cumulo = [2010]
    dati = confronto(anonimizza(simula(c, IPOTESI)))
    assert dati["anni_fpld_da_verificare"] == [2010]
    assert any(r.get("da_verificare") and r["gruppo"] == "FPLD" for r in dati["opzioni"])
    assert "2010" in dati["opzioni"][0]["motivo_senza_importo"]


def test_senza_decorrenze_non_inventare_importi():
    from mariapensioni.opzioni import confronto

    r = simula(leggi_caso(ESEMPI / "sistema_misto.toml"), IPOTESI)
    for e in r.esiti:
        e.decorrenza = None
        e.esito = "da verificare"
    dati = confronto(r)
    assert not dati["opzioni"] and dati["senza_decorrenza"]
    assert all("lordo_annuo" not in s for s in dati["senza_decorrenza"])
