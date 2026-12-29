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
    # Limite esatto della coppia diviso in due: 1.000,01 + 30.816,19 = 31.816,20. Non deve restare un residuo.
    (5000, 1000.01, 30816.19, 0),
    (5000, 0.01, 31816.19, 0),
    (5000, 1000.01, 30816.18, 0.01),
])
def test_integrazione_annua(pensione, propri, coniuge, attesa):
    calcolata = integrazione_annua(pensione, MINIMO, Redditi(propri, coniuge))
    assert calcolata == pytest.approx(attesa, abs=0.001) and (calcolata > 0) == (attesa > 0)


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


def test_totalizzazione_resta_fuori():
    _, misto = in_cumulo(altri_redditi=0)
    i = misto["totalizzazione_vecchiaia"].importo
    assert i.integrato is None and any("non è inclusa" in a for a in i.avvisi)


def test_la_spiegazione_sta_accanto_all_importo():
    # Finestra, PDF e JSON delle opzioni leggono gli avvisi dell'alternativa.
    for redditi, testo in (({}, "Verificare i redditi"), ({"altri_redditi": 0}, "minimo intera"),
                           ({"altri_redditi": 16_000}, "non spetta")):
        r = risultato(**redditi)
        avvisi = vecchiaia(r).avvisi
        assert len(avvisi) == 1 and testo in avvisi[0]
        assert avvisi[0] in next(o for o in confronto(r)["opzioni"] if o["prestazione"] == "Pensione di vecchiaia")["avvisi"]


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


# Chi ha solo contributi dal 1996: la vecchiaia chiede una pensione pari almeno all'assegno sociale (546,24 nel 2026).

def solo_dal_1996(annuo, seconda="ART", dal=1996, nascita=date(1958, 2, 12), **ipotesi):
    from mariapensioni.manuale import Persona, Riga, caso_da_righe
    caso = caso_da_righe(Persona("F", nascita, date(2026, 1, 1)), [
        Riga(date(dal, 1, 1), date(2009, 12, 31), retribuzione=annuo * (2010 - dal)),
        Riga(date(2010, 1, 1), date(2025, 12, 31), seconda, retribuzione=annuo * 16,
             contributi=annuo * 4 if seconda == "GS" else 0)])
    for campo, valore in ipotesi.items():
        setattr(caso, campo, valore)
    r = simula(caso, Ipotesi.da_percentuali(3, 1.5, date(2026, 6, 1), altri_redditi=0))
    return r, next(e for e in r.esiti_cumulo if e.codice in ("autonoma_vecchiaia", "cumulo_vecchiaia"))


@pytest.mark.parametrize("seconda", ["ART", "COM", "GS"])
def test_sotto_l_assegno_sociale_non_c_e_diritto(seconda):
    r, e = solo_dal_1996(5500, seconda)
    assert (e.diritto, e.stato, e.decorrenza, e.importo) == (False, "importo_minimo_mancante", None, None)
    assert "546,24" in e.motivo_senza_importo and "dieci anni" in e.motivo_senza_importo
    assert e.nome not in [v.nome for v in alternative(r)]
    for testo in (resoconto_testo(r), str(confronto(r)), str(sintesi(r))):
        assert "importo minimo mancante" in testo.replace("_", " ")


@pytest.mark.parametrize("seconda", ["ART", "GS"])
def test_sopra_l_assegno_sociale_la_data_non_cambia(seconda):
    _, e = solo_dal_1996(12_000, seconda)
    assert e.stato == "diritto_maturato" and e.decorrenza == date(2026, 7, 1)
    assert e.importo.lordo_mensile_13 >= 546.24 and e.importo.integrato is None
    assert any("minimo non spetta" in a for a in e.importo.avvisi)


def test_poco_sotto_la_soglia_la_decorrenza_si_sposta():
    """La data trovata è la prima buona: a dicembre 2026 sono 538,12 euro, a gennaio 2027 cambiano i coefficienti."""
    basso = solo_dal_1996(5500)[1].motivo_senza_importo
    assert "290,81" in basso
    annuo = 5500 * 530 / 290.81  # quote proporzionali ai redditi: circa 530 euro al mese alla prima data
    r, e = solo_dal_1996(annuo)
    assert e.diritto and e.stato == "diritto_maturabile" and e.decorrenza == date(2027, 1, 1)
    assert e.importo.lordo_mensile_13 == pytest.approx(563.54, abs=0.01)
    assert any("la decorrenza si sposta" in a and "530," in a for a in e.importo.avvisi)


def test_con_lavoro_prima_del_1996_l_importo_minimo_non_serve():
    _, e = solo_dal_1996(5500, dal=1995)
    assert e.stato == "diritto_maturato" and e.importo.lordo_mensile_13 < 546.24


def test_con_versamenti_futuri_l_esito_resta_da_verificare():
    _, e = solo_dal_1996(5500, settimane_annue_future=52, retribuzione_annua_futura=5500)
    assert e.diritto is None and e.stato == "da_verificare" and "versamenti futuri" in e.motivo_senza_importo


def test_senza_importo_il_minimo_richiesto_non_si_verifica():
    from dataclasses import replace
    r, _ = solo_dal_1996(12_000)
    caso = replace(r.caso, retribuzioni=[x for x in r.caso.retribuzioni if x.anno != 2015])
    e = next(e for e in simula(caso, r.ipotesi).esiti_cumulo if e.codice == "autonoma_vecchiaia")
    # Il diritto per età e contributi resta visibile, ma si dice che cosa non è stato controllato.
    assert e.importo is None and "2015" in e.motivo_senza_importo and "assegno sociale" in e.motivo_senza_importo
