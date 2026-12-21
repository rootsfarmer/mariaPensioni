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
    # 1995 dà solo B = 2% × 10000 × somma coefficienti B / 19 = 283,455789.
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
    assert i.quota_fpld_annua == pytest.approx(200 * 26.9283 / 19 + 3300 * 21.480023001558 * .05608)
    assert i.quota_gs_annua == pytest.approx(2500 * 2.040445 * .05608)
    assert i.lordo_annuo == pytest.approx(4544.705155234)
    assert i.lordo_mensile_13 == pytest.approx(i.lordo_annuo / 13)
    assert "minimo" in " ".join(i.avvisi)
    for risultato in (r, anonimizza(r)):
        testo = resoconto_testo(risultato)
        assert "Quota FPLD (misto)" in testo and "Quota GS (contributivo)" in testo
        assert "4.544,71 €" in testo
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


@pytest.mark.parametrize("tasso,ok", [("25,00%", True), ("", False), ("-", False)])
def test_xml_toml(estratto, tmp_path, tasso, ok):
    # 19 anni FPLD e uno in GS. Il reddito italiano vale 10.000 euro.
    file = estratto("".join(fpld(y) for y in range(2006, 2025)),
                    f"<RigaMontanteParasubordinati><Anno>2025</Anno><Mesi>12</Mesi>"
                    f"<RedditoImponibile>10.000,00</RedditoImponibile><AliquotaComputo>{tasso}</AliquotaComputo>"
                    "</RigaMontanteParasubordinati>")
    toml = tmp_path / "caso.toml"
    toml.write_text(dati_in_toml(*caso_da_estratto(file)), encoding="utf-8")
    for percorso in (file, toml):
        c = leggi_caso(percorso)
        assert c.retribuzioni[-1].imponibile == 10000
        assert c.retribuzioni[-1].gestione == "GS"
        e = vecchiaia(c)
        assert e.diritto
        if ok:
            assert e.importo.quota_gs_annua == pytest.approx(2500 * .05608)
        else:
            assert not e.importo and "aliquota" in e.motivo_senza_importo


def test_xml_dettaglio_senza_doppio_conteggio(estratto):
    pensione = "".join(fpld(y) for y in range(2006, 2025))
    gs = ("<RigaMontanteParasubordinati><Anno>2025</Anno><Mesi>12</Mesi>"
          "<RedditoImponibile>10000</RedditoImponibile></RigaMontanteParasubordinati>"
          "<RigaParasubordinati><Anno>2025</Anno><RedditoImponibile>10000</RedditoImponibile>"
          "<AliquotaDiComputo>25</AliquotaDiComputo></RigaParasubordinati>")
    e = vecchiaia(leggi_caso(estratto(pensione, gs)))
    assert e.importo.quota_gs_annua == pytest.approx(2500 * .05608)
    senza = pensione.replace(">9000<", ">-<", 1)
    e = vecchiaia(leggi_caso(estratto(senza, gs)))
    assert e.diritto and not e.importo and "2006" in e.motivo_senza_importo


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


def test_aliquota_mancante_con_computo():
    c = caso()
    c.settimane_gestione_separata = 104
    c.retribuzioni[-1].aliquota = None
    r = simula(c, IPOTESI)
    assert not r.esiti_computo
    assert r.esiti_cumulo[0].diritto and r.esiti_cumulo[0].motivo_senza_importo


def test_xml_aliquote_non_univoche(estratto):
    pensione = "".join(fpld(y) for y in range(2006, 2025))
    gs = ("<RigaMontanteParasubordinati><Anno>2025</Anno><Mesi>12</Mesi>"
          "<RedditoImponibile>10000</RedditoImponibile></RigaMontanteParasubordinati>")
    for tasso in (24, 25):
        gs += (f"<RigaParasubordinati><Anno>2025</Anno><RedditoImponibile>5000</RedditoImponibile>"
               f"<AliquotaComputo>{tasso}</AliquotaComputo></RigaParasubordinati>")
    e = vecchiaia(leggi_caso(estratto(pensione, gs)))
    assert e.diritto and e.importo is None and "aliquota" in e.motivo_senza_importo


def test_aliquota_principale_illeggibile():
    c = caso()
    c.retribuzioni[-3].aliquota = "?"
    e = simula(c, IPOTESI).esiti_cumulo[0]
    assert e.diritto and e.importo is None and "aliquota" in e.motivo_senza_importo
