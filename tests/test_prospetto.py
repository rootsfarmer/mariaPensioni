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
    assert all("Prospetto anonimo" in p for p in pagine)
    assert "Opzioni di pensionamento" in pagine[0]
    assert "PRIMA DECORRENZA" not in pagine[0]
    assert sum(p.count("Verifiche prima della domanda") for p in pagine) == 1
    c = leggi_caso(caso)
    testo = " ".join(pagine)
    assert c.nome not in testo
    for data in [c.data_nascita, *c.date_nascita_figli]:
        assert data.isoformat() not in testo and data.strftime("%d/%m/%Y") not in testo
    if caso.stem == "cumulo":
        assert len(pagine) == 3
        assert "684,23" in pagine[0] and "01/05/2026" in pagine[0]
        assert "Maturazione" in pagine[0] and "03/2026" in pagine[0]
        assert "8.894,99" in pagine[0] and "Opzioni senza decorrenza" in pagine[0]
        assert pagine[0].index("Lordo mese") < pagine[0].index("684,23") < pagine[0].index("547,95")
        assert "96.059,13" in testo and "61.151,80" in testo
        tot = next(e for e in dati["esiti_cumulo"] if e["codice"] == "totalizzazione_vecchiaia")
        if "importo" in tot:
            from mariapensioni.date_utils import formatta_euro
            assert formatta_euro(tot["importo"]["lordo_mensile_13"]).split()[0] in pagine[0]
        elif "motivo_senza_importo" in tot:
            assert tot["motivo_senza_importo"] in " ".join(testo.split())
        else:
            assert "solo il diritto" in pagine[0]
        assert len(dati["esiti_cumulo"][0]["importo"]["dettaglio_contributivo"]) == 2
    if caso.stem == "misto_con_computo":
        assert "irrevocabile" in testo and "Computo GS" in testo


def test_tutte_le_opzioni_precedono_le_verifiche(tmp_path):
    from dataclasses import replace

    r = simula(leggi_caso(ESEMPI / "sistema_misto.toml"), Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    e = next(e for e in r.esiti if e.decorrenza and e.importo_opzione is not None)
    r.esiti = [replace(e, nome=f"Alternativa {n}", decorrenza=date(2030, n, 1)) for n in range(7, 0, -1)]
    testo = " ".join(leggi(salva_pdf(r, tmp_path / "confronto.pdf")))
    confronto = testo.split("Verifiche prima della domanda")[0]
    assert confronto.count("Opzione contributiva") == 7
    assert confronto.count("Lordo annuo") == 2
    assert confronto.index("01/01/2030") < confronto.index("01/07/2030")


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
    assert "GS 2025" in pagine[0]
    # Il cumulo resta in testa, il dettaglio passa alla prima stima disponibile.
    testo = " ".join(pagine[1:])
    assert "Prima opzione con importo" in testo
    assert "Contributi anno per anno" in testo
    assert "01/05/2030" in testo and "547,95" in testo
    assert "Quota contributiva della prima decorrenza" not in testo
    r.esiti = []
    r.esiti_cumulo = []
    assert "Da verificare" in leggi(salva_pdf(r, tmp_path / "senza-date.pdf"))[0]


@pytest.mark.parametrize("nome", ["cumulo", "enti_locali", "sistema_misto", "misto_con_computo"])
def test_date_tabelle_coerenti_fra_pdf_e_json(nome, tmp_path):
    from mariapensioni.report_testo import resoconto_json
    from mariapensioni.sintesi import sintesi

    r = simula(leggi_caso(ESEMPI / f"{nome}.toml"), Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    assert sintesi(r)["aggiornamenti_tabelle"] == json.loads(resoconto_json(r))["aggiornamenti_tabelle"]
    testo = " ".join(" ".join(leggi(salva_pdf(r, tmp_path / "date.pdf"))).split())
    assert "Aggiornamento delle tabelle" in testo
    for tabella, data in r.aggiornamenti_tabelle.items():
        assert tabella in testo
        assert data.strftime("%d/%m/%Y") in testo


def test_solo_diritto_senza_quote_inventate(tmp_path):
    from dataclasses import replace

    r = simula(leggi_caso(ESEMPI / "cumulo.toml"), Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    r.esiti = []
    r.esiti_cumulo = [replace(e, importo=None, motivo_senza_importo=None)
                      for e in r.esiti_cumulo if e.codice.startswith("totalizzazione")]
    testo = " ".join(leggi(salva_pdf(r, tmp_path / "solo_diritto.pdf")))
    assert "solo il diritto" in testo
    assert "Contributi anno per anno" not in testo
    assert "Totale lordo su 13 mensilità" not in testo
    assert "Calcolo della prima decorrenza" not in testo


def test_pdf_avviso_visibile_vicino_alla_stima_ordinaria(tmp_path):
    from mariapensioni.anonimo import anonimizza
    from test_importi_cumulo import caso_con_stima_ordinaria, IPOTESI

    c = caso_con_stima_ordinaria()
    c.anni_incompleti_cumulo = [2010]
    r = anonimizza(simula(c, IPOTESI))
    pagine = leggi(salva_pdf(r, tmp_path / "attenzione.pdf"))
    assert "Stima da verificare" in pagine[0]
    assert "FPLD 2010" in pagine[0]
    assert "Importi stimati su 13 mensilità" in pagine[0]


@pytest.mark.parametrize("diretto", [True, False])
def test_computo_sospeso_spiegato_una_volta(tmp_path, diretto):
    from mariapensioni.anonimo import anonimizza
    from test_importi_cumulo import caso, IPOTESI

    c = caso()
    c.settimane_gestione_separata = 104
    c.computo_gs = diretto
    c.anni_incompleti_cumulo = [2008]
    c.anni_incompleti_gs = [2024]
    r = anonimizza(simula(c, IPOTESI))
    testo = " ".join(leggi(salva_pdf(r, tmp_path / "computo.pdf")))
    assert testo.count("Computo sospeso") == 1
    assert "FPLD 2008" in testo and "GS 2024" in testo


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


def test_riquadro_anagrafico_solo_su_richiesta(tmp_path, capsys):
    caso = ESEMPI / "cumulo.toml"
    c = leggi_caso(caso)
    nascita = c.data_nascita.strftime("%d/%m/%Y")
    args = ["calcola", str(caso), "--data-elaborazione", DATA, "--sintesi", "--pdf"]
    assert main(args + [str(tmp_path / "senza.pdf")]) == 0
    assert main(args + [str(tmp_path / "con.pdf"), "--dati-anagrafici"]) == 0
    senza, con = leggi(tmp_path / "senza.pdf"), leggi(tmp_path / "con.pdf")
    assert "Nominativo" not in " ".join(senza) and nascita not in " ".join(senza)
    assert c.nome in con[0] and nascita in con[0]
    assert con[0].index(c.nome) < con[0].index("Prestazione e gestione")
    # I dati personali restano nella sola prima pagina, il resto del prospetto non cambia.
    assert not any(c.nome in p or nascita in p for p in con[1:])
    assert con[1:] == senza[1:]
    # Il nome non finisce nelle proprietà del file.
    assert c.nome not in str(PdfReader(tmp_path / "con.pdf").metadata)


@pytest.mark.parametrize("extra", [["--pdf", "x.pdf", "--anonimo"], []])
def test_dati_anagrafici_senza_anonimo_e_con_pdf(extra, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["calcola", str(ESEMPI / "cumulo.toml"), "--dati-anagrafici", *extra]) == 2
    uscita = capsys.readouterr()
    assert not uscita.out and "--dati-anagrafici" in uscita.err
    assert not list(tmp_path.iterdir())


def test_risultato_anonimo_rifiuta_i_dati_anagrafici(tmp_path):
    from mariapensioni.anonimo import anonimizza

    r = simula(leggi_caso(ESEMPI / "cumulo.toml"), Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    with pytest.raises(ValueError, match="anonimo"):
        salva_pdf(anonimizza(r), tmp_path / "x.pdf", dati_anagrafici=True)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("nome,atteso", [
    ("D'AMICÒ NICOLÒ", "D'AMICÒ NICOLÒ"), ("Časo\nProvać", "Caso Provac"), ("Časò Provać", "Casò Provac"), ("Caso\u0300 Prova", "Casò Prova"),
    ("Esempio " * 6, ("Esempio " * 6).strip()), (None, "Non indicato"),
])
def test_nomi_nel_riquadro(nome, atteso, tmp_path):
    caso = leggi_caso(ESEMPI / "cumulo.toml")
    caso.nome = nome
    r = simula(caso, Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    assert atteso in leggi(salva_pdf(r, tmp_path / "x.pdf", dati_anagrafici=True))[0]


def test_nome_lungo_su_due_righe_leggibili(tmp_path):
    caso = leggi_caso(ESEMPI / "cumulo.toml")
    caso.nome = "Zeta Esempio " * 9
    r = simula(caso, Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    corpi = []
    pagina = PdfReader(salva_pdf(r, tmp_path / "x.pdf", dati_anagrafici=True)).pages[0]
    pagina.extract_text(visitor_text=lambda t, cm, tm, font, pt: corpi.append(pt) if "Zeta" in t else None)
    assert corpi and min(corpi) >= 8.5
    assert pagina.extract_text().count("Zeta Esempio") == 9


@pytest.mark.parametrize("nome,messaggio", [("Пример", "caratteri latini"), ("Zeta Esempio " * 30, "troppo lungo"),
                                            ("W" * 80, "troppo lungo")])
def test_nome_non_scrivibile_segnalato(nome, messaggio, tmp_path):
    caso = leggi_caso(ESEMPI / "cumulo.toml")
    caso.nome = nome
    r = simula(caso, Ipotesi(data_elaborazione=date.fromisoformat(DATA)))
    with pytest.raises(ValueError, match=messaggio):
        salva_pdf(r, tmp_path / "x.pdf", dati_anagrafici=True)
    assert not list(tmp_path.iterdir())


def test_dati_anagrafici_mcp(tmp_path):
    calcola = pytest.importorskip("mariapensioni.server_mcp").calcola_pensione
    caso, pdf = str(ESEMPI / "cumulo.toml"), tmp_path / "x.pdf"
    assert calcola(caso, pdf=str(pdf), dati_anagrafici=True).startswith("Errore")
    assert calcola(caso, anonimo=False, dati_anagrafici=True).startswith("Errore")
    assert not pdf.exists()
    assert json.loads(calcola(caso, anonimo=False, pdf=str(pdf), dati_anagrafici=True))["pdf"] == str(pdf)
    assert "Nominativo" in leggi(pdf)[0]
