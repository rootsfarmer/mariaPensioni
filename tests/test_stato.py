"""Prove per i dipendenti civili dello Stato (CTPS). Importi INVENTATI, conti fatti a mano."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.pubblici import aliquota_tabella, quote_pubbliche
from mariapensioni.simulazione import simula

ESEMPIO = Path(__file__).parent.parent / "esempi" / "stato.toml"
OGGI = Ipotesi(data_elaborazione=date(2026, 12, 19))
TABELLA = Normativa().aliquote_pubbliche("CTPS")


def esito(risultato, codice):
    return next(e for e in risultato.esiti if e.codice == codice)


def test_tabella():
    # 35/15 = 2,3333 l'anno fino a 15 anni, poi +1,80 fino a 80.
    assert [round(TABELLA[a], 2) for a in (1, 13, 15, 16, 20, 40)] == [2.33, 30.33, 35.0, 36.8, 44.0, 80.0]
    # Mesi in linea retta anche a cavallo dei 15 anni: 15 anni e 6 mesi = 35 + 0,90.
    assert aliquota_tabella(186, TABELLA, lineare=True) == pytest.approx(35.9)
    assert aliquota_tabella(174, TABELLA, lineare=True) == pytest.approx(33.8333, abs=1e-4)


@pytest.mark.parametrize("m92, m94, m95, aliquota_a, aliquota_totale", [
    (82, 106, 118, 15.944, 22.611),   # 2 anni x 2,3333 + 2,00 per il 1995
    (126, 150, 162, 24.500, 31.167),
    (77, 101, 113, 14.972, 21.639),
])
def test_aliquote_come_nei_fogli_di_simulazione(m92, m94, m95, aliquota_a, aliquota_totale):
    # Percentuali di tre fogli di simulazione della Cassa Stato (non atti INPS): 2 per cento dal 1995.
    a, b = quote_pubbliche(m92, m94, m95, 100000, 100000, TABELLA, lineare=True)
    assert a.aliquota == pytest.approx(aliquota_a, abs=0.0006)
    assert a.aliquota + b.aliquota == pytest.approx(aliquota_totale, abs=0.0006)


def test_oltre_15_anni_vale_la_tabella():
    # 20 anni al 1992, 22 al 1994, 23 al 1995: 47,60 + 2 = 49,60, ma la tabella a 23 anni dà 49,40.
    a, b = quote_pubbliche(240, 264, 276, 40000, 30000, TABELLA, lineare=True)
    assert (a.aliquota, b.aliquota) == (pytest.approx(44.0), pytest.approx(5.4))


def test_quota_a_su_12_mensilita():
    # 9 anni al 1992: 21% di 36.000 = 7.560 su 12 mensilità = 630 al mese, pagati 13 volte = 8.190 l'anno.
    caso = leggi_caso(ESEMPIO)
    e = esito(simula(caso, OGGI), "vecchiaia")
    quota_a, quota_b = [q for q in e.quote_retributive if q.nome in ("A", "B")]
    assert quota_a.importo_annuo == pytest.approx(8190.0)
    # 11 anni al 1994 e 12 al 1995: 25,6667 - 21 + 2 = 6,6667 per cento della media.
    assert quota_b.importo_annuo == pytest.approx(quota_b.retribuzione_media * 0.0666667, rel=1e-5)


def test_niente_legge_213():
    # Finestra di 3 mesi e nessuna riduzione; con gli stessi dati un ente locale ha finestra lunga e riduzione.
    caso = leggi_caso(ESEMPIO)
    stato, locale = (simula(replace(caso, gestione=g), OGGI) for g in ("CTPS", "CPDEL"))
    assert not any("213/2023" in n for n in esito(stato, "anticipata").note)
    assert any("213/2023" in n for n in esito(locale, "anticipata").note)
    assert esito(stato, "anticipata").decorrenza < esito(locale, "anticipata").decorrenza
    assert any("1 settembre" in a for a in stato.avvisi) and not any("213/2023" in a for a in stato.avvisi)
