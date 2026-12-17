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
    # Primo contributo in qualsiasi gestione (qui commercianti 1990), non solo nel FPLD (1992):
    # decide se la posizione è contributiva pura.
    assert a["primo_contributo"] == date(1990, 1, 1)
    assert any("non è contributiva pura" in n for n in note)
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


def test_tetto_annuo_prima_gli_effettivi(tmp_path):
    # Stesso anno: 52 settimane di lavoro e 30 di disoccupazione agricola sovrapposte.
    # Valgono 52 settimane, tutte effettive: le figurative non devono "rubare" settimane.
    xml = ESTRATTO_INVENTATO.replace(
        "<Contributi>",
        "<Contributi>"
        + _riga("2005-01-01", "2005-12-31", "FPLD ", "Lavoro dipendente", "Settimane", 52, 52, 20000)
        + _riga("2005-01-01", "2005-12-31", "FPLD ", "Disoccupazione agricola", "Settimane", 30, 30),
    )
    percorso = tmp_path / "sovrapposte.xml"
    percorso.write_text(xml, encoding="utf-8")
    a = caso_da_estratto(percorso)[0]["assistito"]
    assert a["settimane_totali"] == 208 + 52
    assert a["settimane_figurative_altra_disoccupazione"] == 0
    assert a["settimane_figurative"] == 52  # solo la NASpI del 2020


def test_riga_a_cavallo_d_anno(tmp_path):
    # Servizio militare dal 01/07/1986 al 30/06/1987: 52 settimane, metà per anno.
    # Prima finivano tutte nel 1986; ora 26 nel 1986 e 26 nel 1987 (nessuna persa).
    xml = ESTRATTO_INVENTATO.replace(
        "<Contributi>",
        "<Contributi>" + _riga("1986-07-01", "1987-06-30", "FPLD ", "Servizio militare", "Settimane", 52, 52),
    )
    percorso = tmp_path / "militare.xml"
    percorso.write_text(xml, encoding="utf-8")
    dati = caso_da_estratto(percorso)[0]
    assert dati["assistito"]["settimane_totali"] == 208 + 52
    anni = {c["anno"]: c["figurative"] for c in dati["contributi"] if c["gestione"] == "FPLD" and c["anno"] in (1986, 1987)}
    assert anni == {1986: pytest.approx(26.1, abs=0.2), 1987: pytest.approx(25.9, abs=0.2)}


def test_trattamento_speciale_agricolo(tmp_path):
    # "Trattamento speciale agr" (abbreviato) è agricolo: 270 giornate = 52 settimane.
    xml = ESTRATTO_INVENTATO.replace(
        "<Contributi>",
        "<Contributi>" + _riga("1986-01-01", "1986-12-31", "FPLD ", "Trattamento speciale agr", "Giorni", 270, 270),
    )
    percorso = tmp_path / "speciale.xml"
    percorso.write_text(xml, encoding="utf-8")
    assert caso_da_estratto(percorso)[0]["assistito"]["settimane_totali"] == 208 + 52


def test_xml_rovinato_da_errore_chiaro(tmp_path):
    percorso = tmp_path / "rovinato.xml"
    percorso.write_text("<?xml version='1.0'?><EstrattoConto><DatiAnagrafici>", encoding="utf-8")
    with pytest.raises(ValueError, match="non è un XML valido"):
        caso_da_estratto(percorso)


def test_calcolo_da_xml_conserva_le_note(estratto):
    # Con "calcola estratto.xml" gli avvisi dell'importazione finiscono nel resoconto.
    from mariapensioni.input_caso import leggi_caso
    from mariapensioni.modelli import Ipotesi
    from mariapensioni.simulazione import simula

    caso = leggi_caso(estratto)
    r = simula(caso, Ipotesi(data_elaborazione=date(2026, 12, 17)))
    assert any("altre gestioni" in a for a in r.avvisi)


def test_toml_con_bom(tmp_path):
    # Blocco note e PowerShell possono salvare "UTF-8 con BOM": il file va letto lo stesso.
    from mariapensioni.input_caso import leggi_caso

    testo = (
        '[assistito]\nsesso = "M"\ndata_nascita = 1960-01-01\ndata_riferimento = 2026-01-01\n'
        "primo_contributo = 2000-01-01\nsettimane_totali = 1000\n"
    )
    percorso = tmp_path / "caso_bom.toml"
    percorso.write_bytes(b"\xef\xbb\xbf" + testo.encode("utf-8"))
    assert leggi_caso(percorso).settimane_totali == 1000


def test_grafici_situazione(estratto):
    # I grafici mostrano le gestioni, i requisiti e gli anni senza contributi (1991 qui).
    from mariapensioni.input_caso import leggi_caso
    from mariapensioni.modelli import Ipotesi
    from mariapensioni.report_testo import resoconto_testo
    from mariapensioni.simulazione import simula

    testo = resoconto_testo(simula(leggi_caso(estratto), Ipotesi(data_elaborazione=date(2026, 12, 17))))
    assert testo.index("SITUAZIONE CONTRIBUTIVA") < testo.index("VERIFICA DEL DIRITTO")
    assert "commercianti" in testo and "Verso i requisiti contributivi" in testo
    assert "1991 " in testo and "<- nessun contributo" in testo
    assert max(len(riga) for riga in testo.splitlines()) <= 110  # righe lunghe a capo


def test_toml_rileggibile(estratto):
    import tomllib

    dati, note = caso_da_estratto(estratto)
    testo = dati_in_toml(dati, note)
    caso = caso_da_dizionario(tomllib.loads(testo))
    assert caso.settimane_totali == 208
    assert caso.sistema == "misto"


def test_gestione_principale_artigiani(tmp_path):
    # Artigiano per 5 anni (260 settimane) e dipendente per meno: il caso diventa da artigiano,
    # con i redditi d'impresa come retribuzioni, e il FPLD resta tra le altre gestioni.
    righe_art = "".join(
        _riga(f"{anno}-01-01", f"{anno}-12-31", "ART  ", "Titolare di impresa ART.", "Mesi", 12, 12.0, 20000)
        for anno in range(2011, 2016)
    )
    xml = ESTRATTO_INVENTATO.replace("<Contributi>", "<Contributi>" + righe_art)
    percorso = tmp_path / "artigiano_inventato.xml"
    percorso.write_text(xml, encoding="utf-8")
    dati, note = caso_da_estratto(percorso)
    assert dati["assistito"]["gestione"] == "ART"
    assert dati["assistito"]["settimane_totali"] == 260
    assert {r["anno"] for r in dati["retribuzioni"]} == set(range(2011, 2016))
    assert "lavoro dipendente (FPLD)" in " ".join(dati["assistito"]["altre_gestioni"])
    assert any("gestione principale (artigiani)" in n for n in note)
