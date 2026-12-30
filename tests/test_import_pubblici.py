"""Estratti pubblici costruiti in memoria. Nessun file di assistiti."""

from datetime import date

import pytest

from mariapensioni.cli import main
from mariapensioni.anonimo import anonimizza
from mariapensioni.grafici import grafici_situazione
from mariapensioni.report_testo import resoconto_testo
from mariapensioni.sintesi import sintesi
from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.simulazione import simula


def riga(cassa="CPDEL", anno=2020, *, dal=None, al=None, diritto=(1, 0, 0),
         misura=(1, 0, 0), euro="32000,50", tipo="Servizio ordinario"):
    campi = ""
    for uso, servizio in (("Diritto", diritto), ("Misura", misura)):
        if servizio is not None:
            for unita, valore in zip(("Anni", "Mesi", "Giorni"), servizio):
                campo = f"{unita}ContribUtili{uso}"
                campi += f"<{campo}>{valore}</{campo}>"
    if euro is not None:
        campi += f"<RetribuzioneEuro>{euro}</RetribuzioneEuro>"
    return (f"<RigaContributiGestionePubblica><GestioneOFondo>{cassa}</GestioneOFondo>"
            f"<Dal>{dal or f'01/01/{anno}'}</Dal><Al>{al or f'31/12/{anno}'}</Al>"
            f"<TipoDiContribuzione>{tipo}</TipoDiContribuzione>{campi}</RigaContributiGestionePubblica>")


@pytest.fixture
def xml(tmp_path):
    def scrivi(righe, sesso="Femmina", ultima=None):
        campo_sesso = f"<Sesso>{sesso}</Sesso>" if sesso is not None else ""
        base = f"<UltimaRetribuzioneAnnua>{ultima}</UltimaRetribuzioneAnnua>" if ultima else ""
        percorso = tmp_path / "pubblico.xml"
        percorso.write_text(
            "<EstrattoConto><DatiAnagrafici><Nome>Prova</Nome><DataNascita>"
            "<Giorno>10</Giorno><Mese>01</Mese><Anno>1958</Anno></DataNascita>"
            f"{campo_sesso}</DatiAnagrafici><Aggiornamento><DataEmissioneEstratto>"
            "<Giorno>01</Giorno><Mese>02</Mese><Anno>2026</Anno></DataEmissioneEstratto>"
            f"</Aggiornamento><GestionePubblica>{base}<ContributiGestionePubblica>{righe}"
            "</ContributiGestionePubblica></GestionePubblica></EstrattoConto>", encoding="utf-8")
        return percorso
    return scrivi


def vecchiaia(caso):
    risultato = simula(caso, Ipotesi(data_elaborazione=date(2026, 3, 1)))
    return next(e for e in risultato.esiti if e.codice == "vecchiaia")


@pytest.mark.parametrize(("nome", "codice"), [
    ("Cassa Pensione Dipendenti Enti Locali", "CPDEL"),
    ("Cassa pensioni sanitari", "CPS"),
    ("Insegnanti di asilo (CPI)", "CPI"),
    ("Ufficiali giudiziari", "CPUG"),
    ("Dipendenti civili dello Stato", "CTPS"),
])
def test_carriera_completa_xml_e_toml(xml, nome, codice):
    percorso = xml("".join(riga(nome, a) for a in range(1984, 2026)), ultima="38.000,25")
    caso = leggi_caso(percorso)
    assert caso.gestione == codice
    assert caso.primo_contributo == date(1984, 1, 1)
    assert caso.settimane_totali == 42 * 52
    assert caso.settimane_al_1992 == 9 * 52
    assert caso.settimane_al_1994 == 11 * 52
    assert caso.settimane_al_1995 == 12 * 52
    assert caso.settimane_al_2011 == 28 * 52
    assert caso.ultima_retribuzione_annua == 38000.25
    assert caso.retribuzioni[-1].imponibile == 32000.50
    assert caso.altre_gestioni == []
    esito = vecchiaia(caso)
    assert esito.importo_mensile > 0
    assert len(esito.quote_retributive) == 2
    toml = percorso.with_suffix(".toml")
    toml.write_text(dati_in_toml(*caso_da_estratto(percorso)), encoding="utf-8")
    assert vecchiaia(leggi_caso(toml)).importo_mensile == esito.importo_mensile


@pytest.mark.parametrize("codice", ["CPDEL", "CPS", "CPI", "CPUG", "CTPS"])
def test_sigle_e_servizio_frazionario(xml, codice):
    caso = leggi_caso(xml(riga(codice.lower(), diritto=(0, 7, "2,5"), misura=(0, 6, 1))))
    assert caso.gestione == codice
    assert caso.settimane_totali == pytest.approx(212.5 * 52 / 360)
    assert caso.contributi_per_anno[0].effettive == caso.settimane_totali
    assert caso.retribuzioni[0].settimane == pytest.approx(181 * 52 / 360)


@pytest.mark.parametrize("codice", ["CPDEL", "CPS", "CPI", "CPUG", "CTPS"])
@pytest.mark.parametrize("servizio,durata", [
    ((0, 0, 1), "1 giorno"), ((0, 7, "2,5"), "7 mesi e 2,5 giorni"),
])
def test_durata_nel_resoconto(xml, codice, servizio, durata):
    caso = leggi_caso(xml(riga(codice, diritto=servizio, misura=servizio)))
    r = anonimizza(simula(caso))
    posizione = sintesi(r)["posizione"]
    assert posizione["settimane"] == caso.settimane_totali
    assert posizione["servizio_equivalente"] == durata
    testo = resoconto_testo(r)
    assert durata in testo
    if servizio == (0, 0, 1):
        assert "0,1444" in testo
        assert "0 mesi" not in next(s for s in testo.splitlines() if "Settimane al" in s)
        assert any("2020" in s and "0,1444" in s for s in grafici_situazione(r))
        assert any("<1%" in s for s in grafici_situazione(r))


def test_pdf_servizio_breve(xml, tmp_path):
    pytest.importorskip("reportlab")
    reader = pytest.importorskip("pypdf").PdfReader
    from mariapensioni.prospetto import salva_pdf

    c = leggi_caso(xml(riga(diritto=(0, 0, 1), misura=(0, 0, 1))))
    pdf = salva_pdf(anonimizza(simula(c)), tmp_path / "breve.pdf")
    testo = " ".join(p.extract_text() for p in reader(pdf).pages)
    assert "1 giorno" in testo and "0,1444 settimane" in testo


def test_requisito_quasi_raggiunto(xml):
    righe = "".join(riga(anno=a) for a in range(2001, 2020))
    c = leggi_caso(xml(righe + riga(diritto=(0, 11, 29), misura=(0, 11, 29))))
    r = simula(c, Ipotesi(data_elaborazione=date(2026, 4, 1)))
    riga_grafico = next(s for s in grafici_situazione(r) if "/1.040" in s)
    assert "100%" not in riga_grafico
    assert "mancano 0,1444" in riga_grafico
    assert "19 anni, 11 mesi e 29 giorni" in resoconto_testo(r)


def test_bisestili_e_tagli_non_perdono_giorni(xml):
    caso = leggi_caso(xml(riga(dal="01/07/1992", al="30/06/1996", diritto=(4, 0, 0), misura=(4, 0, 0))))
    assert caso.settimane_totali == 208
    assert caso.settimane_al_1992 == 26
    assert caso.settimane_al_1994 == 130
    assert caso.settimane_al_1995 == 182
    assert caso.retribuzioni == []  # niente ripartizione inventata di un imponibile pluriennale


def test_stessa_cassa_piu_righe_e_figurative(xml):
    percorso = xml(
        riga("C.P.D.E.L.", diritto=(0, 10, 0), misura=(0, 10, 0), euro="20000")
        + riga("Enti locali", tipo="Congedo figurativo", diritto=(0, 3, 0), misura=(0, 2, 0), euro="3000")
    )
    caso = leggi_caso(percorso)
    assert caso.settimane_totali == 52
    assert caso.settimane_figurative == pytest.approx(52 / 6)
    assert caso.retribuzioni[0].imponibile == 23000
    assert caso.retribuzioni[0].settimane == 52


def test_manca_un_imponibile_nello_stesso_anno(xml):
    caso = leggi_caso(xml(riga(diritto=(0, 6, 0)) + riga(diritto=(0, 6, 0), euro=None)))
    assert caso.settimane_totali == 52
    assert not caso.retribuzioni
    assert "2020" in " ".join(caso.note_importazione)


def test_manca_data_emissione(xml):
    percorso = xml(riga())
    testo = percorso.read_text(encoding="utf-8").replace("DataEmissioneEstratto", "DataAssente")
    percorso.write_text(testo, encoding="utf-8")
    dati, note = caso_da_estratto(percorso)
    assert dati["assistito"]["data_riferimento"] is None
    assert "data_riferimento" in " ".join(note)
    with pytest.raises(ValueError, match="data_riferimento"):
        leggi_caso(percorso)


def test_manca_base_quota_a(xml):
    caso = leggi_caso(xml("".join(riga("Stato", a) for a in range(1990, 2026))))
    assert caso.ultima_retribuzione_annua is None
    assert vecchiaia(caso).importo_mensile is None
    assert "ultimo giorno" in " ".join(caso.note_importazione)
    assert "accessorie" in " ".join(caso.note_importazione)


def test_completamento_del_toml_sblocca_il_calcolo(xml, capsys):
    percorso = xml("".join(riga("CPDEL", a) for a in range(1984, 2026)), sesso=None)
    toml = percorso.with_suffix(".toml")
    assert main(["importa", str(percorso), "-o", str(toml)]) == 0
    assert main(["calcola", str(toml)]) == 2
    assert "sesso" in capsys.readouterr().err
    testo = toml.read_text(encoding="utf-8")
    testo = testo.replace("[assistito]", '[assistito]\nsesso = "F"\nultima_retribuzione_annua = 37000')
    toml.write_text(testo, encoding="utf-8")
    assert vecchiaia(leggi_caso(toml)).importo_mensile > 0


def test_un_giorno_non_si_arrotonda(xml):
    percorso = xml(riga("CPI", dal="31/12/1994", al="31/12/1994", diritto=(0, 0, 1), misura=(0, 0, 1)))
    dati, note = caso_da_estratto(percorso)
    toml = percorso.with_suffix(".toml")
    toml.write_text(dati_in_toml(dati, note), encoding="utf-8")
    caso = leggi_caso(toml)
    assert caso.settimane_totali == caso.settimane_al_1994 == caso.retribuzioni[0].settimane == 52 / 360


@pytest.mark.parametrize("sesso", [None, "", "ignoto"])
def test_sesso_da_completare(xml, sesso):
    percorso = xml(riga(), sesso=sesso)
    dati, note = caso_da_estratto(percorso)
    assert dati["assistito"]["sesso"] is None
    assert "sesso" in " ".join(note)
    assert "sesso =" not in dati_in_toml(dati, note)
    with pytest.raises(ValueError, match="sesso"):
        leggi_caso(percorso)


@pytest.mark.parametrize("mancante", [{"misura": None}, {"euro": None}])
def test_anno_incompleto_non_diventa_stipendio_zero(xml, mancante):
    percorso = xml("".join(riga("CTPS", a) for a in range(1996, 2025)) + riga("CTPS", 2025, **mancante))
    caso = leggi_caso(percorso)
    assert len(caso.retribuzioni) == 29
    assert "2025" in " ".join(caso.note_importazione)
    assert vecchiaia(caso).esito == "da verificare"
    assert vecchiaia(caso).importo_mensile is None
    toml = percorso.with_suffix(".toml")
    assert main(["importa", str(percorso), "-o", str(toml)]) == 0
    assert vecchiaia(leggi_caso(toml)).importo_mensile is None


@pytest.mark.parametrize(("righe", "motivo"), [
    (riga("CTPS", 2027), "emissione"),
    (riga("CPDEL", diritto=(0, 0, 0)), "Nessun servizio"),
    (riga("ignota"), "sconosciuta"),
    (riga(""), "sconosciuta"),
    (riga("CPDEL CPS"), "ambigua"),
    (riga("CPI") + riga("CPUG", 2021), "Più casse"),
    (riga(al="01/01/2019"), "invertite"),
    (riga(dal="31/02/2020"), "Data"),
    (riga(diritto=None), "diritto"),
    (riga(diritto=(0, -1, 0)), "Diritto"),
    (riga(euro="NaN"), "Retribuzione"),
])
def test_blocchi_espliciti(xml, righe, motivo):
    with pytest.raises(ValueError, match=motivo):
        caso_da_estratto(xml(righe))


def test_cli_importa_e_calcola(xml, capsys):
    percorso = xml("".join(riga("CTPS", a) for a in range(1996, 2026)), sesso="M")
    assert main(["calcola", str(percorso), "--sintesi"]) == 0
    assert "lordo_mensile_13" in capsys.readouterr().out
    # Militari e polizia: ora si calcolano le date (vedi test_sicurezza.py), ma non come personale civile.
    assert main(["calcola", str(xml(riga("Polizia di Stato"))), "--tipo", "pubblico"]) == 2
    output = capsys.readouterr()
    assert "polizia" in output.err and not output.out


def test_cli_importo_assente_anche_nel_resoconto(xml, capsys):
    percorso = xml(riga("CPS", dal="01/01/1998", al="31/12/2025", diritto=(28, 0, 0), euro=None))
    assert main(["calcola", str(percorso), "--dettaglio"]) == 0
    testo = capsys.readouterr().out
    assert "Soglia di importo non verificabile" in testo
    assert "Importo lordo mensile" not in testo
    assert "Montante:" not in testo


def maggiorazione(descrizione):
    return f"<Maggiorazione><Codice>01</Codice><Descrizione>{descrizione}</Descrizione></Maggiorazione>"


def con_maggiorazioni(testo, *descrizioni):
    fine = "</RigaContributiGestionePubblica>"
    return testo.replace(fine, "".join(map(maggiorazione, descrizioni)) + fine)


@pytest.mark.parametrize("tipo", ["Ricongiunzione Art. 2, L. 29/79", "Computo DPR 1092/73"])
def test_cassa_assente_e_trattino(xml, tipo):
    senza = riga("", anno=2019, tipo=tipo, euro="-").replace("<GestioneOFondo></GestioneOFondo>", "")
    percorso = xml(senza + riga("Stato", tipo="Contratto a tempo indeterminato", euro="34.567,89"))
    caso = leggi_caso(percorso)
    assert caso.gestione == "CTPS" and caso.settimane_totali == 104
    assert [(r.anno, r.imponibile) for r in caso.retribuzioni] == [(2020, 34567.89)]
    assert any("GestioneOFondo" in n and "CTPS" in n for n in caso.note_importazione)
    assert any("2019" in n for n in caso.note_importazione)
    assert caso.ultima_retribuzione_annua is None


def test_servizio_militare_civile_e_insalubri(xml):
    servizio = riga("Stato", tipo="Serv. Milit. 1092/73 Art.8", diritto=(0, 0, "22.5"), euro="945,99")
    caso = leggi_caso(xml(con_maggiorazioni(servizio, "Servizi per lavori insalubri e nei polverifici")))
    assert caso.settimane_totali == 22.5 * 52 / 360
    assert caso.retribuzioni[0].imponibile == 945.99


@pytest.mark.parametrize("voce", [
    "Servizio di istituto con percezione dell'indennita'", "Impiego operativo di campagna",
    "Imbarco su mezzi di superficie", "Servizio a bordo di navi militari",
])
def test_maggiorazioni_militari_non_sono_personale_civile(xml, voce):
    testo = con_maggiorazioni(riga("Stato"), "Servizi per lavori insalubri e nei polverifici", voce)
    with pytest.raises(ValueError, match="Militari e polizia"):
        caso_da_estratto(xml(testo), "pubblico")
    dati, _ = caso_da_estratto(xml(testo))
    assert dati["assistito"]["comparto_sicurezza"] is True


@pytest.mark.parametrize("fondo", ["FPLD", "ART", "COM"])
def test_privati_non_bloccati_da_righe_pubbliche(xml, fondo):
    from test_import_estratto import _riga
    privata = _riga("2023-01-01", "2023-12-31", fondo, "Lavoro", "Settimane", 42, 42, 20000)
    pubbliche = (riga("", 2017, euro="-") + riga("Stato", 2018, euro="errore", tipo="Militare")
                 + riga("Cassa Pensione Dipendenti Enti Locali", 2019, euro="12.345,67")
                 + riga("Cassa ignota", 2020))
    dati, _ = caso_da_estratto(xml(privata + pubbliche))
    assert dati["assistito"]["gestione"] == fondo
    assert dati["assistito"]["settimane_totali"] == 42
    assert {c["gestione"] for c in dati["contributi"]} == {fondo, "PUBBLICI", "CPDEL", "CTPS"}
    assert all(type(c["figurative"]) is float for c in dati["contributi"])


def test_tipi_privati_invariati(xml):
    from test_import_estratto import _riga
    dati, _ = caso_da_estratto(xml(_riga("2020-01-01", "2020-12-31", "FPLD", "Lavoro", "Settimane", 40, 40, 9000)))
    assert type(dati["contributi"][0]["figurative"]) is float
    assert type(dati["assistito"]["settimane_figurative_malattia"]) is float
