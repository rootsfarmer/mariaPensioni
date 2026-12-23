"""COMP2. Controlli incrociati sui resoconti, solo esempi inventati."""

from datetime import date
from dataclasses import replace
import json
from pathlib import Path

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.opzioni import confronto
from mariapensioni.report_testo import resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi


ESEMPI = Path(__file__).resolve().parents[1] / "esempi"
IPOTESI = Ipotesi(data_elaborazione=date(2026, 4, 1))


def risultato(nome, **variazioni):
    caso = leggi_caso(ESEMPI / f"{nome}.toml")
    caso.nome = "Segnaposto riservato"
    for campo, valore in variazioni.items():
        setattr(caso, campo, valore)
    return anonimizza(simula(caso, IPOTESI))


def pagine_pdf(r, tmp_path):
    pytest.importorskip("reportlab")
    reader = pytest.importorskip("pypdf").PdfReader
    from mariapensioni.prospetto import salva_pdf

    pagine = reader(salva_pdf(r, tmp_path / "confronto.pdf")).pages
    return [" ".join(p.extract_text().split()) for p in pagine]


def quadro_testo(r):
    return " ".join(resoconto_testo(r).split("POSIZIONE")[0].split())


@pytest.mark.parametrize("nome,campi,indicazione", [
    ("enti_locali", {"retribuzioni": []}, "Completare retribuzioni e servizio"),
    ("stato", {"ultima_retribuzione_annua": None}, "ultima_retribuzione_annua"),
    ("sistema_misto", {"settimane_al_1992": None}, "settimane_al_1992"),
])
def test_motivo_concreto_quando_manca_la_stima(nome, campi, indicazione, tmp_path):
    r = risultato(nome, **campi)
    opzioni = confronto(r)["opzioni"]
    sospese = [v for v in opzioni if v["lordo_mensile_13"] is None]
    assert sospese and all(indicazione in v["motivo_senza_importo"] for v in sospese)
    assert all(v["lordo_annuo"] is None for v in sospese)
    assert all("motivo_senza_importo" not in v for v in opzioni if v not in sospese)
    assert any(indicazione in e.get("motivo_senza_importo", "") for e in sintesi(r)["esiti"])
    assert indicazione in quadro_testo(r)
    assert indicazione in pagine_pdf(r, tmp_path)[0]


def test_nessuna_stima_su_soglia_da_verificare(tmp_path):
    r = risultato("enti_locali", primo_contributo=date(1998, 1, 1), settimane_totali=28 * 52,
                  settimane_al_1992=0, settimane_al_1994=0, settimane_al_1995=0, retribuzioni=[],
                  ultima_retribuzione_annua=None, settimane_annue_future=0, retribuzione_annua_futura=0)
    dati = confronto(r)
    sospesa = next(v for v in dati["senza_decorrenza"] if v["esito"] == "da verificare")
    assert "decorrenza" not in sospesa and "lordo_annuo" not in sospesa
    motivo = sospesa["motivo_senza_importo"]
    assert "Completare retribuzioni" in motivo and "Soglia" in motivo
    assert all(v["lordo_mensile_13"] is None for v in dati["opzioni"])
    pagina = pagine_pdf(r, tmp_path)[0]
    for quadro in [quadro_testo(r), pagina, dati["avvertenza"]]:
        assert "non si sommano" not in quadro and "Nessun importo stimabile" in quadro
    assert motivo in quadro_testo(r) and motivo in pagina


def test_avvertenze_per_la_sola_stima_in_cumulo(tmp_path):
    r = risultato("cumulo", settimane_annue_future=52, retribuzione_annua_futura=18000)
    dati = confronto(r)
    prima, *altre = dati["opzioni"]
    attesi = list(r.esiti_cumulo[0].importo.avvisi)
    assert any("Esclusi i versamenti futuri" in a for a in attesi)
    assert prima["avvisi"] == attesi
    assert not any("avvisi" in voce for voce in altre if voce["gruppo"] == "FPLD")
    assert prima["lordo_mensile_13"] == 684.23 and prima["lordo_annuo"] == 8894.99
    assert "Segnaposto riservato" not in json.dumps(dati)
    for quadro in [quadro_testo(r), pagine_pdf(r, tmp_path)[0]]:
        assert all(avviso in quadro for avviso in attesi)


def test_due_stime_con_avvisi_diversi_non_si_confondono(tmp_path):
    # Prova della presentazione. Gli importi sono fittizi, indipendenti dalle formule.
    r = risultato("cumulo")
    cumulo, totale = [e for e in r.esiti_cumulo if e.diritto and e.decorrenza]
    avviso = "Avviso di prova per la sola totalizzazione."
    importo = replace(cumulo.importo, quota_fpld_annua=9000, quota_gs_annua=4000,
                      lordo_mensile_13=1000, lordo_annuo=13000, avvisi=(avviso,),
                      dettaglio_contributivo=())
    r.esiti_cumulo = [cumulo, replace(totale, importo=importo, motivo_senza_importo=None)]
    prima, seconda = confronto(r)["opzioni"][:2]
    assert avviso not in prima["avvisi"] and seconda["avvisi"] == [avviso]
    assert seconda["lordo_mensile_13"] == 1000 and seconda["lordo_annuo"] == 13000
    assert "motivo_senza_importo" not in seconda
    testo = resoconto_testo(r)
    assert testo.count("Totale lordo in cumulo") == 1
    assert testo.count("Totale lordo in totalizzazione") == 1
    assert quadro_testo(r).count(avviso) == 1
    pagina = pagine_pdf(r, tmp_path)[0]
    assert "1.000,00" in pagina and "13.000,00" in pagina and pagina.count(avviso) == 1


def test_cumulo_sospeso_non_eredita_avvisi_di_un_importo():
    r = risultato("cumulo", anni_incompleti_cumulo=[2010])
    prima = confronto(r)["opzioni"][0]
    assert "2010" in prima["motivo_senza_importo"] and "avvisi" not in prima


def test_cause_diverse_per_le_quote_non_vengono_attribuite_a_caso():
    r = risultato("stato", ultima_retribuzione_annua=None)
    r.avvisi.append("Quote retributive non calcolate: altro avviso di prova.")
    for voce in confronto(r)["opzioni"]:
        assert voce["motivo_senza_importo"] == "Quote retributive non calcolate. Controllare i dati negli avvisi."


def test_avvisi_cumulo_anche_nel_confronto_ia():
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    dati = json.loads(calcola_pensione(str(ESEMPI / "cumulo.toml"), formato="opzioni",
                                      data_elaborazione="2026-04-01"))
    assert dati["anonimo"]
    assert dati["opzioni"] == confronto(risultato("cumulo"))["opzioni"]
    assert any("Stima su periodi mensili" in a for a in dati["opzioni"][0]["avvisi"])


def test_computo_richiesto_distinto_dal_confronto(tmp_path):
    r = risultato("misto_con_computo", computo_gs=True)
    assert r.esiti and not r.esiti_computo
    assert all(v["gruppo"] == "Computo GS" for v in confronto(r)["opzioni"])
    assert "Computo GS" in quadro_testo(r)
    pagine = pagine_pdf(r, tmp_path)
    assert "Computo GS, confronto" not in pagine[0]
    assert "Pensione di vecchiaia (Computo GS)" in " ".join(pagine)
    assert "Pensione di vecchiaia (FPLD)" not in " ".join(pagine)
    confronto_base = confronto(risultato("misto_con_computo"))
    assert any(v["gruppo"] == "Computo GS, confronto" for v in confronto_base["opzioni"])


def test_altre_gestioni_escluse_segnalate_in_prima_pagina(tmp_path):
    altre = ["artigiani: 312 settimane (1998-2003)", "Appunto riservato: 20 settimane (2005-2006)"]
    r = risultato("sistema_misto", altre_gestioni=altre)
    testo = "non comprende le quote di artigiani: 312 settimane (1998-2003)"
    for quadro in (quadro_testo(r), pagine_pdf(r, tmp_path)[0], confronto(r)["avvertenza"]):
        assert testo in quadro and "Appunto riservato" not in quadro
    # Nessun avviso se non ci sono altre gestioni o se la quota è già nel cumulo.
    for senza in (risultato("sistema_misto"), risultato("cumulo")):
        assert "non comprende le quote" not in quadro_testo(senza)
