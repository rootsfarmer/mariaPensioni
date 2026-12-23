"""TOT2. Artigiani e commercianti in totalizzazione. Solo dati INVENTATI.

I conti di controllo usano coefficienti copiati dalla circ. INPS 181/2001 (allegati 9, 10 e 12)
e dalle tabelle 2026, senza usare le funzioni del programma.

L'assistita inventata compie 66 anni il 31/12/2024; con la finestra di 18 mesi la pensione
di vecchiaia in totalizzazione decorre dal 1/7/2026, a 67 anni e 6 mesi.
"""

import json
from datetime import date
from math import prod

import pytest

from mariapensioni.normativa import Normativa
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from test_cumulo_autonomi import IPOTESI, caso, esito

COEFFICIENTE = (5.608 + 5.808) / 2 / 100  # a metà fra 67 e 68 anni

# Allegato 10: coefficiente che porta i contributi fino al 31/12 dell'anno indicato.
FINO_AL = {1985: 1.186164, 1986: 1.160219, 1987: 1.142703, 1988: 1.126341, 1989: 1.115314, 1990: 1.105217,
           1991: 1.101013, 1992: 1.097075, 1993: 1.088611, 1994: 1.072990, 1995: 1.065726, 1996: 1.062054,
           1997: 1.055871, 1998: 1.053597, 1999: 1.056503, 2000: 1.051781, 2001: 1.047781, 2002: 1.043698,
           2003: 1.041614, 2004: 1.039272, 2005: 1.040506, 2006: 1.035386, 2007: 1.033937, 2008: 1.034625,
           2009: 1.033201, 2010: 1.017935, 2011: 1.016165, 2012: 1.011344, 2013: 1.001643, 2014: 1.0,
           2015: 1.005058, 2016: 1.004684, 2017: 1.005205, 2018: 1.013478, 2019: 1.018254, 2020: 1.019199,
           2021: 1.0, 2022: 1.009756, 2023: 1.023082, 2024: 1.036622, 2025: 1.040445}
ALIQUOTE = {1991: 12.75, 1992: 13.50, 1993: 14.29, 1994: 15.0, 1995: 15.0}  # prima: 12%


def rivaluta(dal, al):
    """Fattore dai contributi dell'anno `dal` al 31/12 dell'anno `al`."""
    return prod(FINO_AL[a] for a in range(dal + 1, al + 1))


def vecchiaia(c):
    e = esito(c, "totalizzazione_vecchiaia")
    assert e.importo, e.motivo_senza_importo or e.note
    assert e.decorrenza == date(2026, 7, 1)
    return e.importo


def quote(c):
    return {q.gestione: q for q in vecchiaia(c).quote}


@pytest.mark.parametrize("gestione,media", [
    # Dieci anni prima del 2026: 2016 e 2017, poi 24% (commercianti 24,09 fino al 2021 e 24,48 dal 2022).
    ("ART", 23.87), ("COM", 24.11),
])
def test_quota_con_anni_prima_del_1996(gestione, media):
    # 12 anni a 10.000 euro. Gli ultimi dieci fanno la media, il 1984 e il 1985 pesano 12 / media ciascuno.
    q = quote(caso((gestione, 1984, 1995, 10000), ("FPLD", 2000, 2011, 20000)))
    contributi = sum(100 * ALIQUOTE.get(a, 12.0) * rivaluta(a, 1995) for a in range(1986, 1996))
    montante = contributi / 10 * (10 + 2 * 12 / media) * rivaluta(1995, 2025)
    assert q[gestione].sistema == "contributivo"
    assert q[gestione].annua == pytest.approx(montante * COEFFICIENTE)


def test_quota_dopo_il_1995_con_l_aliquota_di_computo():
    # Dal 1996 si torna al 20%: le aliquote dell'allegato 12 servono solo alla media.
    q = quote(caso(("COM", 1996, 2005, 10000), ("FPLD", 2006, 2017, 20000)))
    montante = sum(2000 * rivaluta(a, 2025) for a in range(1996, 2006))
    assert q["COM"].annua == pytest.approx(montante * COEFFICIENTE)


def test_medie_delle_aliquote_della_circolare():
    n = Normativa()
    assert [n.media_aliquote_opzione(2001, g) for g in ("FPLD", "ART", "COM")] == [29.71, 14.85, 15.02]
    assert n.aliquota_ante_1996(1975, "ART") == n.aliquota_ante_1996(1990, "COM") == 12
    # Gli anni 2001-2011 non sono in tabella: meglio fermarsi che inventarli.
    with pytest.raises(ValueError, match="2005 non in tabella"):
        n.media_aliquote_opzione(2015, "ART")


def test_pensione_autonoma_con_i_soli_contributi_della_gestione():
    # 21 anni da artigiano e 67 anni di età: la quota segue il sistema misto della gestione.
    i = vecchiaia(caso(("ART", 1990, 2010, 10000), ("FPLD", 2011, 2014, 20000)))
    q = {x.gestione: x for x in i.quote}
    assert (q["ART"].sistema, q["FPLD"].sistema) == ("misto", "contributivo")
    assert any("quota artigiani con il sistema misto" in a and "sarebbe" in a for a in i.avvisi)
    assert not any("quota artigiani tutta contributiva" in a for a in i.avvisi)


def test_lavoro_dipendente_e_autonomo_non_si_sommano_per_la_pensione_autonoma():
    # 15 anni da artigiano e 15 da dipendente: insieme 30, ma nessuna gestione arriva a 20.
    i = vecchiaia(caso(("ART", 1985, 1999, 10000), ("FPLD", 2000, 2014, 20000)))
    assert {q.sistema for q in i.quote} == {"contributivo"}
    assert any("soli contributi della singola gestione" in a for a in i.avvisi)
    assert any("almeno 15 anni nella gestione artigiani" in a for a in i.avvisi)


def test_gestione_iniziata_dopo_il_1995_resta_contributiva():
    # In cumulo i 20 anni da dipendente la renderebbero retributiva fino al 2011; in totalizzazione no.
    c = caso(("FPLD", 1976, 1995, 9000), ("ART", 1996, 2003, 10000))
    i = vecchiaia(c)
    q = {x.gestione: x for x in i.quote}
    assert (q["FPLD"].sistema, q["ART"].sistema) == ("retributivo", "contributivo")
    assert {x.sistema for x in esito(c).importo.quote} == {"retributivo"}
    assert not any("quota artigiani tutta contributiva" in a for a in i.avvisi)


def test_diciotto_anni_sommati_se_la_pensione_e_autonoma():
    # 10 + 8 anni al 1995 (circ. 69/2006, § 9.1: contano tutte le gestioni). L'artigiano ha 21 anni suoi.
    q = quote(caso(("FPLD", 1978, 1987, 9000), ("ART", 1988, 2008, 10000)))
    assert (q["ART"].sistema, q["FPLD"].sistema) == ("retributivo", "contributivo")


def test_periodi_coincidenti_per_intero_nella_misura():
    doppio = quote(caso(("FPLD", 1990, 2001, 20000), ("COM", 1996, 2005, 10000), ("FPLD", 2006, 2011, 20000)))
    singolo = quote(caso(("COM", 1996, 2005, 10000), ("FPLD", 2006, 2017, 20000)))
    assert doppio["COM"].annua == pytest.approx(singolo["COM"].annua)


@pytest.mark.parametrize("dal,atteso", [(1989, True), (1991, False)])
def test_avviso_sui_redditi_prima_del_luglio_1990(dal, atteso):
    i = vecchiaia(caso(("ART", dal, 2000, 10000), ("FPLD", 2001, 2012, 20000)))
    assert any("30/6/1990" in a for a in i.avvisi) == atteso


def test_anzianita_e_senza_lavoro_dipendente():
    c = caso(("ART", 1976, 2013, 10000), ("COM", 2014, 2018, 10000), principale="ART")
    e = esito(c, "totalizzazione_anzianita")
    assert e.diritto and [q.gestione for q in e.importo.quote] == ["ART", "COM"]
    assert e.importo.quota_fpld_annua is None
    assert not any("lavoro dipendente" in a for a in e.importo.avvisi)


def test_resoconto_e_json():
    r = simula(caso(("ART", 1984, 1995, 10000), ("FPLD", 2000, 2011, 20000)), IPOTESI)
    testo = resoconto_testo(r)
    assert "Totale lordo in totalizzazione" in testo and "Quota artigiani (contributivo)" in testo
    e = next(x for x in json.loads(resoconto_json(r))["esiti_cumulo"] if x["codice"] == "totalizzazione_vecchiaia")
    assert [q["gestione"] for q in e["importo"]["quote"]] == ["FPLD", "ART"]
    assert e["importo"]["lordo_annuo"] == pytest.approx(sum(q["annua"] for q in e["importo"]["quote"]))
