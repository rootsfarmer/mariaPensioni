"""Prove della lettura dell'estratto conto INPS in XML, con un estratto INVENTATO.

L'XML è scritto qui dentro come testo: nel repository non deve mai finire un estratto vero.
"""

from datetime import date

import pytest

from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import caso_da_dizionario


def _riga(dal, al, fondo, tipo, unita, diritto, calcolo, euro=None, nota=None):
    d1, d2 = date.fromisoformat(dal), date.fromisoformat(al)
    retribuzione = f"<RetribuzioneEuro>{euro}</RetribuzioneEuro>" if euro is not None else ""
    if nota:
        retribuzione += f"<PrimaNota><Codice>{nota}</Codice><Descrizione>nota</Descrizione></PrimaNota>"
    return (
        "<RigaContributi>"
        f"<Dal><Giorno>{d1.day:02}</Giorno><Mese>{d1.month:02}</Mese><Anno>{d1.year}</Anno></Dal>"
        f"<Al><Giorno>{d2.day:02}</Giorno><Mese>{d2.month:02}</Mese><Anno>{d2.year}</Anno></Al>"
        f"<CodiceFondo>{fondo}</CodiceFondo><TipoContribuzione>{tipo}</TipoContribuzione>"
        f"<TipoContributo>{unita}</TipoContributo>"
        f"<ContributiUtiliDiritto>{diritto}</ContributiUtiliDiritto>"
        f"<ContributiUtiliCalcolo>{calcolo}</ContributiUtiliCalcolo>{retribuzione}"
        "</RigaContributi>"
    )


ESTRATTO_INVENTATO = (
    '<?xml version="1.0" encoding="UTF-8"?><EstrattoConto>'
    "<DatiAnagrafici><Cognome>ROSSI</Cognome><Nome>PROVA</Nome>"
    "<DataNascita><Giorno>15</Giorno><Mese>03</Mese><Anno>1962</Anno></DataNascita>"
    "<Sesso>Femmina</Sesso></DatiAnagrafici>"
    "<Aggiornamento><DataEmissioneEstratto><Giorno>10</Giorno><Mese>01</Mese><Anno>2026</Anno>"
    "</DataEmissioneEstratto></Aggiornamento><RegimeGenerale><Contributi>"
    + _riga("1990-01-01", "1990-12-31", "COM  ", "Titolare di impresa COM.", "Mesi", 12, 12.0, 5000)
    + _riga("1992-01-01", "1992-12-31", "FPLD ", "Lavoro dipendente", "Settimane", 52, 52.0, 10000)
    + _riga("1995-01-01", "1995-12-31", "FPLD ", "Lavoro dipendente", "Settimane", 52, 52.0, 12000)
    # due righe dello stesso anno che si sovrappongono: in tutto non più di 52 settimane
    + _riga("2010-01-01", "2010-06-30", "FPLD ", "Lavoro dipendente", "Settimane", 30, 30.0, 9000)
    + _riga("2010-06-01", "2010-12-31", "FPLD ", "Lavoro dipendente", "Settimane", 30, 30.0, 9000)
    + _riga("2020-01-01", "2020-12-31", "FPLD ", "Contr.Figurativa NASpI", "Settimane", 52, 52.0, 8000, nota="O")
    + _riga("2021-01-01", "2021-03-31", "FPLD ", "Malattia/infort.(ad int)", "Settimane", 0, 0.0, 1000)
    + _riga("2021-04-01", "2021-12-31", "EXT  ", "Estero:lavoro dip/aut.", "Mesi", 9, 9.0)
    + "</Contributi></RegimeGenerale></EstrattoConto>"
)


@pytest.fixture
def estratto(tmp_path):
    percorso = tmp_path / "estratto_inventato.xml"
    percorso.write_text(ESTRATTO_INVENTATO, encoding="utf-8")
    return percorso


def test_dati_principali(estratto):
    dati, note = caso_da_estratto(estratto)
    a = dati["assistito"]
    assert a["sesso"] == "F"
    assert a["data_nascita"] == date(1962, 3, 15)
    assert a["data_riferimento"] == date(2026, 1, 10)
    assert a["primo_contributo"] == date(1992, 1, 1)  # primo contributo FPLD
    # 52 + 52 + 52 (2010, massimo 52) + 52 (NASpI) = 208
    assert a["settimane_totali"] == 208
    assert a["settimane_figurative"] == 52
    assert a["settimane_figurative_disoccupazione"] == 52
    assert a["settimane_al_1992"] == 52
    assert a["settimane_al_1995"] == 104


def test_altre_gestioni_elencate_non_sommate(estratto):
    dati, note = caso_da_estratto(estratto)
    altre = " ".join(dati["assistito"]["altre_gestioni"])
    assert "commercianti: 52 settimane" in altre  # 12 mesi = 52 settimane
    assert "estero: 39 settimane" in altre  # 9 mesi = 39 settimane
    assert any("cumulo" in n for n in note)


def test_retribuzioni_per_anno(estratto):
    dati, _ = caso_da_estratto(estratto)
    per_anno = {r["anno"]: r for r in dati["retribuzioni"]}
    assert per_anno[2010]["imponibile"] == 18000
    assert per_anno[2010]["settimane"] == 52
    assert 1990 not in per_anno  # commercianti: non nel FPLD


def test_giornate_agricole(tmp_path):
    # Operaia agricola: 135 giornate di lavoro + 135 di disoccupazione agricola = 270 = 52 settimane.
    xml = ESTRATTO_INVENTATO.replace(
        "<Contributi>",
        "<Contributi>"
        + _riga("1985-01-01", "1985-12-31", "FPLD ", "Agricolo giornaliero", "Giorni", 135, 135)
        + _riga("1985-01-01", "1985-12-31", "FPLD ", "Disoccupazione agricola", "Giorni", 135, 135),
    )
    percorso = tmp_path / "agricola_inventata.xml"
    percorso.write_text(xml, encoding="utf-8")
    dati, note = caso_da_estratto(percorso)
    assert dati["assistito"]["settimane_totali"] == 208 + 52
    assert dati["assistito"]["primo_contributo"] == date(1985, 1, 1)
    assert any("ECOCERT" in n for n in note)
    # disoccupazione agricola senza nota "O": utile per l'anticipata, non per i 35 anni
    assert dati["assistito"]["settimane_figurative_altra_disoccupazione"] == 26
    assert dati["assistito"]["settimane_figurative_disoccupazione"] == 52  # solo la NASpI


def test_toml_rileggibile(estratto):
    import tomllib

    dati, note = caso_da_estratto(estratto)
    testo = dati_in_toml(dati, note)
    caso = caso_da_dizionario(tomllib.loads(testo))
    assert caso.settimane_totali == 208
    assert caso.sistema == "misto"
