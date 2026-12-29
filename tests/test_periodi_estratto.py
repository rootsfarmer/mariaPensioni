"""Prove dei periodi ricavati dall'estratto XML (Gestione Separata e dipendenti pubblici). Dati INVENTATI."""

from datetime import date as D

import pytest
from test_import_estratto import _riga

from mariapensioni.import_estratto import RigaEstratto, caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import caso_da_dizionario, leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.periodi_estratto import periodi_da_righe
from mariapensioni.simulazione import simula

FINE = D(2026, 12, 31)


def riga(dal, al, settimane, tipo="Lavoro dipendente", fondo="FPLD"):
    return RigaEstratto(D.fromisoformat(dal), D.fromisoformat(al), fondo, tipo, settimane, settimane, 0.0)


def gs(anno, mesi=None):
    testo_mesi = f"<Mesi>{mesi}</Mesi>" if mesi is not None else ""
    return f"<RigaMontanteParasubordinati><Anno>{anno}</Anno>{testo_mesi}</RigaMontanteParasubordinati>"


def pubblico(dal, al, anni, cassa="Stato"):
    return (
        f"<RigaContributiGestionePubblica><Dal>{dal}</Dal><Al>{al}</Al><GestioneOFondo>{cassa}</GestioneOFondo>"
        f"<TipoDiContribuzione>Contratto a tempo indeterminato</TipoDiContribuzione>"
        f"<AnniContribUtiliDiritto>{anni}</AnniContribUtiliDiritto><MesiContribUtiliDiritto>0</MesiContribUtiliDiritto>"
        f"<GiorniContribUtiliDiritto>0</GiorniContribUtiliDiritto></RigaContributiGestionePubblica>"
    )


@pytest.fixture
def estratto(tmp_path):
    """Scrive un estratto inventato: nata il 10/01/1959, emesso il 10/04/2026."""
    def scrivi(privati="", separata="", pubblici=""):
        percorso = tmp_path / "estratto_inventato.xml"
        percorso.write_text(
            '<?xml version="1.0" encoding="UTF-8"?><EstrattoConto><DatiAnagrafici><Cognome>ROSSI</Cognome>'
            "<Nome>PROVA</Nome><DataNascita><Giorno>10</Giorno><Mese>01</Mese><Anno>1959</Anno></DataNascita>"
            "<Sesso>Femmina</Sesso></DatiAnagrafici><Aggiornamento><DataEmissioneEstratto><Giorno>10</Giorno>"
            "<Mese>04</Mese><Anno>2026</Anno></DataEmissioneEstratto></Aggiornamento>"
            f"<RegimeGenerale><Contributi>{privati}</Contributi></RegimeGenerale>"
            f"<RegimeParasubordinati><MontanteParasubordinati>{separata}</MontanteParasubordinati></RegimeParasubordinati>"
            f"<GestionePubblica><ContributiGestionePubblica>{pubblici}</ContributiGestionePubblica></GestionePubblica>"
            "</EstrattoConto>", encoding="utf-8")
        return percorso
    return scrivi


def fpld(anno, settimane=52, retribuzione=9000):
    return _riga(f"{anno}-01-01", f"{anno}-12-31", "FPLD ", "Lavoro dipendente", "Settimane", settimane, settimane, retribuzione)


def test_anno_intero_e_anni_consecutivi_uniti():
    assert periodi_da_righe([riga("2010-01-01", "2010-12-31", 52), riga("2011-01-01", "2011-12-31", 52)], FINE) == [
        {"gestione": "FPLD", "dal": D(2010, 1, 1), "al": D(2011, 12, 31), "tipo": "lavoro"}]


def test_mesi_spezzati_si_scelgono_i_piu_coperti():
    # 26 settimane = 6 mesi; dal 10/03 al 20/09 i mesi toccati sono 7: marzo (22 giorni) e settembre (20).
    # Aprile-agosto sono interi; il sesto mese è marzo, che ha più giorni di settembre.
    p = periodi_da_righe([riga("2010-03-10", "2010-09-20", 26)], FINE)
    assert [(x["dal"], x["al"]) for x in p] == [(D(2010, 3, 1), D(2010, 8, 31))]


def test_meno_settimane_del_periodo_e_avanzo_all_anno_dopo():
    # 50 settimane = 11,54 mesi: 11 il primo anno, 12 il secondo (23,08 in tutto). Mai 24.
    p = periodi_da_righe([riga("2010-01-01", "2010-12-31", 50), riga("2011-01-01", "2011-12-31", 50)], FINE)
    mesi = sum((x["al"].year - x["dal"].year) * 12 + x["al"].month - x["dal"].month + 1 for x in p)
    assert mesi == 23


def test_lavoro_prima_della_disoccupazione():
    # 26 settimane di lavoro fino a giugno e 26 di disoccupazione da luglio: 6 mesi e 6 mesi.
    p = periodi_da_righe([riga("2010-01-01", "2010-06-30", 26),
                          riga("2010-07-01", "2010-12-31", 26, "Disoccupazione")], FINE)
    assert [(x["dal"].month, x["al"].month, x["tipo"]) for x in p] == [(1, 6, "lavoro"), (7, 12, "disoccupazione")]


def test_il_mese_non_concluso_all_emissione_non_conta():
    # Estratto del 10/04/2026: aprile non è finito, restano 3 mesi.
    p = periodi_da_righe([riga("2026-01-01", "2026-04-10", 14)], D(2026, 4, 10))
    assert [(x["dal"], x["al"]) for x in p] == [(D(2026, 1, 1), D(2026, 3, 31))]


def test_dall_xml_al_diritto_in_cumulo(estratto):
    # FPLD 2000-2014 (180 mesi) + Gestione Separata 2015-2019 (60): 240 mesi, 20 anni. 67 anni il 10/01/2026.
    percorso = estratto("".join(fpld(a) for a in range(2000, 2015)), "".join(gs(a, 12) for a in range(2015, 2020)))
    dati, note = caso_da_estratto(percorso)
    assert [(p["gestione"], p["dal"], p["al"]) for p in dati["periodi"]] == [
        ("FPLD", D(2000, 1, 1), D(2014, 12, 31)), ("GS", D(2015, 1, 1), D(2019, 12, 31))]
    assert any("Periodi per cumulo" in n for n in note)
    toml = percorso.with_suffix(".toml")
    toml.write_text(dati_in_toml(dati, note), encoding="utf-8")
    for origine in (percorso, toml):  # lo stesso risultato dall'XML e dal file del caso
        r = simula(leggi_caso(origine), Ipotesi(data_elaborazione=D(2026, 4, 15)))
        e = next(x for x in r.esiti_cumulo if x.codice == "cumulo_vecchiaia")
        assert (e.diritto, e.mesi_utili, e.data_maturazione, e.decorrenza) == (True, 240, D(2026, 1, 10), D(2026, 5, 1))


def test_gestione_separata_mesi_da_inizio_anno(estratto):
    # 5 mesi nel 2010 = gennaio-maggio; nel 1996 si parte da aprile.
    dati, _ = caso_da_estratto(estratto(fpld(2000), gs(1996, 2) + gs(2010, 5) + gs(2011)))
    assert [(p["dal"], p["al"]) for p in dati["periodi"] if p["gestione"] == "GS"] == [
        (D(1996, 4, 1), D(1996, 5, 31)), (D(2010, 1, 1), D(2010, 5, 31))]
    assert dati["assistito"]["primo_contributo"] == D(1996, 4, 1)


def test_dipendenti_pubblici_segnalati(estratto):
    # 10 anni allo Stato dal 1985: non è contributiva pura; il cumulo con lo Stato non è ancora calcolato.
    percorso = estratto(fpld(2000), pubblici=pubblico("01/01/1985", "31/12/1994", 10))
    dati, _ = caso_da_estratto(percorso)
    assert dati["assistito"]["primo_contributo"] == D(1985, 1, 1)
    assert dati["assistito"]["altre_gestioni"] == ["dipendenti dello Stato (CTPS): 520 settimane (1985-1994)"]
    assert dati["periodi"] == []


def test_solo_pubblici_messaggio_chiaro(estratto):
    dati, note = caso_da_estratto(estratto(pubblici=pubblico(
        "01/01/1985", "31/12/1994", 10, "Cassa Pensione Dipendenti Enti Locali")))
    assert dati["assistito"]["gestione"] == "CPDEL"
    assert dati["assistito"]["settimane_al_1994"] == 520
    assert not dati["retribuzioni"]
    assert any("misura" in nota for nota in note)


def test_solo_fpld_nessun_periodo(estratto):
    dati, note = caso_da_estratto(estratto(fpld(2000)))
    assert dati["periodi"] == [] and dati["assistito"]["altre_gestioni"] == []
    assert "[[periodi]]" not in dati_in_toml(dati, note)


def test_riga_senza_data_segnalata_e_non_contata(estratto):
    senza_data = ("<RigaContributi><TipoContributo>Settimane</TipoContributo>"
                  "<ContributiUtiliDiritto>13</ContributiUtiliDiritto></RigaContributi>")
    dati, note = caso_da_estratto(estratto(fpld(2000) + senza_data))
    assert dati["assistito"]["settimane_totali"] == 52
    assert any("senza data, NON contate: 13 settimane" in n for n in note)


def riga_fpld(dal, al, settimane, euro, tipo="Lavoro dipendente"):
    return _riga(dal, al, "FPLD ", tipo, "Settimane", settimane, settimane, euro)


def anni_di_lavoro(euro_nel_mezzo, settimane=24):
    return (riga_fpld("2015-01-01", "2015-12-31", 52, 15600)
            + riga_fpld("2016-01-01", "2016-12-31", settimane, euro_nel_mezzo)
            + riga_fpld("2017-01-01", "2017-12-31", 52, 16120))


@pytest.mark.parametrize("euro,settimane,segnalato", [
    (15600, 24, True),    # paga settimanale 650 contro circa 300
    (7200, 24, False),    # paga proporzionata alle settimane
    (26000, 40, False),   # quasi un anno intero: non si segnala
])
def test_anno_con_poche_settimane_e_paga_intera(estratto, euro, settimane, segnalato):
    _, note = caso_da_estratto(estratto(anni_di_lavoro(euro, settimane)))
    assert any("Poche settimane" in n and "2016" in n for n in note) is segnalato


def test_servizio_militare_gia_accreditato(estratto):
    leva = riga_fpld("1980-01-01", "1980-12-31", 52, 0, "Servizio militare")
    con, _ = caso_da_estratto(estratto(leva + anni_di_lavoro(7200)))
    senza, _ = caso_da_estratto(estratto(anni_di_lavoro(7200)))
    assert con["assistito"]["servizio_militare"] is True
    assert "servizio_militare" not in senza["assistito"]
    for dati, atteso in ((con, False), (senza, True)):
        dati["assistito"]["sesso"] = "M"
        r = simula(caso_da_dizionario(dati), Ipotesi(data_elaborazione=D(2026, 4, 10)))
        assert any(v.titolo == "Servizio militare" for v in r.verifiche) is atteso


@pytest.mark.parametrize("al,avviso", [("2026-02-28", True), ("2026-03-31", False), ("2024-12-31", False)])
def test_mesi_scoperti_prima_dell_estratto(estratto, al, avviso):
    # Estratto del 10/04/2026: due mesi scarsi scoperti si segnalano, dieci giorni o più di un anno no.
    _, note = caso_da_estratto(estratto(riga_fpld(f"{al[:4]}-01-01", al, 8, 4000)))
    trovate = [n for n in note if "Ultimo contributo registrato" in n]
    assert bool(trovate) is avviso
    assert all("data_riferimento = 2026-02-28" in n for n in trovate)
