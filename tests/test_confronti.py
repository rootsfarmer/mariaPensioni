"""Confronto nel tempo e messaggio per l'assistito. Solo dati INVENTATI."""

from datetime import date

import pytest

from mariapensioni.confronti import mese_del_pareggio, messaggio_per_assistito, spiega_confronto
from mariapensioni.opzioni import Alternativa

NASCITA = date(1960, 3, 15)


def voce(nome, decorrenza, mensile, annuo=None):
    return Alternativa(nome, "FPLD", decorrenza, None, mensile, "", (), (), annuo)


PRIMA = voce("Anticipata", date(2027, 1, 1), 1000.0)
DOPO = voce("Vecchiaia", date(2028, 1, 1), 1100.0)


def test_pareggio_contato_a_mano():
    # 12 mesi di attesa = 13.000 € non presi; poi 1.300 € in più all'anno: 10 anni.
    assert mese_del_pareggio(PRIMA, DOPO) == date(2038, 1, 1)
    # Un mese non intero si arrotonda in avanti: 13.000 / 1.950 all'anno = 80 mesi.
    assert mese_del_pareggio(PRIMA, voce("V", date(2028, 1, 1), 1150.0)) == date(2034, 9, 1)
    # Il cumulo porta già il totale annuo.
    assert mese_del_pareggio(PRIMA, voce("C", date(2028, 1, 1), 1100.0, 14300.0)) == date(2038, 1, 1)


@pytest.mark.parametrize("dopo", [1000.0, 900.0, None, 1000.0001])
def test_senza_pareggio(dopo):
    assert mese_del_pareggio(PRIMA, voce("V", date(2028, 1, 1), dopo)) is None


def test_spiegazione_uguale_nei_due_versi():
    testo = spiega_confronto(PRIMA, DOPO, NASCITA)
    assert testo == spiega_confronto(DOPO, PRIMA, NASCITA)
    assert "1 anno dopo" in testo and "13.000,00 €" in testo and "01/2038, a 77 anni" in testo
    assert "Stessa decorrenza" in spiega_confronto(PRIMA, voce("X", PRIMA.decorrenza, 1200.0), NASCITA)
    assert "non si recupera" in spiega_confronto(PRIMA, voce("X", date(2028, 1, 1), 900.0), NASCITA)
    assert "importo calcolato" in spiega_confronto(PRIMA, voce("X", date(2028, 1, 1), None), NASCITA)


def test_messaggio():
    testo = messaggio_per_assistito([PRIMA, voce("Cumulo", date(2029, 1, 1), None)])
    assert "Anticipata, dal 01/01/2027: circa 1.000,00 € lordi al mese" in testo
    assert "Cumulo, dal 01/01/2029: importo ancora da calcolare" in testo and testo.endswith("Questa stima non ha valore legale.")
    assert "non risulta ancora" in messaggio_per_assistito([])
