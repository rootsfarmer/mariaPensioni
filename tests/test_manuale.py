"""Contributi scritti a mano. Solo dati INVENTATI."""

from datetime import date

import pytest

from mariapensioni.input_caso import leggi_caso
from mariapensioni.manuale import Persona, Riga, caso_da_righe, in_xml, leggi_data, leggi_numero, rileggi
from mariapensioni.modelli import Ipotesi
from mariapensioni.simulazione import simula

PERSONA = Persona("F", date(1962, 5, 10), date(2026, 1, 1), "Persona Inventata")


def test_date_e_numeri_come_si_scrivono():
    assert leggi_data("2005") == date(2005, 1, 1) and leggi_data("2005", fine=True) == date(2005, 12, 31)
    assert leggi_data(" 3/4/1990 ") == date(1990, 4, 3)
    for testo, valore in (("12.345,67", 12345.67), ("12.345", 12345), ("12345", 12345), ("12345.67", 12345.67), ("20,5 €", 20.5)):
        assert leggi_numero(testo) == valore
    for sbagliata in ("31/02/2000", "ieri", ""):
        with pytest.raises(ValueError):
            leggi_data(sbagliata)
    for sbagliato in ("-5", "12.34.56", "abc", "1,2,3"):
        with pytest.raises(ValueError):
            leggi_numero(sbagliato)


def test_anni_interi_e_settimane_contate():
    # Dal 1990 al 1999, 10 anni a 52 settimane; 3 anni al 1992 e 6 al 1995.
    c = caso_da_righe(PERSONA, [Riga(date(1990, 1, 1), date(1999, 12, 31), retribuzione=100_000)])
    assert (c.settimane_totali, c.settimane_al_1992, c.settimane_al_1995) == (520, 156, 312)
    assert c.primo_contributo == date(1990, 1, 1) and not c.contributivo_puro
    # 3.652 giorni: un anno di 365 giorni vale 100.000 x 365 / 3.652 = 9.994,52.
    assert c.retribuzioni[0].imponibile == pytest.approx(9994.52)
    assert sum(r.imponibile for r in c.retribuzioni) == pytest.approx(100_000, abs=0.05)


def test_settimane_scritte_valgono_piu_delle_date():
    c = caso_da_righe(PERSONA, [Riga(date(2001, 1, 1), date(2001, 12, 31), settimane=30, retribuzione=8000)])
    assert c.settimane_totali == 30 and c.contributivo_puro


def test_figurative_e_due_gestioni():
    c = caso_da_righe(PERSONA, [
        Riga(date(2000, 1, 1), date(2014, 12, 31), retribuzione=300_000),
        Riga(date(2015, 1, 1), date(2015, 6, 30), tipo="NASpI", retribuzione=8000),
        Riga(date(2016, 1, 1), date(2025, 12, 31), "GS", retribuzione=150_000, contributi=37_500)])
    assert c.settimane_figurative_disoccupazione == c.settimane_figurative == 26
    assert {p.gestione for p in c.periodi} == {"FPLD", "GS"}
    gs = [r for r in c.retribuzioni if r.gestione == "GS"]
    assert len(gs) == 10 and all(r.aliquota == pytest.approx(25, abs=0.01) for r in gs)
    cumulo = next(e for e in simula(c, Ipotesi(data_elaborazione=date(2026, 1, 1))).esiti_cumulo if e.codice == "cumulo_vecchiaia")
    assert cumulo.importo and [q.gestione for q in cumulo.importo.quote] == ["FPLD", "GS"]


def test_salvare_riaprire_e_correggere(tmp_path):
    righe = [Riga(date(1995, 3, 1), date(1995, 12, 31), "ART", retribuzione=9000),
             Riga(date(1996, 1, 1), date(1996, 12, 31), retribuzione=20_000),
             Riga(date(2020, 1, 1), date(2020, 12, 31), "GS", retribuzione=20_000, contributi=5000)]
    file = tmp_path / "scritto.xml"
    file.write_bytes(in_xml(PERSONA, righe))
    riaperto, diretto = leggi_caso(file), caso_da_righe(PERSONA, righe)
    diretto.note_importazione = riaperto.note_importazione
    assert riaperto == diretto
    persona, lette = rileggi(file)
    assert persona == PERSONA and [(r.dal, r.al, r.gestione, r.retribuzione, r.contributi) for r in lette] == [
        (r.dal, r.al, r.gestione, r.retribuzione, r.contributi) for r in righe]
    assert in_xml(persona, lette) == file.read_bytes()
    (tmp_path / "inps.xml").write_text("<EstrattoConto/>", encoding="utf-8")
    assert rileggi(tmp_path / "inps.xml") is None


@pytest.mark.parametrize("riga, parola", [
    (Riga(date(2001, 2, 1), date(2001, 1, 1)), "prima dell'inizio"),
    (Riga(date(2001, 1, 1), date(2030, 1, 1)), "finisce dopo"),
    (Riga(date(1950, 1, 1), date(1951, 1, 1)), "nascita"),
    (Riga(date(2001, 1, 1), date(2001, 1, 31), settimane=30), "settimane"),
    (Riga(date(1996, 1, 1), date(1996, 12, 31), "GS", retribuzione=9000, contributi=900), "1996"),
    (Riga(date(2001, 1, 1), date(2001, 12, 31), "GS", retribuzione=9000), "contributi versati"),
])
def test_errori_con_il_numero_della_riga(riga, parola):
    buona = Riga(date(2010, 1, 1), date(2010, 12, 31), retribuzione=20_000)
    with pytest.raises(ValueError, match="Riga 2") as errore:
        caso_da_righe(PERSONA, [buona, riga])
    assert parola in str(errore.value)


def test_servono_sesso_e_almeno_una_riga():
    buona = Riga(date(2010, 1, 1), date(2010, 12, 31), retribuzione=20_000)
    for persona, righe in ((PERSONA, []), (Persona("", PERSONA.nascita, PERSONA.aggiornato_al), [buona])):
        with pytest.raises(ValueError):
            caso_da_righe(persona, righe)
