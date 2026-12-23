"""Prove per artigiani e commercianti (versione 0.3), con casi calcolati a mano."""

from datetime import date

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.contributivo import calcola_contributivo
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.retributivo import calcola_quote
from mariapensioni.simulazione import simula

ELABORAZIONE = Ipotesi(data_elaborazione=date(2026, 12, 17))


def artigiano(**modifiche) -> Caso:
    """Artigiano di prova con redditi dal 2006 al 2025; ogni test cambia solo ciò che gli serve."""
    dati = dict(
        sesso="M",
        data_nascita=date(1960, 5, 10),
        gestione="ART",
        data_riferimento=date(2025, 12, 31),
        primo_contributo=date(1977, 1, 1),
        settimane_totali=2000,
        settimane_al_1992=800,
        settimane_al_1995=900,
        retribuzione_annua_futura=0,
        numero_figli=0,
        altre_gestioni=[],
        servizio_militare=True,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=20000) for a in range(2006, 2026)],
    )
    dati.update(modifiche)
    return Caso(**dati)


def test_aliquote_artigiani_e_commercianti():
    n = Normativa()
    # 20% fino al 2011, poi +0,45 punti l'anno dal 21,30% del 2012, 24% dal 2018.
    assert n.aliquota_computo("ART", 2011) == 20.0
    assert n.aliquota_computo("ART", 2012) == 21.30
    assert n.aliquota_computo("ART", 2015) == 22.65
    assert n.aliquota_computo("ART", 2017) == 23.55
    assert n.aliquota_computo("ART", 2025) == 24.0
    # Commercianti: la sola aliquota IVS, senza quella per l'indennizzo di cessazione.
    assert n.aliquota_computo("COM", 2025) == 24.0


def test_montante_artigiano_a_mano():
    # Un solo anno di contributi: 2024, reddito 20.000 € x 24% = 4.800 €.
    # Decorrenza 01/06/2026 a 64 anni (nata il 01/06/1962): montante = 4.800 x 1,040445.
    caso = artigiano(
        sesso="F",
        data_nascita=date(1962, 6, 1),
        primo_contributo=date(2024, 1, 1),
        settimane_totali=52,
        settimane_al_1992=None,
        settimane_al_1995=None,
        data_riferimento=date(2024, 12, 31),
        retribuzioni=[AnnoRetributivo(anno=2024, imponibile=20000)],
    )
    calcolo = calcola_contributivo(caso, date(2026, 6, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert calcolo.montante == pytest.approx(4800 * 1.040445)


def test_quote_a_e_b_artigiano():
    # Redditi di 20.000 € l'anno dal 2006 al 2025; 800 settimane al 1992, 900 al 1995;
    # decorrenza 2026.
    # Quota A degli autonomi: media degli ultimi 10 anni (520 settimane) con i coefficienti A
    #   2016-2025: somma 11,2687 -> 20.000 x 11,2687 / 10 = 22.537,40 € l'anno.
    # Quota B degli autonomi: media degli ultimi 15 anni (780 settimane) con i coefficienti B
    #   2011-2025: somma 6,9096 (2011-2015) + 11,8027 (2016-2025) = 18,7123
    #   -> 20.000 x 18,7123 / 15 = 24.949,73 € l'anno.
    avvisi = Avvisi()
    a, b = calcola_quote(artigiano(), date(2026, 6, 1), Normativa(), ELABORAZIONE, avvisi)
    assert a.settimane_media == pytest.approx(520)
    assert a.retribuzione_media == pytest.approx(22537.4)
    assert a.importo_annuo == pytest.approx(22537.4 * 800 / 52 * 0.02)
    assert b.settimane_media == pytest.approx(780)
    assert b.retribuzione_media == pytest.approx(20000 * 18.7123 / 15)
    assert b.importo_annuo == pytest.approx(20000 * 18.7123 / 15 * 100 / 52 * 0.02)
    # Le 780 settimane sono confermate dall'art. 1, c. 18, L. 335/1995: nessun avviso.
    assert not any("780 settimane" in testo for testo in avvisi.come_lista())


def test_vecchiaia_autonomi_senza_cessazione():
    vecchiaia = next(e for e in simula(artigiano(), ELABORAZIONE).esiti if e.codice == "vecchiaia")
    assert any("non è richiesta la cessazione" in n for n in vecchiaia.note)
    assert not any("cessazione del rapporto di lavoro" in n for n in vecchiaia.note)


def test_commercianti_stessa_aliquota_degli_artigiani():
    # L'aliquota aggiuntiva per l'indennizzo (art. 5 D.Lgs. 207/1996) non entra nel montante.
    art, com = (simula(artigiano(gestione=g), ELABORAZIONE) for g in ("ART", "COM"))
    assert [e.importo_mensile for e in com.esiti] == [e.importo_mensile for e in art.esiti]
    assert not any("indennizzo" in a for a in com.avvisi)


def test_gestione_sconosciuta():
    with pytest.raises(ValueError, match="non ancora supportata"):
        simula(artigiano(gestione="XYZ"), ELABORAZIONE)


def test_esempio_artigiano():
    # Il caso d'esempio si legge e si calcola senza errori.
    risultato = simula(leggi_caso("esempi/artigiano_misto.toml"), ELABORAZIONE)
    vecchiaia = next(e for e in risultato.esiti if e.codice == "vecchiaia")
    assert vecchiaia.importo_mensile > 0
