"""Solo gli esempi fittizi distribuiti con il programma."""
from datetime import date
import json
from pathlib import Path

import pytest

from mariapensioni.cli import main
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.prospetto import salva_pdf
from mariapensioni.simulazione import simula

pytest.importorskip("reportlab")
PdfReader = pytest.importorskip("pypdf").PdfReader
ESEMPI = Path(__file__).resolve().parents[1] / "esempi"
DATA = "2026-04-01"


def leggi(pdf):
    return [p.extract_text() for p in PdfReader(pdf).pages]


@pytest.mark.parametrize("caso", sorted(ESEMPI.glob("*.toml")), ids=lambda p: p.stem)
def test_pdf_cli(caso, tmp_path, capsys):
    pdf = tmp_path / "prospetto città.pdf"
    args = ["calcola", str(caso), "--anonimo", "--data-elaborazione", DATA, "--json"]
    assert main(args + ["--pdf", str(pdf)]) == 0
    dati = json.loads(capsys.readouterr().out)
    assert main(args) == 0
    assert dati == json.loads(capsys.readouterr().out)
    pagine = leggi(pdf)
    assert all("PROSPETTO ANONIMO" in p for p in pagine)
    c = leggi_caso(caso)
    testo = " ".join(pagine)
    assert c.nome not in testo
    for data in [c.data_nascita, *c.date_nascita_figli]:
        assert data.isoformat() not in testo and data.strftime("%d/%m/%Y") not in testo
    if caso.stem == "cumulo":
        assert len(pagine) == 3
        assert "684,23" in pagine[0] and "01/05/2026" in pagine[0]
        assert "Maturazione   03/2026" in pagine[0]
        assert "96.059,13" in testo and "61.151,80" in testo
        assert "solo il diritto" in testo
        assert len(dati["esiti_cumulo"][0]["importo"]["dettaglio_contributivo"]) == 2
    if caso.stem == "misto_con_computo":
        assert "irrevocabile" in testo and "Computo GS" in testo


def test_errori_cli(tmp_path, capsys):
    pdf = tmp_path / "esistente.pdf"
    pdf.write_bytes(b"conservare")
    for percorso in (pdf, tmp_path / "non_pdf.txt", tmp_path / "assente" / "caso.pdf"):
        assert main(["calcola", str(ESEMPI / "cumulo.toml"), "--pdf", str(percorso)]) == 2
        messaggi = capsys.readouterr()
        assert "Errore PDF" in messaggi.err and not messaggi.out
    assert pdf.read_bytes() == b"conservare"
    assert not (tmp_path / "non_pdf.txt").exists()


def test_importo_assente_non_diventa_zero(tmp_path):
    c = leggi_caso(ESEMPI / "cumulo.toml")
    c.anni_incompleti_gs = [2025]
    r = simula(c, Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    pagine = leggi(salva_pdf(r, tmp_path / "incompleto.pdf"))
    assert "Non calcolato" in pagine[0] and "684,23" not in pagine[0]
    assert "GS 2025" in pagine[1]
    r.esiti = []
    r.esiti_cumulo = []
    assert "Da verificare" in leggi(salva_pdf(r, tmp_path / "senza-date.pdf"))[0]


def test_mcp_pdf(tmp_path):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    pdf = tmp_path / "prospetto.pdf"
    caso = str(ESEMPI / "cumulo.toml")
    risposta = calcola_pensione(caso, data_elaborazione=DATA, pdf=str(pdf))
    dati = json.loads(risposta)
    assert dati["anonimo"] and Path(dati["pdf"]) == pdf
    assert "dettaglio_contributivo" not in risposta
    assert "684,23" in leggi(pdf)[0]
    assert calcola_pensione(caso, pdf=str(pdf)).startswith("Errore PDF")


def test_senza_reportlab(monkeypatch, tmp_path, capsys):
    import sys
    monkeypatch.setitem(sys.modules, "reportlab.lib.colors", None)
    args = ["calcola", str(ESEMPI / "cumulo.toml"), "--sintesi"]
    pdf = tmp_path / "senza.pdf"
    assert main(args + ["--pdf", str(pdf)]) == 2
    assert ".[pdf]" in capsys.readouterr().err and not pdf.exists()
    assert main(args) == 0


def test_metadati_e_paginazione(tmp_path):
    c = leggi_caso(ESEMPI / "misto_con_computo.toml")
    c.nome = "Segnaposto" * 100
    r = simula(c, Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    r.avvisi += [f"Verifica {n} " + "testo di esempio " * 12 for n in range(60)]
    pdf = salva_pdf(r, tmp_path / "lungo.pdf")
    documento = PdfReader(pdf)
    assert "Segnaposto" not in str(documento.metadata)
    assert c.data_nascita.isoformat() not in str(documento.metadata)
    pagine = leggi(pdf)
    assert "Verifica 59" in " ".join(pagine)
    assert all(f"Pagina {n}" in p for n, p in enumerate(pagine, 1))
    assert len(pagine) > 5
