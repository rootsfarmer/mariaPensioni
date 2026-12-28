"""ART16. Pensione liquidata nella gestione di artigiani o commercianti. Solo dati INVENTATI."""

from dataclasses import replace
from datetime import date

from test_cumulo_autonomi import DOMANDA, IPOTESI, caso, esito

from mariapensioni.cumulo import valuta_cumulo
from mariapensioni.normativa import Normativa
from mariapensioni.opzioni import alternative
from mariapensioni.report_testo import resoconto_testo
from mariapensioni.simulazione import simula


def codici(c):
    return [e.codice for e in valuta_cumulo(c, Normativa(), DOMANDA)]


def test_senza_gestione_separata_al_posto_del_cumulo():
    carriera = (("FPLD", 1985, 1996, 9000), ("ART", 1997, 2010, 10000))
    attesi = ["vecchiaia", "anticipata"]
    assert codici(caso(*carriera))[:2] == ["autonoma_" + x for x in attesi]
    assert codici(caso(*carriera, ("GS", 2011, 2012, 9000)))[:2] == ["cumulo_" + x for x in attesi]
    # Dipendente e Gestione Separata, senza autonomi: resta il cumulo.
    assert codici(caso(("FPLD", 1985, 1996, 9000), ("GS", 1997, 2010, 9000)))[:2] == ["cumulo_" + x for x in attesi]


def test_le_quote_non_dipendono_dal_nome():
    """Aggiungere la Gestione Separata cambia il nome ma non le quote delle altre due gestioni."""
    carriera = (("FPLD", 1985, 1996, 9000), ("ART", 1997, 2010, 10000))
    autonoma = {q.gestione: q.annua for q in esito(caso(*carriera)).importo.quote}
    cumulo = {q.gestione: q.annua for q in esito(caso(*carriera, ("GS", 2011, 2012, 9000))).importo.quote}
    assert autonoma == {g: cumulo[g] for g in ("FPLD", "ART")}


def test_liquida_l_ultima_gestione_autonoma():
    prima_art = caso(("ART", 1985, 1996, 9000), ("COM", 1997, 2010, 10000), principale="ART")
    assert esito(prima_art).nome == "Pensione di vecchiaia nella gestione commercianti"
    # Il lavoro dipendente finale non cambia la gestione che liquida.
    dopo_fpld = caso(("ART", 1985, 1996, 9000), ("FPLD", 1997, 2010, 10000))
    assert esito(dopo_fpld).nome == "Pensione di vecchiaia nella gestione artigiani"
    insieme = caso(("ART", 1985, 2010, 9000), ("COM", 1997, 2010, 10000), principale="ART")
    assert esito(insieme).nome == "Pensione di vecchiaia nella gestione artigiani o commercianti"


def test_diritto_gia_da_dipendente():
    testo = "soli contributi da dipendente danno già diritto"
    assert testo in " ".join(esito(caso(("FPLD", 1980, 1999, 9000), ("COM", 2000, 2010, 10000))).note)
    assert testo not in " ".join(esito(caso(("FPLD", 1981, 1999, 9000), ("COM", 2000, 2010, 10000))).note)


def test_pensione_gia_in_pagamento():
    e = esito(caso(("FPLD", 1980, 1999, 9000), ("COM", 2000, 2010, 10000), pensione_diretta=True))
    assert (e.diritto, e.stato, e.importo) == (None, "da_verificare", None)
    assert "supplemento" in " ".join(e.note)


def test_nomi_in_resoconto_e_opzioni():
    r = simula(caso(("FPLD", 1985, 1996, 9000), ("ART", 1997, 2010, 10000)), IPOTESI)
    testo = resoconto_testo(r)
    assert "GESTIONE AUTONOMA E TOTALIZZAZIONE" in testo and "Totale lordo nella gestione autonoma" in testo
    assert "{gestione}" not in testo and "Cumulo - " not in testo
    assert "Pensione di vecchiaia nella gestione artigiani" in [a.nome for a in alternative(r)]


def test_dati_da_correggere_senza_righe_doppie():
    c = replace(caso(("FPLD", 1985, 1996, 9000), ("ART", 1997, 2010, 10000)), data_riferimento=date(2009, 1, 1))
    esiti = valuta_cumulo(c, Normativa(), DOMANDA)
    assert {e.stato for e in esiti[:-1]} == {"da_verificare"}
    assert not any("{" in e.nome or e.codice.startswith("autonoma") for e in esiti)
