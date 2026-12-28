"""AUT1. Artigiani e commercianti nel cumulo. Solo dati INVENTATI.

I conti di controllo sono scritti qui per esteso, con i coefficienti 2026 copiati
dalle tabelle INPS (msg. 707/2026), senza usare le funzioni del programma.
"""

import json
from collections import Counter
from dataclasses import replace
from datetime import date
from math import prod

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cumulo import valuta_cumulo
from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.importi_cumulo import settimane_totali_al_1995
from mariapensioni.input_caso import caso_da_dizionario, leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi, PeriodoAssicurativo
from mariapensioni.normativa import Normativa
from mariapensioni.opzioni import confronto
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi
from test_import_estratto import _riga
from test_periodi_estratto import estratto, fpld, gs  # noqa: F401 (estratto è una fixture)

DOMANDA = date(2025, 12, 31)
IPOTESI = Ipotesi(data_elaborazione=DOMANDA)
COEFFICIENTE_67 = 0.05608  # 67 anni, biennio 2025-2026

# Rivalutazione dei redditi per le pensioni del 2026.
QUOTA_A = {1994: 1.9167, 1995: 1.8010, 1996: 1.7223, 1997: 1.6969, 1998: 1.6676, 1999: 1.6421,
           2000: 1.6004, 2001: 1.5590, 2002: 1.5214, 2003: 1.4847}
QUOTA_B = {1988: 3.5591, 1989: 3.3141, 1990: 3.1006, 1991: 2.8923, 1992: 2.7234, 1993: 2.5939,
           1994: 2.4768, 1995: 2.3330, 1996: 2.2281, 1997: 2.1732, 1998: 2.1182, 1999: 2.0688,
           2000: 2.0011, 2001: 1.9334, 2002: 1.8722, 2003: 1.8124}
# Tassi di capitalizzazione: la riga dell'anno rivaluta il montante al 31/12 di quell'anno.
TASSI = {2012: 1.001643, 2013: 1.0, 2014: 1.005058, 2015: 1.004684, 2016: 1.005205, 2017: 1.013478,
         2018: 1.018254, 2019: 1.019199, 2020: 1.0, 2021: 1.009756, 2022: 1.023082, 2023: 1.036622,
         2024: 1.040445}


def rivalutato(anno):
    """Quanto vale nel 2026 un euro di contributi versato nell'anno."""
    return prod(TASSI[a] for a in range(anno, 2025))


def caso(*carriere, principale="FPLD", **altro):
    """carriere: (gestione, primo anno, ultimo anno, reddito annuo). Donna, 67 anni il 31/12/2025."""
    periodi = [PeriodoAssicurativo(g, date(a, 1, 1), date(b, 12, 31)) for g, a, b, _ in carriere]
    righe = [AnnoRetributivo(anno=anno, imponibile=reddito, gestione=g, aliquota=25 if g == "GS" else None)
             for g, a, b, reddito in carriere for anno in range(a, b + 1)]
    proprie = [r for r in righe if r.gestione == principale]

    def fino(anno):
        return 52 * sum(r.anno <= anno for r in proprie)

    return Caso(sesso="F", data_nascita=date(1958, 12, 31), data_riferimento=DOMANDA, gestione=principale,
                primo_contributo=min(p.dal for p in periodi), settimane_totali=52 * len(proprie),
                settimane_al_1992=fino(1992), settimane_al_1995=fino(1995), settimane_al_2011=fino(2011),
                settimane_annue_future=0, altre_gestioni=sorted({c[0] for c in carriere} - {principale}),
                periodi=periodi, retribuzioni=righe, **altro)


def esito(c, tipo="vecchiaia"):
    """Con la Gestione Separata è un cumulo, senza è la pensione nella gestione autonoma: le quote sono le stesse."""
    return next(e for e in valuta_cumulo(c, Normativa(), DOMANDA) if e.codice in (tipo, "cumulo_" + tipo, "autonoma_" + tipo))


def quote(c):
    e = esito(c)
    assert e.importo, e.motivo_senza_importo or e.note
    assert e.importo.lordo_annuo == pytest.approx(sum(q.annua for q in e.importo.quote))
    return {q.gestione: q for q in e.importo.quote}


def test_misto_artigiano_e_dipendente():
    # Al 1995 solo 2 anni da artigiano: sistema misto. L'artigiano ha soltanto la quota B:
    # 2 anni x 2% x media di 12.000 euro rivalutati (1994 e 1995).
    # Il dipendente, dal 2002, è tutto contributivo.
    q = quote(caso(("ART", 1994, 1995, 12000), ("FPLD", 2002, 2019, 20000)))
    assert (q["ART"].sistema, q["FPLD"].sistema) == ("misto", "contributivo")
    assert q["ART"].annua == pytest.approx(2 * 0.02 * 12000 * (2.4768 + 2.3330) / 2)


def test_quota_contributiva_con_le_aliquote_dei_commercianti():
    # 21,30% nel 2012, poi +0,45 punti l'anno, 24% dal 2018. Lo 0,48% aggiuntivo non entra nel montante.
    aliquote = {2012: 21.30, 2013: 21.75, 2014: 22.20, 2015: 22.65, 2016: 23.10, 2017: 23.55}
    q = quote(caso(("FPLD", 1996, 2011, 15000), ("COM", 2012, 2023, 30000)))
    montante = sum(30000 * aliquote.get(a, 24.0) / 100 * rivalutato(a) for a in range(2012, 2024))
    assert q["COM"].sistema == "contributivo"
    assert q["COM"].annua == pytest.approx(montante * COEFFICIENTE_67)


def test_diciotto_anni_al_1995_sommati_fra_le_gestioni():
    # 12 anni da dipendente e 8 da artigiano prima del 1996: nessuna gestione arriva a 18 da sola,
    # insieme sono 20. Tutto retributivo fino al 2011.
    q = quote(caso(("FPLD", 1976, 1987, 9000), ("ART", 1988, 2003, 10000)))
    assert {x.sistema for x in q.values()} == {"retributivo"}
    # Artigiano. Quota A: 5 anni (1988-1992), media degli ultimi 10. Quota B: 11 anni (1993-2003),
    # media di tutti i 16 anni; nessun reddito dal 1993 è sotto l'80% della media.
    quota_a = 5 * 0.02 * 10000 * sum(QUOTA_A.values()) / 10
    quota_b = 11 * 0.02 * 10000 * sum(QUOTA_B.values()) / 16
    assert q["ART"].annua == pytest.approx(quota_a + quota_b)


def test_sotto_i_diciotto_anni_resta_misto():
    # Stessa carriera da artigiano, ma 8 anni da dipendente: al 1995 sono 16.
    q = quote(caso(("FPLD", 1980, 1987, 9000), ("ART", 1988, 2003, 10000)))
    assert {x.sistema for x in q.values()} == {"misto"}


def test_retributivo_anche_per_la_gestione_iniziata_dopo_il_1995():
    # Il sistema dipende da tutte le gestioni (c. 246): 20 anni da dipendente bastano.
    # Commerciante: 8 anni di quota B, media di tutti gli 8 anni; il 2003 non è sotto l'80%.
    q = quote(caso(("FPLD", 1976, 1995, 9000), ("COM", 1996, 2003, 10000)))
    assert (q["FPLD"].sistema, q["COM"].sistema) == ("retributivo", "retributivo")
    assert q["COM"].annua == pytest.approx(8 * 0.02 * 10000 * sum(QUOTA_B[a] for a in range(1996, 2004)) / 8)


def test_la_gestione_separata_resta_contributiva():
    q = quote(caso(("FPLD", 1976, 1987, 9000), ("ART", 1988, 1995, 10000), ("GS", 2023, 2024, 10000)))
    assert [x.sistema for x in q.values()] == ["retributivo", "retributivo", "contributivo"]
    assert q["GS"].annua == pytest.approx(10000 * 0.25 * (rivalutato(2023) + rivalutato(2024)) * COEFFICIENTE_67)


def test_periodi_sovrapposti_una_volta_per_il_sistema_tutti_per_la_misura():
    # 10 anni uguali nelle due gestioni sono 10 anni, non 20: sistema misto.
    doppio = caso(("FPLD", 1986, 1995, 9000), ("COM", 1986, 1995, 10000), ("FPLD", 2006, 2017, 9000))
    q = quote(doppio)
    assert {x.sistema for x in q.values()} == {"misto"}
    # La quota da commerciante è quella che si avrebbe con gli stessi anni senza sovrapposizione.
    altra = quote(caso(("COM", 1986, 1995, 10000), ("FPLD", 2006, 2017, 9000)))
    assert q["COM"].annua == pytest.approx(altra["COM"].annua)
    assert esito(doppio).mesi_sovrapposti == 120


def test_settimane_al_1995_con_sovrapposizione_parziale():
    # 1990: 12 mesi da dipendente e 6 da artigiano, tutti in comune. 1991: 6 mesi e 6 mesi diversi.
    gennaio = 1990 * 12
    mesi = {"FPLD": set(range(gennaio, gennaio + 18)), "ART": {*range(gennaio, gennaio + 6), *range(gennaio + 18, gennaio + 24)}}
    settimane = {"FPLD": Counter({1990: 52, 1991: 26, 1996: 52}), "ART": Counter({1990: 26, 1991: 26})}
    assert settimane_totali_al_1995(settimane, mesi) == pytest.approx(104)


@pytest.mark.parametrize("gestione_principale", ["FPLD", "ART"])
def test_la_gestione_principale_non_cambia_il_cumulo(gestione_principale):
    c = caso(("FPLD", 1984, 1993, 9000), ("ART", 1994, 2011, 10000), principale=gestione_principale)
    q = quote(c)
    atteso = quote(caso(("FPLD", 1984, 1993, 9000), ("ART", 1994, 2011, 10000)))
    assert q == atteso


def test_senza_lavoro_dipendente():
    c = caso(("ART", 1994, 2013, 10000), ("GS", 2014, 2016, 10000), principale="ART")
    i = esito(c).importo
    assert i.quota_fpld_annua is None and i.sistema_fpld is None and i.quota_gs_annua > 0
    assert [q.gestione for q in i.quote] == ["ART", "GS"]
    assert not any("art. 16 L. 233/1990" in a for a in i.avvisi)
    assert "artigiani e Gestione Separata" in " ".join(esito(c).note)


def test_artigiani_e_commercianti_insieme():
    q = quote(caso(("ART", 1990, 1999, 10000), ("COM", 2000, 2010, 10000), principale="ART"))
    assert list(q) == ["ART", "COM"]


def test_trentacinque_anni_netti_solo_con_lavoro_dipendente():
    # Donna, 43 anni in tutto di cui 9 di malattia: 34 netti. Il requisito vale se c'è il FPLD.
    def con(gestione):
        c = caso(("ART", 1980, 2010, 10000), (gestione, 2011, 2022, 10000), principale="ART")
        c.periodi[1:] = [PeriodoAssicurativo(gestione, date(2011, 1, 1), date(2013, 12, 31)),
                         PeriodoAssicurativo(gestione, date(2014, 1, 1), date(2022, 12, 31), "malattia")]
        return esito(c, "anticipata")

    # Nella gestione autonoma nessun testo lo dice: non si nega il diritto, si chiede conferma.
    assert con("FPLD").stato == "da_verificare" and "35 anni netti" in " ".join(con("FPLD").note)
    assert con("COM").stato == "diritto_maturato"


def test_avvisi_sui_punti_da_confermare():
    # 10 anni e 10 anni al 1992: insieme oltre 15, da soli no.
    # Nel cumulo la regola è dedotta e si avvisa; nella gestione autonoma è scritta (circ. INPS 50/1993).
    carriera = (("FPLD", 1973, 1982, 9000), ("ART", 1983, 1995, 10000))
    assert "15 anni al 31/12/1992" not in " ".join(esito(caso(*carriera)).importo.avvisi)
    avvisi = " ".join(esito(caso(*carriera, ("GS", 2005, 2006, 9000))).importo.avvisi)
    assert "15 anni al 31/12/1992" in avvisi and "art. 16 L. 233/1990" in avvisi
    assert "controllare l'ECOCERT" not in avvisi
    # 18 anni esatti al 1995: siamo sulla soglia.
    c = caso(("FPLD", 1978, 1987, 9000), ("ART", 1988, 1999, 10000))
    assert any("936 settimane" in a and "ECOCERT" in a for a in esito(c).importo.avvisi)


def test_quota_b_dice_di_quale_gestione_parla():
    # Redditi degli ultimi anni molto bassi: esclusi dalla media in tutte e due le gestioni.
    c = caso(("FPLD", 1976, 1997, 20000), ("FPLD", 1998, 1999, 2000),
             ("COM", 1988, 2001, 20000), ("COM", 2002, 2003, 2000))
    avvisi = [a for a in esito(c).importo.avvisi if a.startswith("Quota B") and "settimane escluse" in a]
    assert any("Quota B commercianti (" in a for a in avvisi)


@pytest.mark.parametrize("difetto,testo", [
    ("anno assente", "ART: manca la retribuzione del 2005"),
    ("reddito zero", "ART 2005: retribuzione o settimane mancanti"),
    ("segnalato", "Artigiani o commercianti 2005"),
])
def test_dati_incompleti_nessuna_somma_parziale(difetto, testo):
    c = caso(("FPLD", 1980, 1999, 9000), ("ART", 2000, 2010, 10000))
    riga = next(r for r in c.retribuzioni if r.anno == 2005)
    if difetto == "anno assente":
        c.retribuzioni.remove(riga)
    elif difetto == "reddito zero":
        riga.imponibile = 0
    else:
        c.anni_incompleti_autonomi = [2005]
    e = esito(c)
    assert e.diritto and e.importo is None and testo in e.motivo_senza_importo
    # La stima ordinaria del lavoro dipendente non c'entra con i redditi da artigiano.
    assert "anni_fpld_da_verificare" not in sintesi(simula(c, IPOTESI))


def test_resoconto_json_sintesi_opzioni_e_pdf(tmp_path):
    from test_avvisi_opzioni import pagine_pdf

    r = simula(caso(("FPLD", 1984, 1995, 9000), ("ART", 1996, 2005, 10000), ("GS", 2006, 2007, 10000)), IPOTESI)
    for nome, x in (("nominativo", r), ("anonimo", anonimizza(r))):
        testo = resoconto_testo(x)
        assert "Quota FPLD (misto)" in testo and "Quota artigiani (contributivo)" in testo and "Quota GS" in testo
        importo = json.loads(resoconto_json(x))["esiti_cumulo"][0]["importo"]
        assert [q["gestione"] for q in importo["quote"]] == ["FPLD", "ART", "GS"]
        assert importo["quota_fpld_annua"] == importo["quote"][0]["annua"]
        assert len(importo["dettaglio_contributivo"]) == 3
        breve = sintesi(x)["esiti_cumulo_totalizzazione"][0]["importo"]
        assert [q["gestione"] for q in breve["quote"]] == ["FPLD", "ART", "GS"]
        assert breve["lordo_annuo"] == pytest.approx(sum(q["annua"] for q in breve["quote"]), abs=0.02)
        assert confronto(x)["opzioni"]
        cartella = tmp_path / nome
        cartella.mkdir()
        pdf = " ".join(pagine_pdf(x, cartella))
        # Il lavoro dipendente si ferma al 1995: nessun montante, quindi solo due tabelle annuali.
        assert "Artigiani" in pdf and pdf.count("Montante") == 2


def autonomo(anno, reddito=8000, fondo="ART", mesi=12):
    return _riga(f"{anno}-01-01", f"{anno}-12-31", f"{fondo}  ", f"Titolare di impresa {fondo}.", "Mesi", mesi, float(mesi), reddito)


def dall_estratto(percorso):
    dati, note = caso_da_estratto(percorso)
    return dati, caso_da_dizionario(dati), note


def test_estratto_con_tre_gestioni(estratto, tmp_path):
    righe = "".join([*(fpld(a) for a in range(1990, 2003)), *(autonomo(a) for a in range(2003, 2012))])
    dati, c, note = dall_estratto(estratto(privati=righe))
    assert c.gestione == "FPLD"
    artigiano = [r for r in c.retribuzioni if r.gestione == "ART"]
    assert [r.anno for r in artigiano] == list(range(2003, 2012))
    assert {(r.imponibile, r.settimane) for r in artigiano} == {(8000, 52)}
    assert "anni_incompleti_autonomi" not in dati["assistito"]
    e = next(x for x in valuta_cumulo(c, Normativa(), date(2026, 4, 1)) if x.codice == "autonoma_vecchiaia")
    assert e.importo and [q.gestione for q in e.importo.quote] == ["FPLD", "ART"]
    # Il file del caso scritto e riletto dà lo stesso risultato.
    file = tmp_path / "caso.toml"
    file.write_text(dati_in_toml(dati, note), encoding="utf-8")
    assert leggi_caso(file).retribuzioni == c.retribuzioni


def test_estratto_da_artigiano_con_lavoro_dipendente(estratto):
    # La gestione principale è quella con più settimane: qui gli artigiani.
    righe = "".join([*(fpld(a) for a in range(1990, 1995)), *(autonomo(a) for a in range(1995, 2012))])
    _, c, _ = dall_estratto(estratto(privati=righe))
    assert c.gestione == "ART"
    assert [(r.anno, r.imponibile) for r in c.retribuzioni if r.gestione == "FPLD"] == [(a, 9000) for a in range(1990, 1995)]
    e = valuta_cumulo(c, Normativa(), date(2026, 4, 1))[0]
    assert [q.gestione for q in e.importo.quote] == ["FPLD", "ART"]


def test_estratto_con_reddito_da_autonomo_mancante(estratto, tmp_path):
    righe = "".join([*(fpld(a) for a in range(1990, 2003)), *(autonomo(a, 0 if a == 2005 else 8000) for a in range(2003, 2012))])
    dati, c, note = dall_estratto(estratto(privati=righe))
    assert dati["assistito"]["anni_incompleti_autonomi"] == [2005]
    assert "anni_incompleti_cumulo" not in dati["assistito"]
    e = valuta_cumulo(c, Normativa(), date(2026, 4, 1))[0]
    assert e.diritto and e.importo is None and "2005" in e.motivo_senza_importo
    file = tmp_path / "caso.toml"
    file.write_text(dati_in_toml(dati, note), encoding="utf-8")
    assert leggi_caso(file).anni_incompleti_autonomi == [2005]


def test_caso_scritto_a_mano_segnala_la_gestione_giusta():
    dati = {"assistito": {"sesso": "F", "data_nascita": date(1958, 12, 31), "data_riferimento": DOMANDA,
                          "primo_contributo": date(1990, 1, 1), "settimane_totali": 520, "gestione": "FPLD"},
            "periodi": [{"gestione": "COM", "dal": date(2000, 1, 1), "al": date(2000, 12, 31)}],
            "retribuzioni": [{"anno": 2000, "gestione": "commercianti", "imponibile": 9000}]}
    c = caso_da_dizionario(dati)  # mancano le settimane
    assert c.anni_incompleti_autonomi == [2000] and not c.anni_incompleti_cumulo


def test_computo_controlla_anche_gli_artigiani():
    c = caso(("ART", 1990, 2009, 10000), ("GS", 2010, 2014, 10000), principale="ART", settimane_gestione_separata=260)
    assert simula(c, IPOTESI).esiti_computo
    senza = replace(c, retribuzioni=[r for r in c.retribuzioni if r.anno != 2001])
    r = simula(senza, IPOTESI)
    assert not r.esiti_computo and any("ART: manca la retribuzione del 2001" in a for a in r.avvisi)
