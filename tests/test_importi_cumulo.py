"""IMP2. Solo dati inventati. Conti di controllo sulle tabelle del 2026."""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cumulo import valuta_cumulo
from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.importi_cumulo import verifica_anni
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


def caso_con_stima_ordinaria():
    c = caso()
    c.periodi[1] = periodo("FPLD", 2005, 2023)
    c.retribuzioni.insert(1, AnnoRetributivo(anno=2005, imponibile=10000))
    c.settimane_totali += 52
    c.settimane_al_2011 += 52
    return c


@pytest.mark.parametrize("nome", [
    "Lavoro dipendente", "Lavoro dipendente (FPLD)", "Fondo pensioni lavoratori dipendenti",
    " fpld ", "FPLD: 52 settimane (2009-2009)",
])
def test_stessa_retribuzione_fpld_in_tutte_le_stime(nome):
    c = caso_con_stima_ordinaria()
    c.settimane_gestione_separata = 104
    atteso = simula(c, IPOTESI)
    assert atteso.esiti[0].importo_mensile and atteso.esiti_computo and atteso.esiti_cumulo[0].importo
    riga = next(r for r in c.retribuzioni if r.anno == 2009)
    riga.gestione = nome
    copia = deepcopy(c)
    r = simula(c, IPOTESI)
    assert c == copia
    assert r.esiti == atteso.esiti
    assert r.esiti_computo == atteso.esiti_computo
    assert r.esiti_cumulo == atteso.esiti_cumulo
    assert r.avvisi == atteso.avvisi


@pytest.mark.parametrize("esempio,sigla,nome", [
    ("gestione_separata", "GS", "Gestione Separata (GS)"),
    ("artigiano_misto", "ART", "artigiani"),
    ("sistema_misto", "FPLD", "lavoro dipendente"),
])
def test_sigla_e_nome_gestione_senza_periodi(esempio, sigla, nome):
    c = leggi_caso(f"esempi/{esempio}.toml")
    atteso = simula(c, IPOTESI)
    assert c.gestione == sigla and any(e.importo_mensile for e in atteso.esiti)
    for riga in c.retribuzioni:
        if riga.gestione in (None, sigla):
            riga.gestione = nome
    assert simula(c, IPOTESI).esiti == atteso.esiti
    c.gestione = nome
    assert simula(c, IPOTESI).esiti == atteso.esiti


def test_stesso_anno_con_sigla_e_nome_non_perde_la_seconda_riga():
    c = caso_con_stima_ordinaria()
    atteso = simula(c, IPOTESI)
    prima = next(r for r in c.retribuzioni if r.anno == 2010)
    prima.imponibile = 6000
    prima.settimane = 30
    c.retribuzioni.append(AnnoRetributivo(anno=2010, imponibile=4000, settimane=22,
                                          gestione="Lavoro dipendente"))
    r = simula(c, IPOTESI)
    assert r.esiti == atteso.esiti
    assert r.esiti_cumulo == atteso.esiti_cumulo


def test_nome_della_gestione_con_nota_libera_non_basta():
    c = caso_con_stima_ordinaria()
    c.retribuzioni[3].gestione = "FPLD: altro fondo da verificare"
    r = simula(c, IPOTESI)
    assert r.esiti_cumulo[0].importo is None
    assert any("FPLD 2007" in a for a in r.avvisi)


@pytest.mark.parametrize("difetto", ["manca", "zero", "nessuna settimana", "poche", "troppe", "parziale", "doppio"])
def test_stima_ordinaria_segnala_anno_incompleto(difetto):
    c = caso_con_stima_ordinaria()
    riga = next(r for r in c.retribuzioni if r.anno == 2010)
    if difetto == "manca":
        c.retribuzioni.remove(riga)
    elif difetto == "zero":
        riga.imponibile = 0
    elif difetto == "nessuna settimana":
        riga.settimane = 0
    elif difetto == "poche":
        riga.settimane = 26
    elif difetto == "troppe":
        riga.settimane = 53
    elif difetto == "parziale":
        c.anni_incompleti_cumulo = [2010]
    else:
        c.periodi.append(periodo("Lavoro dipendente", 2010, 2010))
    r = simula(c, IPOTESI)
    assert r.esiti[0].importo_mensile is not None
    assert r.esiti_cumulo[0].diritto and r.esiti_cumulo[0].importo is None
    for esito in (r, anonimizza(r)):
        assert sintesi(esito)["anni_fpld_da_verificare"] == [2010]
        assert json.loads(resoconto_json(esito))["anni_fpld_da_verificare"] == [2010]
        testo = resoconto_testo(esito)
        assert testo.index("Stima ordinaria da verificare") < testo.index("Importo lordo mensile")
        assert any("FPLD 2010" in a for a in esito.avvisi)


def test_stima_ordinaria_completa_con_gs_incompleta():
    c = caso_con_stima_ordinaria()
    c.anni_incompleti_gs = [2024]
    r = simula(c, IPOTESI)
    assert "anni_fpld_da_verificare" not in sintesi(r)
    assert "anni_fpld_da_verificare" not in json.loads(resoconto_json(r))
    assert "Stima ordinaria da verificare" not in resoconto_testo(r)


def test_stima_ordinaria_anni_distinti_e_ordinati():
    c = caso_con_stima_ordinaria()
    c.anni_incompleti_cumulo = [2012, 2010, 2010]
    next(r for r in c.retribuzioni if r.anno == 2011).settimane = 13
    r = simula(c, IPOTESI)
    assert sintesi(r)["anni_fpld_da_verificare"] == [2010, 2011, 2012]
    assert "FPLD 2010-2012" in resoconto_testo(r)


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
            assert [v["importo"]["sistema_fpld"] for v in dati if "importo" in v] == ["misto", "contributivo"]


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
    # Retribuzioni alte: con soli contributi dal 1996 la pensione deve raggiungere l'assegno sociale.
    file = estratto("".join(fpld(y, retribuzione=20000) for y in range(2007, 2026)),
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
    # Retribuzioni alte: con soli contributi dal 1996 la pensione deve raggiungere l'assegno sociale.
    file = estratto("".join(fpld(y, retribuzione=20000) for y in range(2006, 2025)), gs(2025, 2500.17, 12, 10003, 2500.17))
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


@pytest.mark.parametrize("diretto", [False, True])
@pytest.mark.parametrize("difetto", ["anno assente", "settimane", "periodo doppio", "GS doppia"])
def test_computo_verifica_entrambe_le_gestioni(diretto, difetto):
    c = caso()
    c.settimane_gestione_separata = 104
    c.computo_gs = diretto
    if difetto == "anno assente":
        c.retribuzioni.pop(2)  # 2007 FPLD, interamente coperto nei periodi
    elif difetto == "settimane":
        c.retribuzioni[2].settimane = 26
    elif difetto == "periodo doppio":
        c.periodi.append(periodo("Lavoro dipendente", 2007, 2007))
    else:
        c.periodi.append(periodo("GS", 2024, 2024))
    r = simula(c, IPOTESI)
    assert not r.esiti_computo
    assert bool(r.esiti) == (not diretto)
    assert r.esiti_cumulo[0].diritto
    gestione = "GS" if difetto == "GS doppia" else "FPLD"
    assert any("Computo sospeso" in a and gestione in a for a in r.avvisi)
    if not diretto:
        assert any("Computo sospeso" in v.testo for v in r.verifiche)


def test_computo_disoccupazione_senza_importo_xml_toml(estratto, tmp_path):
    from test_import_estratto import _riga
    # Il 2023 ha 52 settimane utili. I 9.000 euro coprono solo le prime 26.
    privati = fpld(1995) + "".join(fpld(y) for y in range(2006, 2023))
    privati += _riga("2023-01-01", "2023-06-30", "FPLD", "Lavoro dipendente", "Settimane", 26, 26, 9000)
    privati += _riga("2023-07-01", "2023-12-31", "FPLD", "Disoccupazione", "Settimane", 26, 26)
    xml = estratto(privati, gs(2024, 2500, 12, 10000, 2500) + gs(2025, 5101, 12, 10000, 2500))
    toml = tmp_path / "parziale.toml"
    toml.write_text(dati_in_toml(*caso_da_estratto(xml)), encoding="utf-8")
    for origine in (xml, toml):
        c = leggi_caso(origine)
        c.settimane_gestione_separata = 104
        r = simula(c, IPOTESI)
        assert r.esiti and not r.esiti_computo
        motivo = "FPLD 2023: disoccupazione senza retribuzione"
        assert any("Computo sospeso" in a and motivo in a for a in r.avvisi)
        assert motivo in r.esiti_cumulo[0].motivo_senza_importo
        assert any(motivo in a for a in sintesi(r)["ipotesi_e_limiti"])
        assert "con_computo_gestione_separata" not in sintesi(r)
        assert not json.loads(resoconto_json(r))["esiti_computo"]
        # Si simula una correzione documentata di 6.000 euro per il secondo semestre.
        next(x for x in c.retribuzioni if x.anno == 2023).imponibile = 15000
        c.anni_incompleti_cumulo.clear()
        c.anni_disoccupazione_fpld.clear()
        corretto = simula(c, IPOTESI)
        assert corretto.esiti_computo and corretto.esiti_cumulo[0].importo


def test_computo_segnala_le_due_lacune_insieme():
    c = caso()
    c.settimane_gestione_separata = 104
    c.anni_incompleti_cumulo = [2008]
    c.anni_incompleti_gs = [2024]
    r = simula(c, IPOTESI)
    assert not r.esiti_computo
    motivo = r.esiti_cumulo[0].motivo_senza_importo
    assert "FPLD 2008" in motivo and "GS 2024" in motivo
    assert "Computo sospeso. " + motivo in r.avvisi


def test_lacuna_fpld_non_blocca_la_sola_gs():
    c = caso()
    c.gestione = "GS"
    c.primo_contributo = date(2024, 1, 1)
    c.settimane_totali = 104
    c.settimane_al_1992 = c.settimane_al_1995 = c.settimane_al_2011 = 0
    c.altre_gestioni = ["FPLD"]
    for riga in c.retribuzioni:
        if not riga.gestione:
            riga.gestione = "FPLD"
    c.anni_incompleti_cumulo = [2008]
    r = simula(c, IPOTESI)
    assert r.esiti and not r.esiti_cumulo[0].importo
    assert not any("Calcolo GS sospeso" in a for a in r.avvisi)


def test_computo_sovrapposizione_tra_gestioni_distinte():
    c = caso(gs=2023)
    c.settimane_gestione_separata = 104  # il 2023 coincide con il FPLD
    r = simula(c, IPOTESI)
    assert r.esiti_computo and r.esiti_cumulo[0].importo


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
    # Retribuzioni alte: con soli contributi dal 1996 la pensione deve raggiungere l'assegno sociale.
    file = estratto("".join(fpld(y, retribuzione=20000) for y in range(2002, 2021)),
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


@pytest.mark.parametrize("mesi1,mesi2,c1,c2", [
    (5.5, 6.5, 1250, 1250),  # due frazioni non diventano mesi interi validi
    (5, 7, 100, 2400),       # 2% e 48%: la media del 25% nasconderebbe la prima anomalia
])
def test_gs_righe_non_valide_prima_della_somma(estratto, tmp_path, mesi1, mesi2, c1, c2):
    privati = "".join(fpld(y) for y in range(2006, 2025))
    righe = gs(2025, c1, mesi1, 5000, c1) + gs(2025, 2500, mesi2, 5000, c2)
    xml = estratto(privati, righe)
    dati, note = caso_da_estratto(xml)
    assert dati["assistito"].get("anni_incompleti_gs") == [2025]
    assert any("GS" in n and "2025" in n for n in note)
    toml = tmp_path / "anomalia.toml"
    toml.write_text(dati_in_toml(dati, note), encoding="utf-8")
    for origine in (xml, toml):
        esito = vecchiaia(leggi_caso(origine))
        assert esito.importo is None and "2025" in esito.motivo_senza_importo


def test_controllo_montante_prima_della_lacuna(estratto):
    # 1000 × 1,009756 = 1009,756. Lo scarto del 2022 è verificabile.
    # Dal 2023 manca un versamento: nessun confronto attendibile con il saldo 2024.
    righe = (gs(2021, 1000, 12, 4000, 1000) + gs(2022, 1050)
             + gs(2023, 1500, 12, 2000, None) + gs(2024, 8000, 12, 4000, 1000))
    _, note = caso_da_estratto(estratto(fpld(2010), righe))
    scarti = [n for n in note if "Montante GS" in n]
    assert len(scarti) == 1 and "31/12/2022" in scarti[0] and "1.009,76" in scarti[0]
    assert any("2023" in n and "incomplet" in n for n in note)


def test_nessun_confronto_se_manca_il_primo_anno(estratto):
    righe = gs(2021, 1000, 12, 4000, None) + gs(2022, 2050, 12, 4000, 1000)
    _, note = caso_da_estratto(estratto(fpld(2010), righe))
    assert not any("Montante GS" in n for n in note)


@pytest.mark.parametrize("mesi", range(1, 12))
def test_scarto_esatto_di_un_mese(mesi):
    # La tolleranza è strettamente inferiore a un mese, in entrambi i versi.
    for attesi, dichiarati in ((mesi, mesi + 1), (mesi + 1, mesi)):
        r = AnnoRetributivo(anno=2025, imponibile=1000, settimane=dichiarati * 52 / 12, aliquota=25)
        with pytest.raises(ValueError, match="settimane non coerenti"):
            verifica_anni("GS", set(range(2025 * 12, 2025 * 12 + attesi)), [r])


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


def totalizzazione(c, domanda=DOMANDA):
    return next(e for e in valuta_cumulo(c, Normativa(), domanda) if e.codice == "totalizzazione_vecchiaia")


def con_26_anni_fpld():
    c = caso()
    c.periodi = [periodo("FPLD", 1990, 2015), periodo("GS", 2016, 2025)]
    c.primo_contributo = c.periodi[0].dal
    c.retribuzioni = [AnnoRetributivo(anno=y, imponibile=10000, gestione="FPLD" if y <= 2015 else "GS",
                                      aliquota=None if y <= 2015 else 25) for y in range(1990, 2026)]
    return c


def test_totalizzazione_tutta_contributiva():
    # Decorrenza 01/07/2026 a 67 anni e 6 mesi: coefficiente (5,608 + 5,808) / 2 = 5,708%.
    # 1995 = 10.000 × 27,12% × 1,062054 (tasso 1996) × 2,1718951542 (tassi dal 1997 al 2025).
    # 2006-2023 = 3.300 × 21,480023001558, come nel cumulo. GS = 2.500 × 2,040445.
    i = totalizzazione(caso()).importo
    assert totalizzazione(caso()).decorrenza == date(2026, 7, 1)
    assert (i.sistema_fpld, i.sistema_gs) == ("contributivo", "contributivo")
    assert i.quota_fpld_annua == pytest.approx((2712 * 1.062054 * 2.1718951542 + 3300 * 21.480023001558) * .05708)
    assert i.quota_gs_annua == pytest.approx(2500 * 2.040445 * .05708)
    assert i.lordo_annuo == pytest.approx(i.quota_fpld_annua + i.quota_gs_annua)
    avvisi = " ".join(i.avvisi)
    assert "tutta contributiva" in avvisi and "integrazione al minimo non è inclusa" in avvisi
    assert "deroghe del D.Lgs. 503/1992" in avvisi  # 19 anni nel FPLD
    assert "Quota B" not in avvisi


def test_totalizzazione_avviso_solo_se_cambia_l_anno():
    testo = "confermare con l'INPS"
    assert any(testo in a for a in totalizzazione(caso()).importo.avvisi)
    assert not any(testo in a for a in totalizzazione(caso(), date(2026, 6, 30)).importo.avvisi)


def test_totalizzazione_con_pensione_autonoma_fpld():
    # 26 anni nel solo FPLD e 67 anni alla decorrenza: la quota resta mista (circ. INPS 69/2006, § 9.1).
    c = con_26_anni_fpld()
    originale = deepcopy(c)
    i = totalizzazione(c).importo
    assert c == originale
    assert i.sistema_fpld == "misto"
    nota = next(a for a in i.avvisi if "pensione autonoma" in a)
    assert "sistema misto" in nota and "si può chiedere il contributivo" in nota
    # La cifra contributiva dell'avvertenza è quella che si avrebbe senza il diritto autonomo.
    from mariapensioni import importi_cumulo
    from mariapensioni.date_utils import formatta_euro
    with pytest.MonkeyPatch.context() as m:
        m.setattr(importi_cumulo, "_pensione_autonoma", lambda *_: False)
        altra = totalizzazione(c).importo
    assert altra.sistema_fpld == "contributivo" and formatta_euro(altra.quota_fpld_annua) in nota


@pytest.mark.parametrize("anni,nascita,decorrenza,atteso", [
    (20, date(1959, 1, 1), date(2026, 1, 1), True),    # 67 anni esatti e 20 anni di contributi
    (20, date(1959, 1, 2), date(2026, 1, 1), False),   # manca un giorno all'età
    (19, date(1950, 1, 1), date(2026, 1, 1), False),   # mancano i contributi
    (42, date(1965, 1, 1), date(2026, 1, 1), True),    # anticipata per una donna, senza età
])
def test_pensione_autonoma_nel_solo_fpld(anni, nascita, decorrenza, atteso):
    from mariapensioni.importi_cumulo import _pensione_autonoma

    c = caso()
    c.data_nascita, c.settimane_totali = nascita, anni * 52
    assert _pensione_autonoma(c, decorrenza, Normativa()) is atteso


def test_totalizzazione_senza_importi_parziali():
    c = caso()
    c.retribuzioni[-1].aliquota = None
    e = totalizzazione(c)
    assert e.diritto and e.importo is None and e.motivo_senza_importo


def test_totalizzazione_con_piu_di_dieci_anni_prima_del_1996():
    # FPLD 1983-1995 (13 anni), GS 2014-2025. Conto separato dal motore (D.Lgs. 180/1997, circ. INPS 181/2001).
    c = caso()
    c.periodi = [periodo("FPLD", 1983, 1995), periodo("GS", 2014, 2025)]
    c.primo_contributo = c.periodi[0].dal
    c.retribuzioni = [AnnoRetributivo(anno=y, imponibile=10000, gestione="FPLD" if y < 1996 else "GS",
                                      aliquota=None if y < 1996 else 25) for y in [*range(1983, 1996), *range(2014, 2026)]]
    aliquote = [25.51, 25.51, 25.51, 25.92, 25.92, 26.09, 26.47, 26.97, 26.97, 27.12]  # 1986-1995
    tassi = [1.142703, 1.126341, 1.115314, 1.105217, 1.101013, 1.097075, 1.088611, 1.07299, 1.065726]  # 1986-1994
    somma = 0
    for aliquota, tasso in zip(aliquote, [*tassi, 1]):
        somma = (somma + 100 * aliquota) * tasso  # ogni anno si rivaluta insieme ai precedenti
    # 1983, 1984 e 1985 valgono 24,51 / 33 di anno: 33% è la media delle aliquote dal 2016 al 2025.
    montante_1995 = somma / 10 * (10 + 3 * 24.51 / 33)
    i = totalizzazione(c).importo
    assert i.sistema_fpld == "contributivo"
    assert i.quota_fpld_annua == pytest.approx(montante_1995 * 1.062054 * 2.1718951542 * .05708)


@pytest.mark.parametrize("sesso,settimane,decorrenza,atteso", [
    ("F", 2175, date(2026, 12, 31), True),   # 41 anni e 10 mesi
    ("F", 2174, date(2026, 12, 31), False),
    ("M", 2227, date(2026, 12, 31), True),   # 42 anni e 10 mesi
    ("M", 2226, date(2026, 12, 31), False),
    ("M", 2227, date(2027, 1, 1), False),    # dal 2027 serve un mese in più
    ("M", 2231, date(2027, 1, 1), True),
])
def test_anticipata_autonoma_ai_limiti(sesso, settimane, decorrenza, atteso):
    from mariapensioni.importi_cumulo import _pensione_autonoma

    c = caso()
    c.sesso, c.data_nascita, c.settimane_totali = sesso, date(1966, 1, 1), settimane
    assert _pensione_autonoma(c, decorrenza, Normativa()) is atteso


def test_avvertenze_totalizzazione_uguali_nei_formati(tmp_path):
    pytest.importorskip("reportlab")
    pytest.importorskip("mcp")
    PdfReader = pytest.importorskip("pypdf").PdfReader
    from mariapensioni.prospetto import salva_pdf
    from mariapensioni.server_mcp import calcola_pensione

    file = Path(__file__).resolve().parents[1] / "esempi" / "cumulo.toml"
    r = anonimizza(simula(leggi_caso(file), Ipotesi(data_elaborazione=date(2026, 4, 1))))
    attese = next(e for e in r.esiti_cumulo if e.codice == "totalizzazione_vecchiaia").importo.avvisi
    assert len(attese) == 2
    unito = lambda testo: " ".join(testo.split())
    pdf = " ".join(p.extract_text() for p in PdfReader(salva_pdf(r, tmp_path / "prova.pdf")).pages)
    formati = [resoconto_testo(r), pdf, json.dumps(json.loads(resoconto_json(r)), ensure_ascii=False),
               json.dumps(sintesi(r), ensure_ascii=False),
               json.dumps(json.loads(calcola_pensione(str(file), formato="opzioni", data_elaborazione="2026-04-01")),
                          ensure_ascii=False)]
    for testo in formati:
        assert all(unito(avviso) in unito(testo) for avviso in attese)
