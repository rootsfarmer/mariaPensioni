"""Netto stimato: numeri calcolati a mano con le regole 2026. Casi e persone inventati."""
import json
from dataclasses import replace
from datetime import date

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.confronti import messaggio_per_assistito
from mariapensioni.modelli import Caso, Ipotesi
from mariapensioni.netto import (
    addizionale_comunale, addizionale_regionale, calcola_netto, comuni, detrazione_pensione, fisco, regioni,
    spiega_netto, trova_residenza,
)
from mariapensioni.opzioni import alternative, confronto
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi


def risultato(**residenza):
    caso = Caso(nome="Persona Inventata", sesso="F", data_nascita=date(1960, 5, 10), data_riferimento=date(2025, 12, 31),
                primo_contributo=date(1996, 1, 1), settimane_totali=1300, retribuzione_annua_futura=24000)
    return simula(caso, Ipotesi.da_percentuali(3.0, 1.5, date(2026, 12, 28), **residenza))


def test_esempio_completo_passo_per_passo():
    # IRPEF 4.140 - (700 + 1.255 x 0,5128) = 2.796,436. Regionale 199,50 + 63,90. Comunale Monteroni 0,77%.
    n = calcola_netto(18000, trova_residenza(comune="Monteroni di Lecce"))
    assert (round(n.irpef, 3), round(n.regionale, 2), round(n.comunale, 2)) == (2796.436, 263.40, 138.60)
    assert n.annuo == pytest.approx(14801.564) and n.mensile == pytest.approx(14801.564 / 13)


@pytest.mark.parametrize("reddito, attesa", [
    (8500, 1955), (8501, 700 + 1255 * 0.9999), (25000, 700 + 1255 * 0.1538), (25001, 750 + 1255 * 0.1537),
    (28000, 750), (29000, 700 * 0.9545 + 50), (29001, 700 * 0.9545), (50000, 0), (60000, 0),
])
def test_detrazione_ai_confini(reddito, attesa):
    assert detrazione_pensione(reddito) == pytest.approx(attesa)


def test_irpef_su_tre_scaglioni():
    assert calcola_netto(60000).irpef == pytest.approx(28000 * .23 + 22000 * .33 + 10000 * .43)


def test_senza_irpef_non_si_pagano_le_addizionali():
    n = calcola_netto(8000, trova_residenza(comune="Lecce"))
    assert n.annuo == 8000


@pytest.mark.parametrize("regione, reddito, attesa", [
    ("Puglia", 30000, 15000 * .0133 + 13000 * .0213 + 2000 * .0323),
    ("Molise", 20000, 15000 * .0203 + 5000 * .0223),  # vale la seconda pubblicazione
    ("Lazio", 28000, 28000 * .0173), ("Lazio", 29000, 15000 * .0173 + 14000 * .0333 - 60),
    ("Friuli-Venezia Giulia", 15000, 105), ("Friuli-Venezia Giulia", 16000, 16000 * .0123),
    ("Trento", 30000, 0), ("Trento", 31000, 31000 * .0123),
    ("Valle d'Aosta", 15000, 0), ("Valle d'Aosta", 15001, 15001 * .0123),
    ("Umbria", 28000, 28000 * .0123), ("Umbria", 30000, 15000 * .0173 + 13000 * .0302 + 2000 * .0312 - 150),
    ("Bolzano", 20000, 0), ("Bolzano", 60000, 50000 * .0123 + 10000 * .0173 - 430.5 - 50),
    ("Bolzano", 100000, 50000 * .0123 + 50000 * .0173 - 125),
])
def test_regole_particolari_delle_regioni(regione, reddito, attesa):
    assert addizionale_regionale(reddito, regione) == pytest.approx(attesa)


def test_esenzione_comunale_e_scaglioni():
    lecce = trova_residenza(comune="LECCE").comune
    assert addizionale_comunale(12500, lecce) == 0
    assert addizionale_comunale(12501, lecce) == pytest.approx(12501 * .008)  # su tutto il reddito
    assert addizionale_comunale(30000, lecce) == pytest.approx(28000 * .008 + 2000 * .012)


def test_ogni_comune_ha_una_regione_e_fasce_ordinate():
    assert len(comuni()) > 7800 and len(fisco()["regionale"]["regioni"]) == 21
    for c in comuni():
        assert c.provincia in regioni()
        limiti = [limite for limite, _ in c.aliquote]
        assert limiti == sorted(limiti) and (not limiti or limiti[-1] == float("inf"))
        assert all(0 < aliquota <= 1.2 for _, aliquota in c.aliquote if aliquota)


def test_ricerca_della_residenza():
    assert trova_residenza() is None and trova_residenza("", " ") is None
    assert trova_residenza("puglia").regione == "Puglia"
    assert trova_residenza("valle d aosta").regione == "Valle d'Aosta"
    assert trova_residenza(comune="Castro (LE)").regione == "Puglia"
    assert trova_residenza("Lombardia", "castro").comune.provincia == "BG"
    with pytest.raises(ValueError, match="più Comuni"):
        trova_residenza(comune="Castro")
    with pytest.raises(ValueError, match="Comune non trovato"):
        trova_residenza("Lazio", "Lecce")
    with pytest.raises(ValueError, match="Regione non riconosciuta"):
        trova_residenza("Salento")


def test_la_spiegazione_dice_che_cosa_manca():
    assert "Mancano le addizionali" in spiega_netto(None)
    assert "Manca l'addizionale comunale" in spiega_netto(trova_residenza("Puglia"))
    ignoto = trova_residenza(comune="Moretta")
    assert "va verificata" in spiega_netto(ignoto) and calcola_netto(18000, ignoto).comunale == 0


def test_stesso_netto_in_tutti_i_formati():
    r = risultato(comune="Lecce")
    voce = next(v for v in alternative(r) if v.mensile is not None)
    atteso = round(calcola_netto(voce.lordo_annuo(voce.mensile), r.ipotesi.residenza).mensile, 2)
    assert next(v for v in confronto(r)["opzioni"] if v["lordo_mensile_13"])["netto_mensile_13_stimato"] == atteso
    assert atteso in [e.get("netto_mensile_13_stimato") for e in sintesi(r)["esiti"]]
    in_euro = f"{atteso:,.2f}".translate(str.maketrans(",.", ".,"))
    assert in_euro in resoconto_testo(r) and in_euro in messaggio_per_assistito(alternative(r), r.ipotesi.residenza)


def test_il_risultato_anonimo_non_dice_il_comune():
    r = anonimizza(risultato(comune="Monteroni di Lecce"))
    for testo in (resoconto_testo(r), resoconto_json(r), json.dumps(confronto(r)), json.dumps(sintesi(r))):
        assert "Monteroni" not in testo and "Comune indicato" in testo.encode().decode()
    assert calcola_netto(18000, r.ipotesi.residenza).comunale == pytest.approx(138.60)


def test_senza_residenza_il_json_completo_non_cambia():
    assert "residenza" not in json.loads(resoconto_json(risultato()))["ipotesi"]
    assert replace(Ipotesi()).residenza is None
