"""Prove delle funzioni sulle date e della lettura delle tabelle normative."""

from datetime import date

import pytest

from mariapensioni.avvisi import Avvisi, elenca_anni
from mariapensioni.date_utils import aggiungi_mesi, eta_in_mesi, formatta_euro, primo_del_mese_successivo
from mariapensioni.normativa import Durata, Normativa


def test_aggiungi_mesi_fine_mese():
    # Il 31 gennaio + 1 mese diventa l'ultimo giorno di febbraio.
    assert aggiungi_mesi(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert aggiungi_mesi(date(2028, 1, 31), 1) == date(2028, 2, 29)  # anno bisestile
    assert aggiungi_mesi(date(2026, 11, 15), 3) == date(2027, 2, 15)


def test_eta_in_mesi():
    nascita = date(1960, 5, 10)
    assert eta_in_mesi(nascita, date(2027, 5, 9)) == 66 * 12 + 11  # il giorno prima del compleanno
    assert eta_in_mesi(nascita, date(2027, 5, 10)) == 67 * 12


def test_primo_del_mese_successivo():
    assert primo_del_mese_successivo(date(2026, 12, 15)) == date(2027, 1, 1)


def test_durate_e_settimane_come_inps():
    # L'INPS indica 2.227 settimane per 42 anni e 10 mesi e 2.175 per 41 anni e 10 mesi.
    assert Durata.da_testo("42a10m").in_settimane == 2227
    assert Durata.da_testo("41a10m").in_settimane == 2175
    assert Durata.da_testo("20a").in_settimane == 1040
    assert str(Durata.da_testo("67a1m")) == "67 anni e 1 mese"
    with pytest.raises(ValueError):
        Durata.da_testo("sessantasette")


def test_coefficiente_interpolato_per_mesi():
    n = Normativa()
    avvisi = Avvisi()
    # 2027-2028: 67 anni = 5,514; 68 anni = 5,707. A 67 anni e 6 mesi si prende la metà della differenza.
    assert n.coefficiente_trasformazione(67 * 12, 2027, avvisi) == pytest.approx(5.514)
    assert n.coefficiente_trasformazione(67 * 12 + 6, 2027, avvisi) == pytest.approx(5.6105)
    # Sotto i 57 anni vale il coefficiente dei 57, oltre i 71 quello dei 71.
    assert n.coefficiente_trasformazione(50 * 12, 2026, avvisi) == pytest.approx(4.204)
    assert n.coefficiente_trasformazione(75 * 12, 2026, avvisi) == pytest.approx(6.510)
    assert len(avvisi) == 0
    # Anno senza tabella pubblicata: usa l'ultima e lo segnala.
    n.coefficiente_trasformazione(67 * 12, 2031, avvisi)
    assert "2031" in avvisi.come_lista()[0]


def test_coefficienti_biennio_2025_2026():
    # Tutti i 15 coefficienti del biennio 2025-2026, dalla tabella allegata al
    # decreto direttoriale MLPS di concerto con il MEF del 20/11/2024 (definitivo).
    attesi = {
        57: 4.204, 58: 4.308, 59: 4.419, 60: 4.536, 61: 4.661,
        62: 4.795, 63: 4.936, 64: 5.088, 65: 5.250, 66: 5.423,
        67: 5.608, 68: 5.808, 69: 6.024, 70: 6.258, 71: 6.510,
    }
    n = Normativa()
    for anno in (2025, 2026):
        avvisi = Avvisi()
        # Ad anni compiuti non c'è interpolazione: il valore deve essere quello della tabella.
        letti = {eta: n.coefficiente_trasformazione(eta * 12, anno, avvisi) for eta in attesi}
        assert letti == pytest.approx(attesi)
        assert len(avvisi) == 0


def test_requisiti_letti_dalle_tabelle():
    n = Normativa()
    vecchiaia = n.prestazioni["vecchiaia"]
    assert [str(p.eta["M"]) for p in vecchiaia.periodi] == ["67 anni", "67 anni e 1 mese", "67 anni e 3 mesi"]
    anticipata = n.prestazioni["anticipata"]
    assert str(anticipata.periodi[0].contributi["F"]) == "41 anni e 10 mesi"


def test_ogni_periodo_ha_la_fonte():
    # Regola del progetto: nessun requisito senza la norma da cui viene.
    for prestazione in Normativa().prestazioni.values():
        for periodo in prestazione.periodi:
            assert periodo.fonte.strip(), f"{prestazione.codice} dal {periodo.dal}: manca la fonte"


def test_elenca_anni_raggruppa():
    assert elenca_anni({2026, 2027, 2028, 2031}) == "2026-2028 e 2031"
    assert elenca_anni({2025}) == "2025"


def test_formatta_euro():
    assert formatta_euro(1367.1) == "1.367,10 €"
