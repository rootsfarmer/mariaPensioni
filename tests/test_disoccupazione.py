"""DIS1. Estratti interamente inventati."""
from datetime import date

import pytest

from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.simulazione import simula
from test_import_estratto import _riga
from test_periodi_estratto import estratto, fpld
from test_importi_cumulo import gs


def voce(anno, settimane, euro=None, tipo="Disoccupazione", fondo="FPLD", nota=None):
    return _riga(f"{anno}-01-01", f"{anno}-12-31", fondo, tipo, "Settimane",
                 settimane, settimane, euro, nota)


def lavoro(anno, settimane=30, euro=12000):
    return voce(anno, settimane, euro, "Lavoro dipendente")


def imponibili(dati):
    return {r["anno"]: r["imponibile"] for r in dati["retribuzioni"] if r.get("gestione") != "GS"}


@pytest.mark.parametrize("settimane", [22, 30, 52])
def test_media_e_tetto(estratto, settimane):
    # 12.000 / 30 = 400. Al massimo altre 22 settimane, anche in due righe.
    dati, note = caso_da_estratto(estratto(voce(2012, 10) + lavoro(2012) + voce(2012, settimane - 10)))
    assert dati["retribuzioni"] == [{"anno": 2012, "imponibile": 20800, "settimane": 52}]
    assert dati["assistito"]["settimane_totali"] == 52
    testo = " ".join(note)
    assert all(t in testo for t in ("2012", "art. 8 L. 155/1981", "tredicesima", "TOML"))
    assert "retribuzione mancante" not in testo


def test_precedente_piu_vicino_senza_arrotondare(estratto):
    # Media ponderata di 3001 / 7. Moltiplicare prima di arrotondare.
    righe = lavoro(2006) + lavoro(2009, 3, 1000) + lavoro(2009, 4, 2001) + voce(2011, 21)
    dati, _ = caso_da_estratto(estratto(righe + lavoro(2012)))
    assert imponibili(dati)[2011] == 9003


def test_anno_senza_base(estratto):
    dati, note = caso_da_estratto(estratto(voce(2009, 22) + lavoro(2010)))
    assert 2009 not in imponibili(dati)
    assert any("22 settimane" in n for n in note)


@pytest.mark.parametrize("anno,tipo", [(2013, "Disoccupazione"), (2011, "Disoccupazione agricola"),
                                       (2011, "Malattia"), (2011, "Militare"), (2011, "Maternità"),
                                       (2011, "ASpI"), (2011, "Disoccupazione ordinaria")])
def test_esclusioni(estratto, anno, tipo):
    dati, note = caso_da_estratto(estratto(lavoro(anno) + voce(anno, 22, tipo=tipo)))
    assert imponibili(dati)[anno] == 12000
    assert any("22 settimane" in n for n in note)


def test_base_solo_lavoro(estratto):
    righe = lavoro(2009) + voce(2010, 3, 8000, "Lavoro agricolo") + voce(2010, 4, 2000, "Malattia")
    righe += voce(2010, 3, 3000, "Lavoro dipendente", nota="O") + lavoro(2010, 0, 500)
    righe += lavoro(2010, 4, 0) + voce(2010, 1, 500, "Versamenti volontari") + voce(2011, 10)
    dati, _ = caso_da_estratto(estratto(righe))
    assert imponibili(dati)[2011] == 4000


def test_anno_saturo_e_importo_gia_presente(estratto):
    righe = lavoro(2010, 52, 20000) + voce(2010, 5) + lavoro(2011) + voce(2011, 22, 7000)
    dati, note = caso_da_estratto(estratto(righe))
    assert imponibili(dati) == {2010: 20000, 2011: 19000}
    assert not any("retribuzione stimata" in n for n in note)


def test_gestione_diversa(estratto):
    righe = voce(2011, 30, 12000, "Lavoro dipendente", "COM") + voce(2011, 22, fondo="COM")
    dati, _ = caso_da_estratto(estratto(righe))
    assert imponibili(dati) == {2011: 12000}


def test_confine_2012(estratto):
    ponte = _riga("2012-12-01", "2013-01-31", "FPLD", "Disoccupazione", "Settimane", 8, 8)
    dati, note = caso_da_estratto(estratto(lavoro(2012) + ponte))
    assert imponibili(dati) == {2012: 13600}
    assert any("4 settimane hanno" in n for n in note)


def test_due_anni(estratto):
    # 31 giorni a dicembre e 31 a gennaio. Quattro settimane a 400 e quattro a 500.
    ponte = _riga("2011-12-01", "2012-01-31", "FPLD", "Disoccupazione", "Settimane", 8, 8)
    dati, _ = caso_da_estratto(estratto(lavoro(2011) + ponte + lavoro(2012, 20, 10000)))
    assert imponibili(dati) == {2011: 13600, 2012: 12000}


def test_cumulo_con_stima(estratto, tmp_path):
    # Retribuzioni alte: con soli contributi dal 1996 la pensione deve raggiungere l'assegno sociale.
    privati = "".join(fpld(y, retribuzione=20000) for y in range(2006, 2025) if y != 2010) + voce(2010, 52)
    file = estratto(privati, gs(2025, 2500, 12, 10000, 2500))
    dati, note = caso_da_estratto(file)
    assert imponibili(dati)[2010] == 20000
    assert not dati["assistito"].get("anni_incompleti_cumulo")
    assert not dati["assistito"].get("anni_disoccupazione_fpld")
    toml = tmp_path / "prova.toml"
    toml.write_text(dati_in_toml(dati, note), encoding="utf-8")
    for percorso in (file, toml):
        r = simula(leggi_caso(percorso), Ipotesi(data_elaborazione=date(2026, 4, 10)))
        assert r.esiti_cumulo[0].importo is not None


def test_altra_lacuna_nello_stesso_anno(estratto):
    righe = lavoro(2010) + voce(2010, 20) + voce(2010, 2, tipo="Malattia")
    dati, note = caso_da_estratto(estratto(righe, gs(2025, 2500, 12, 10000, 2500)))
    assert dati["assistito"]["anni_incompleti_cumulo"] == [2010]
    assert not dati["assistito"].get("anni_disoccupazione_fpld")
    assert any("2 settimane hanno" in n for n in note)
