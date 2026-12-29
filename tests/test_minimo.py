"""Integrazione al minimo con i redditi. Numeri fatti a mano con il minimo 2026: 611,85 x 13 = 7.954,05."""

from datetime import date

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.confronti import messaggio_per_assistito
from mariapensioni.minimo import Redditi, integrazione_annua, leggi_redditi
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.opzioni import alternative, confronto
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi

MINIMO = 7954.05


@pytest.mark.parametrize("pensione, propri, coniuge, attesa", [
    (5000, 0, None, 2954.05),          # intera: 7.954,05 - 5.000
    (5000, 12954.05, None, 2954.05),   # al limite di 15.908,10 mancano ancora 2.954,05: resta intera
    (5000, 14000, None, 1908.10),      # ridotta: 15.908,10 - 14.000
    (5000, 15908.10, None, 0),         # al limite non resta niente
    (5000, 20000, None, 0),
    (0, 0, 23862.15, 7954.05),         # tabella INPS: intera con redditi della coppia fino a 23.862,15
    (5000, 0, 30000, 1816.20),         # 31.816,20 - 30.000
    (5000, 0, 31816.20, 0),
    (5000, 1000, 30000, 816.20),       # nella coppia contano anche i redditi propri
    (5000, 14000, 0, 1908.10),         # vale il limite personale, più basso
    (9000, 0, 0, 0),                   # pensione già sopra il minimo
])
def test_integrazione_annua(pensione, propri, coniuge, attesa):
    assert integrazione_annua(pensione, MINIMO, Redditi(propri, coniuge)) == pytest.approx(attesa, abs=0.001)


def test_redditi_indicati_e_non_indicati():
    assert leggi_redditi(None) is None
    assert leggi_redditi(0) == Redditi(0)
    for propri, coniuge in ((None, 100), (-1, None), (float("nan"), None), (True, None)):
        with pytest.raises(ValueError):
            leggi_redditi(propri, coniuge)


def risultato(**redditi):
    caso = Caso(sesso="F", data_nascita=date(1960, 1, 10), data_riferimento=date(2026, 1, 1),
                primo_contributo=date(1990, 1, 1), settimane_totali=1100, settimane_al_1992=156, settimane_al_1995=312,
                settimane_annue_future=0, altre_gestioni=[],
                retribuzioni=[AnnoRetributivo(anno=a, imponibile=6000) for a in range(1990, 2026)])
    return simula(caso, Ipotesi.da_percentuali(3, 1.5, date(2026, 6, 1), **redditi))


def vecchiaia(r):
    return next(v for v in alternative(r) if v.nome == "Pensione di vecchiaia")


def test_nel_risultato_completo():
    senza, intera = vecchiaia(risultato()), vecchiaia(risultato(altri_redditi=0))
    assert senza.mensile < 611.85 and intera.integrato == pytest.approx(senza.integrato) == pytest.approx(611.85)
    ridotta = vecchiaia(risultato(altri_redditi=15900))
    assert ridotta.integrato == pytest.approx(senza.mensile + 8.10 / 13)  # 15.908,10 - 15.900
    assert vecchiaia(risultato(altri_redditi=16000)).integrato is None
    assert "se spettante" in resoconto_testo(risultato()) and "se spettante" not in resoconto_testo(risultato(altri_redditi=0))


def test_con_altri_redditi_il_netto_non_si_mostra():
    con, senza = risultato(altri_redditi=5000), risultato(altri_redditi=0, redditi_coniuge=5000)
    assert "Netto non calcolato" in resoconto_testo(con) and "netto_mensile" not in str(confronto(con)) + str(sintesi(con))
    assert "Netto non calcolato" not in resoconto_testo(senza) and "netto_mensile" in str(confronto(senza))
    assert "con_integrazione_al_minimo" in str(sintesi(senza))
    assert "integrazione al minimo" in messaggio_per_assistito(alternative(senza))


def test_i_redditi_non_escono_nei_risultati_anonimi():
    r = anonimizza(risultato(altri_redditi=4321, redditi_coniuge=8765))
    assert not any(cifra in resoconto_json(r) + resoconto_testo(r) for cifra in ("4321", "4.321", "8765", "8.765"))
    assert '"redditi"' not in resoconto_json(risultato())


def test_esempi_calcolati_da_un_altra_ia():
    # Tre casi inventati della ricerca INT1: 211,85, 211,85 e 146,78 euro al mese.
    for redditi, attesa in ((Redditi(9000), 211.85), (Redditi(0, 20000), 211.85), (Redditi(14000), 146.78)):
        assert integrazione_annua(5200, MINIMO, redditi) / 13 == pytest.approx(attesa, abs=0.005)


def in_cumulo(dal=1990, **redditi):
    """5 anni e più da dipendente e poi Gestione Separata: due quote basse."""
    from mariapensioni.manuale import Persona, Riga, caso_da_righe
    caso = caso_da_righe(Persona("F", date(1960, 1, 10), date(2026, 1, 1)), [
        Riga(date(dal, 1, 1), date(2011, 12, 31), retribuzione=6000 * (2012 - dal)),
        Riga(date(2012, 1, 1), date(2025, 12, 31), "GS", retribuzione=84_000, contributi=21_000)])
    r = simula(caso, Ipotesi.da_percentuali(3, 1.5, date(2026, 6, 1), **redditi))
    return r, {e.codice: e for e in r.esiti_cumulo}


def test_nel_cumulo_conta_il_totale_delle_quote():
    r, senza = in_cumulo()
    i = senza["cumulo_vecchiaia"].importo
    assert len(i.quote) == 2 and i.lordo_mensile_13 < 611.85 and i.integrato == pytest.approx(611.85)
    assert any("Verificare i redditi" in a for a in i.avvisi)
    r, con = in_cumulo(altri_redditi=0, redditi_coniuge=31_000)
    i = con["cumulo_vecchiaia"].importo
    assert i.integrato == pytest.approx(i.lordo_mensile_13 + 816.20 / 13)  # 31.816,20 - 31.000
    riga = next(o for o in confronto(r)["opzioni"] if o["gruppo"] == "Con integrazione al minimo"
                and o["prestazione"] == senza["cumulo_vecchiaia"].nome)
    # L'annuo è quello integrato, non il totale delle quote.
    assert riga["lordo_annuo"] == pytest.approx(i.lordo_annuo + 816.20, abs=0.01)
    assert "con_integrazione_al_minimo" in str(sintesi(r))
    assert in_cumulo(altri_redditi=16_000)[1]["cumulo_vecchiaia"].importo.integrato is None


def test_cumulo_tutto_contributivo_e_totalizzazione_restano_fuori():
    _, contributivo = in_cumulo(dal=1996, altri_redditi=0)
    _, misto = in_cumulo(altri_redditi=0)
    for e in (contributivo["cumulo_vecchiaia"], misto["totalizzazione_vecchiaia"]):
        assert e.importo.integrato is None and any("non è inclusa" in a for a in e.importo.avvisi)


def test_pensione_nella_gestione_autonoma():
    from mariapensioni.manuale import Persona, Riga, caso_da_righe

    def autonoma(dal, **redditi):
        caso = caso_da_righe(Persona("F", date(1960, 1, 10), date(2026, 1, 1)), [
            Riga(date(dal, 1, 1), date(2005, 12, 31), retribuzione=6000 * (2006 - dal)),
            Riga(date(2006, 1, 1), date(2025, 12, 31), "ART", retribuzione=120_000)])
        r = simula(caso, Ipotesi.da_percentuali(3, 1.5, date(2026, 6, 1), **redditi))
        return next(e.importo for e in r.esiti_cumulo if e.codice == "autonoma_vecchiaia")

    assert autonoma(1990).integrato == pytest.approx(611.85)
    i = autonoma(1990, altri_redditi=15_000)
    assert i.integrato == pytest.approx(i.lordo_mensile_13 + 908.10 / 13)  # 15.908,10 - 15.000
    assert autonoma(1996, altri_redditi=0).integrato is None  # tutta contributiva
