"""IMP2. Solo dati inventati. Conti di controllo sulle tabelle del 2026."""

import json
from copy import deepcopy
from datetime import date

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cumulo import valuta_cumulo
from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi, PeriodoAssicurativo
from mariapensioni.normativa import Normativa
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi
from test_periodi_estratto import estratto, fpld

DOMANDA = date(2025, 12, 31)
IPOTESI = Ipotesi(data_elaborazione=DOMANDA)


def periodo(g, inizio, fine):
    return PeriodoAssicurativo(g, date(inizio, 1, 1), date(fine, 12, 31))


def caso(gs=2024):
    periodi = [periodo("FPLD", 1995, 1995), periodo("FPLD", 2006, 2023),
               periodo("Gestione Separata", gs, 2025)]
    righe = [AnnoRetributivo(anno=y, imponibile=10000) for y in [1995, *range(2006, 2024)]]
    righe += [AnnoRetributivo(anno=y, imponibile=10000, aliquota=25, gestione="GS")
              for y in range(gs, 2026)]
    return Caso(sesso="F", data_nascita=date(1958, 12, 31), data_riferimento=DOMANDA,
                primo_contributo=periodi[0].dal, settimane_totali=19 * 52, settimane_al_1992=0,
                settimane_al_1995=52, settimane_al_2011=7 * 52, settimane_annue_future=0,
                altre_gestioni=["GS"], periodi=periodi, retribuzioni=righe)


def vecchiaia(c):
    return next(e for e in valuta_cumulo(c, Normativa(), DOMANDA) if e.codice == "cumulo_vecchiaia")


def test_misto_e_due_json():
    # 1995 dà solo B. Soglia sui coefficienti = 80% × 26,9283 / 19 = 1,133823...
    # Esclusi 2022 e 2023 (104 settimane su un massimo di 247). Rimangono 17 anni.
    # B = 2% × 10000 × (26,9283 - 1,1105 - 1,0432) / 17 = 291,465882...
    # Per il 2006-23 sommare i prodotti da ciascun anno fino al 2024.
    # P(2023)=1,036622 × 1,040445, P(2022)=1,023082 × P(2023), ecc.
    # C = 3300 × 21,480023001558 × 5,608%. GS = 2500 × (1,040445 + 1) × 5,608%.
    c = caso()
    originale = deepcopy(c)
    r = simula(c, IPOTESI)
    e = vecchiaia(c)
    assert c == originale and e.decorrenza == date(2026, 1, 1)
    i = e.importo
    assert (i.sistema_fpld, i.sistema_gs) == ("misto", "contributivo")
    assert i.quota_fpld_annua == pytest.approx(200 * 24.7746 / 17 + 3300 * 21.480023001558 * .05608)
    assert i.quota_gs_annua == pytest.approx(2500 * 2.040445 * .05608)
    assert i.lordo_annuo == pytest.approx(4552.715248113)
    assert any("Quota B" in a and "104 settimane escluse" in a for a in i.avvisi)
    assert i.lordo_mensile_13 == pytest.approx(i.lordo_annuo / 13)
    assert "minimo" in " ".join(i.avvisi)
    for risultato in (r, anonimizza(r)):
        testo = resoconto_testo(risultato)
        assert "Quota FPLD (misto)" in testo and "Quota GS (contributivo)" in testo
        assert "4.552,72 €" in testo
        for dati in (json.loads(resoconto_json(risultato))["esiti_cumulo"],
                     sintesi(risultato)["esiti_cumulo_totalizzazione"]):
            assert [v["importo"]["sistema_fpld"] for v in dati if "importo" in v] == ["misto"]
            assert all("importo" not in v and "motivo_senza_importo" not in v
                       for v in dati if "totalizzazione" in v.get("codice", v.get("prestazione", "")).lower())


def test_coincidenti_e_futuro():
    # 19 + 3 - 1 = 21 anni per il diritto. Il 2023 entra anche nella quota GS.
    c = caso(2023)
    c.retribuzione_annua_futura = 30000
    c.settimane_annue_future = 52
    e = vecchiaia(c)
    assert (e.mesi_utili, e.mesi_sovrapposti) == (252, 12)
    assert e.importo.quota_gs_annua == pytest.approx(286.070389 + 2500 * 1.036622 * 1.040445 * .05608)
    assert "solo i contributi già presenti" in " ".join(e.importo.avvisi)


def test_anticipata_retributivo():
    c = caso()
    c.periodi = [periodo("FPLD", 1978, 2012), periodo("GS", 2013, 2025)]
    c.primo_contributo = c.periodi[0].dal
    c.retribuzioni = [AnnoRetributivo(anno=y, imponibile=10000, gestione="FPLD" if y <= 2012 else "GS",
                                      aliquota=None if y <= 2012 else 25) for y in range(1978, 2026)]
    e = next(e for e in valuta_cumulo(c, Normativa(), DOMANDA) if e.codice == "cumulo_anticipata")
    assert e.importo.sistema_fpld == "retributivo"
    # Un solo anno di quota C nel FPLD. La quota GS resta uguale a parità di decorrenza.
    assert e.importo.quota_fpld_annua > 0
    assert e.importo.quota_gs_annua == vecchiaia(c).importo.quota_gs_annua


@pytest.mark.parametrize("errore", ["terza", "anno", "zero", "aliquota", "doppio", "settimane", "ante", "nan"])
def test_diritto_conservato_senza_importi_parziali(errore):
    c = caso()
    if errore == "terza":
        c.retribuzioni[-1].gestione = "ART"
    if errore == "anno":
        c.retribuzioni.pop(2)
    if errore == "zero":
        c.retribuzioni[-1].imponibile = 0
    if errore == "aliquota":
        c.retribuzioni[-1].aliquota = None
    if errore == "doppio":
        c.periodi.append(c.periodi[0])
    if errore == "settimane":
        c.retribuzioni[0].settimane = 20
    if errore == "ante":
        c.periodi.append(periodo("GS", 1994, 1994))
    if errore == "nan":
        c.retribuzioni[-1].aliquota = float("nan")
    e = vecchiaia(c)
    assert e.diritto and e.decorrenza == date(2026, 1, 1)
    assert e.importo is None and e.motivo_senza_importo
    r = simula(c, IPOTESI)
    assert "Importo non calcolato" in resoconto_testo(r)
    assert "motivo_senza_importo" in resoconto_json(r)
    assert "motivo_senza_importo" in sintesi(r)["esiti_cumulo_totalizzazione"][0]


def gs(anno, montante, mesi=None, reddito=None, contributi=None):
    campi = {"Anno": anno, "Mesi": mesi, "RedditoImponibile": reddito, "Contributi": contributi,
             "MontanteContributivo": montante}
    testo = "".join(f"<{k}>{v}</{k}>" for k, v in campi.items() if v is not None)
    return f"<RigaMontanteParasubordinati>{testo}</RigaMontanteParasubordinati>"


def test_xml_toml(estratto, tmp_path):
    # 2006: 1970 / 10000 = 19,7% di computo. Il dettaglio versato al 18,2%
    # ha anche un imponibile diverso e non deve concorrere alla misura.
    dettaglio = ("<RigaParasubordinati><AnnoSolare>2006</AnnoSolare>"
                 "<RedditoImponibile>9000</RedditoImponibile><ContributiVersati>1638</ContributiVersati>"
                 "<AliquotaContributiva>18.2</AliquotaContributiva></RigaParasubordinati>")
    # 1970 × 1,033937 = 2036,85589. L'anno 2007 non aggiunge mesi né retribuzioni.
    file = estratto("".join(fpld(y) for y in range(2007, 2026)),
                    gs(2006, 1970, 12, "10.000,00", 1970) + gs(2007, "2036,86") + dettaglio)
    dati, note = caso_da_estratto(file)
    assert not any("Montante GS" in n for n in note)
    toml = tmp_path / "caso.toml"
    toml.write_text(dati_in_toml(dati, note), encoding="utf-8")
    for percorso in (file, toml):
        c = leggi_caso(percorso)
        r, = [r for r in c.retribuzioni if r.gestione == "GS"]
        assert (r.anno, r.imponibile, r.aliquota) == (2006, 10000, 19.7)
        e = vecchiaia(c)
        assert e.diritto and e.mesi_utili == 240 and e.importo
        assert e.importo.quota_gs_annua == pytest.approx(1970 * 1.033937 * 1.034625 * 1.033201 *
            1.017935 * 1.016165 * 1.011344 * 1.001643 * 1.005058 * 1.004684 * 1.005205 *
            1.013478 * 1.018254 * 1.019199 * 1.009756 * 1.023082 * 1.036622 * 1.040445 * .05608)


def test_xml_aliquota_non_arrotondata(estratto):
    # 2500,17 / 10003 × 100 = 24,9942...%. La quota deve usare esattamente 2500,17.
    file = estratto("".join(fpld(y) for y in range(2006, 2025)), gs(2025, 2500.17, 12, 10003, 2500.17))
    c = leggi_caso(file)
    assert c.retribuzioni[-1].aliquota == 2500.17 / 10003 * 100
    assert vecchiaia(c).importo.quota_gs_annua == pytest.approx(2500.17 * .05608, abs=1e-10)


@pytest.mark.parametrize("mesi,reddito,contributi", [
    (None, 10000, 2500), (12, None, 2500), (12, 10000, None), (12, 0, 0),
    (12, 10000, 9900), (12, 10000, "abc"), (13, 10000, 2500), (1.5, 10000, 2500),
])
def test_xml_gs_incompleto(estratto, mesi, reddito, contributi):
    file = estratto("".join(fpld(y) for y in range(2005, 2024)),
                    gs(2024, 2500, 12, 10000, 2500) + gs(2025, 5000, mesi, reddito, contributi))
    e = vecchiaia(leggi_caso(file))
    assert e.diritto and not e.importo
    assert "GS" in e.motivo_senza_importo and "2025" in e.motivo_senza_importo


def test_xml_disoccupazione_e_gs_distinte(estratto, tmp_path):
    from test_import_estratto import _riga
    pensione = _riga("2005-01-01", "2005-12-31", "FPLD", "Disoccupazione", "Settimane", 52, 52)
    pensione += "".join(fpld(y) for y in range(2006, 2024))
    file = estratto(pensione, gs(2024, 2500, 12, 10000, 2500) + gs(2025, 5000, 12, 10000))
    toml = tmp_path / "caso.toml"
    toml.write_text(dati_in_toml(*caso_da_estratto(file)), encoding="utf-8")
    for origine in (file, toml):
        e = vecchiaia(leggi_caso(origine))
        assert e.diritto and not e.importo
        motivo = e.motivo_senza_importo
        assert "disoccupazione" in motivo and "retribuzione" in motivo
        assert motivo.index("FPLD") < motivo.index("2005") < motivo.index("GS") < motivo.index("2025")


@pytest.mark.parametrize("campo", ["imponibile", "settimane", "aliquota"])
def test_toml_incompleto(tmp_path, campo):
    from pathlib import Path
    testo = Path("esempi/cumulo.toml").read_text(encoding="utf-8")
    prima, ultima = testo.rsplit("[[retribuzioni]]", 1)
    file = tmp_path / "incompleto.toml"
    file.write_text(prima + "[[retribuzioni]]\n" + "\n".join(
        r for r in ultima.splitlines() if not r.startswith(campo)), encoding="utf-8")
    r = simula(leggi_caso(file), Ipotesi(data_elaborazione=date(2026, 4, 1)))
    e = r.esiti_cumulo[0]
    assert e.diritto and e.importo is None and "2026" in e.motivo_senza_importo


def test_computo_xml_senza_reddito_gs(estratto):
    privati = fpld(1995) + "".join(fpld(y) for y in range(2006, 2024))
    file = estratto(privati, gs(2024, 2500, 12, 10000, 2500) + gs(2025, 5000, 12, None, 2500))
    c = leggi_caso(file)
    assert 2025 in c.anni_incompleti_gs
    c.settimane_gestione_separata = 104
    r = simula(c, IPOTESI)
    assert r.esiti and not r.esiti_computo
    assert any("sospeso" in v.testo and "2025" in v.testo for v in r.verifiche)
    c.computo_gs = True
    diretto = simula(c, IPOTESI)
    assert not diretto.esiti
    assert any("sospeso" in a and "2025" in a for a in diretto.avvisi)


@pytest.mark.parametrize("errore", ["anno assente", "settimane", "reddito"])
def test_computo_gs_richiede_anni_completi(errore):
    c = caso()
    c.settimane_gestione_separata = 104
    assert simula(c, IPOTESI).esiti_computo
    if errore == "anno assente":
        c.retribuzioni.pop()
    elif errore == "settimane":
        c.retribuzioni[-1].settimane = 26
    else:
        c.retribuzioni[-1].imponibile = 0
    r = simula(c, IPOTESI)
    assert r.esiti and not r.esiti_computo
    assert r.esiti_cumulo[0].diritto and not r.esiti_cumulo[0].importo
    assert any("GS" in a and "2025" in a for a in r.avvisi)


def test_aliquota_mancante_con_computo():
    c = caso()
    c.settimane_gestione_separata = 104
    c.retribuzioni[-1].aliquota = None
    r = simula(c, IPOTESI)
    assert not r.esiti_computo
    assert not any("il confronto è nella sezione" in v.testo for v in r.verifiche)
    assert r.esiti_cumulo[0].diritto and r.esiti_cumulo[0].motivo_senza_importo


@pytest.mark.parametrize("inps,tasso", [(1009.76, None), (1009.79, None), (1019.20, True), (1050, False)])
def test_montante_di_controllo(estratto, inps, tasso):
    # 2022 senza lavoro. Programma 1000 × 1,009756 = 1009,756.
    # Con il solo fattore alternativo 1000 × 1,01920 = 1019,20.
    file = estratto("".join(fpld(y) for y in range(2002, 2021)),
                    gs(2021, 1000, 12, 4000, 1000) + gs(2022, inps))
    c = leggi_caso(file)
    note = [n for n in c.note_importazione if "Montante GS" in n]
    if tasso is None:
        assert not note
    else:
        nota, = note
        assert "2022" in nota and "1.009,76" in nota
        assert ("tasso 2021" in nota) == tasso
        assert ("1.019,20" if tasso else "1.050,00") in nota
    # In tutti i casi si applica il tasso delle tabelle, anche se il montante XML differisce.
    assert vecchiaia(c).importo.quota_gs_annua == pytest.approx(1009.756 * 1.023082 * 1.036622 * 1.040445 * .05608)


def test_aliquota_principale_illeggibile():
    c = caso()
    c.retribuzioni[-3].aliquota = "?"
    e = simula(c, IPOTESI).esiti_cumulo[0]
    assert e.diritto and e.importo is None and "aliquota" in e.motivo_senza_importo


def test_xml_due_righe_nello_stesso_anno(estratto):
    # 5 + 7 mesi e 4000 + 6000 euro: un solo anno da 12 mesi, con aliquota 2500 / 10000 = 25%.
    righe = gs(2024, 1000, 5, 4000, 1000) + gs(2024, 2500, 7, 6000, 1500)
    dati, _ = caso_da_estratto(estratto(fpld(2010, 52), righe))
    voce, = [r for r in dati["retribuzioni"] if r.get("gestione") == "GS"]
    assert (voce["imponibile"], voce["settimane"], voce["aliquota"]) == (10000, 52, 25)
    assert "anni_incompleti_gs" not in dati["assistito"]


@pytest.mark.parametrize("settimane,ok", [(23, True), (18, True), (27, False), (17, False)])
def test_settimane_dell_estratto_e_mesi(settimane, ok):
    # 5 mesi = 21,67 settimane: è ammesso uno scarto sotto un mese (4,33 settimane).
    c = caso()
    c.periodi[1] = PeriodoAssicurativo("FPLD", date(2006, 1, 1), date(2022, 12, 31))
    c.periodi.append(PeriodoAssicurativo("FPLD", date(2023, 1, 1), date(2023, 5, 31)))
    c.periodi[2] = periodo("GS", 2023, 2025)
    c.retribuzioni.append(AnnoRetributivo(anno=2023, imponibile=10000, aliquota=25, gestione="GS"))
    next(r for r in c.retribuzioni if r.anno == 2023 and r.gestione is None).settimane = settimane
    e = vecchiaia(c)
    assert e.diritto and bool(e.importo) == ok
