"""Opzione per il calcolo contributivo: montante al 31/12/1995 (circ. INPS 181/2001, punto 2.1).

I casi A, B, C e di controllo sono inventati, con opzione nel 2001 e retribuzione costante in lire.
I risultati attesi vengono da due calcoli separati, fatti prima di scrivere questo codice.
"""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.contributivo import calcola_contributivo
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import LIRE_PER_EURO, Normativa
from mariapensioni.opzione import (
    avvertenze_opzione,
    contributi_ante_1996,
    motivo_opzione_non_calcolabile,
    requisito_opzione_mancante,
)
from mariapensioni.simulazione import simula

N = Normativa()
IPOTESI = Ipotesi(data_elaborazione=date(2026, 12, 1))
ESEMPI = Path(__file__).parent.parent / "esempi"


def montante_lire(retribuzioni, anno_opzione=2001):
    parti = contributi_ante_1996(retribuzioni, anno_opzione, N)
    return sum(p.contributi * N.rivalutazione_al_1995(p.rivalutati_dal) for p in parti) * LIRE_PER_EURO


def costante(dal, lire, settimane=52):
    return [(anno, lire / LIRE_PER_EURO, settimane) for anno in range(dal, 1996)]


def caso_misto(**modifiche):
    return replace(leggi_caso(ESEMPI / "sistema_misto.toml"), **modifiche)


@pytest.mark.parametrize("dal, lire, atteso", [
    (1984, 30_000_000, 139_354_793.39),  # controllo: 10 anni + 2 più vecchi
    (1980, 25_000_000, 148_529_829.46),  # A: 10 anni + 6 più vecchi
    (1986, 40_000_000, 159_491_155.73),  # B: 10 anni esatti
    (1983, 110_000_000, 472_029_290.28),  # C: oltre il massimale fino al 1992
])
def test_montante_al_1995(dal, lire, atteso):
    assert montante_lire(costante(dal, lire)) == pytest.approx(atteso, abs=0.01)


def test_un_anno_a_mano():
    # 1994: 40.000.000 x 26,97% = 10.788.000; x 1,065726 (coefficiente 1995) = 11.497.052 lire.
    # 1995: 40.000.000 x 27,12% = 10.848.000, non rivalutati. Somma: 22.345.052 lire.
    # Con 2 anni in tutto: media x 2 = somma.
    assert montante_lire(costante(1994, 40_000_000)) == pytest.approx(22_345_052.09, abs=0.01)


def test_media_delle_aliquote():
    assert N.media_aliquote_opzione(2001) == 29.71  # circ. INPS 181/2001, Allegato 12
    assert N.media_aliquote_opzione(2013) == 32.88  # msg. INPS 9616/2013
    assert N.media_aliquote_opzione(2027) == 33.00


def test_anno_diviso_fra_media_e_anni_piu_vecchi():
    # 1985-1995, con 26 settimane nel 1995: le 520 settimane sono 26 + 9 anni + 26 del 1985.
    retribuzioni = costante(1985, 30_000_000)[:-1] + [(1995, 15_000_000 / LIRE_PER_EURO, 26)]
    parti = [p for p in contributi_ante_1996(retribuzioni, 2001, N) if p.anno == 1985]
    assert [p.rivalutati_dal for p in parti] == [1985, 1995]
    assert all(p.imponibile * LIRE_PER_EURO == pytest.approx(15_000_000) for p in parti)


def test_il_montante_al_1995_si_rivaluta_anche_per_il_1996():
    # Decorrenza 1998: si applicano i coefficienti 1996 e 1997 dell'Allegato 10, non quello del 1998.
    caso = caso_misto(retribuzioni=[AnnoRetributivo(anno=1995, imponibile=10_000)], opzione_contributiva=True,
                      data_riferimento=date(1997, 12, 31), retribuzione_annua_futura=0)
    riga = calcola_contributivo(caso, date(1998, 1, 1), N, IPOTESI, Avvisi()).righe[0]
    assert riga.contributi == pytest.approx(2712)  # 10.000 x 27,12%
    assert riga.fattore == pytest.approx(1.062054 * 1.055871)


def test_fuori_perimetro_nessun_importo():
    for modifiche in (
        {"gestione": "ART"},
        {"settimane_gestione_separata": 52},
        {"altre_gestioni": ["Gestione artigiani"]},
        {"retribuzioni": [AnnoRetributivo(anno=2000, imponibile=10_000)]},
    ):
        assert motivo_opzione_non_calcolabile(caso_misto(**modifiche))
    esiti = simula(caso_misto(altre_gestioni=["Gestione artigiani"]), IPOTESI).esiti
    assert all(e.importo_opzione is None for e in esiti)
    assert any("non calcolato" in n for e in esiti for n in e.note)


def test_avvertenze():
    assert motivo_opzione_non_calcolabile(caso_misto()) is None
    # L'esempio ha 44 settimane nel 1982, anno in cui l'aliquota è cambiata a luglio.
    assert ["(1982)" in a for a in avvertenze_opzione(caso_misto(), N)] == [True]
    assert "completare le retribuzioni" in avvertenze_opzione(caso_misto(settimane_al_1995=800), N)[0]
    # 60.000.000 di lire nel 1995: oltre la prima fascia di 57.578.000
    ricco = caso_misto(settimane_al_1995=52, retribuzioni=[AnnoRetributivo(anno=1995, imponibile=60_000_000 / LIRE_PER_EURO)])
    assert "1%" in avvertenze_opzione(ricco, N)[0]


def test_righe_dello_stesso_anno_si_sommano():
    # Due datori nel 1995: 26 + 26 settimane valgono come un anno intero.
    uno = caso_misto(retribuzioni=[AnnoRetributivo(anno=1995, imponibile=12_000)], opzione_contributiva=True)
    due = replace(uno, retribuzioni=[AnnoRetributivo(anno=1995, imponibile=6_000, settimane=26)] * 2)
    montanti = [calcola_contributivo(c, date(2027, 1, 1), N, IPOTESI, Avvisi()).montante for c in (uno, due)]
    assert montanti[0] == pytest.approx(montanti[1])


@pytest.mark.parametrize("totali, al_1995, manca", [
    (780, 520, None),  # 15 anni esatti, di cui 5 dal 1996
    (779, 500, "15 anni"),
    (1100, 841, "5 anni"),  # 259 settimane dal 1996
    (1100, 840, None),
    (1100, None, "non si sa"),
])
def test_requisiti_per_scegliere_l_opzione(totali, al_1995, manca):
    risultato = requisito_opzione_mancante(caso_misto(settimane_al_1995=al_1995), totali)
    assert risultato is None if manca is None else manca in risultato


def test_senza_5_anni_dal_1996_nessun_importo():
    # 20 anni e più in tutto, ma solo 200 settimane dal 1996: la vecchiaia c'è, l'opzione no.
    caso = caso_misto(settimane_totali=1_100, settimane_al_1995=900, retribuzione_annua_futura=0,
                      settimane_annue_future=0)
    vecchiaia = next(e for e in simula(caso, IPOTESI).esiti if e.codice == "vecchiaia")
    assert vecchiaia.importo_mensile > 0
    assert vecchiaia.importo_opzione is None
    assert any("Opzione contributiva non possibile" in n and "qui 200" in n for n in vecchiaia.note)


def test_i_5_anni_si_contano_alla_decorrenza():
    # 200 settimane dal 1996 alla data dell'estratto, ma continua a lavorare fino alla pensione (2028).
    caso = caso_misto(settimane_totali=1_100, settimane_al_1995=900)
    vecchiaia = next(e for e in simula(caso, IPOTESI).esiti if e.codice == "vecchiaia")
    assert vecchiaia.importo_opzione is not None


def test_avviso_anno_parziale_con_aliquota_cambiata():
    def avvisi(anno, settimane):
        righe = [AnnoRetributivo(anno=anno, imponibile=5_000, settimane=settimane)]
        return avvertenze_opzione(caso_misto(settimane_al_1995=settimane, retribuzioni=righe), N)

    assert "(1995)" in avvisi(1995, 20)[0]
    assert avvisi(1995, 52) == []  # anno intero: la media è giusta
    assert avvisi(1994, 20) == []  # aliquota uguale tutto l'anno
