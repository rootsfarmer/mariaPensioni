"""Errori di compilazione su casi fittizi, senza mostrare valori personali."""
from datetime import date
from pathlib import Path
import tomllib

import pytest

from mariapensioni.cli import main
from mariapensioni.input_caso import caso_da_dizionario
from mariapensioni.modelli import Ipotesi
from mariapensioni.simulazione import simula

ESEMPI = Path(__file__).resolve().parents[1] / "esempi"


@pytest.fixture
def dati():
    return tomllib.loads((ESEMPI / "contributivo_puro.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("campo,valore", [
    ("sesso", 1), ("nome", False), ("gestione", ["FPLD"]),
    ("data_nascita", "1962-04-20"), ("primo_contributo", 2000),
    ("data_cessazione", "2027-01-01"), ("data_riferimento", True),
    ("settimane_totali", -1), ("settimane_totali", float("inf")),
    ("settimane_figurative", False), ("settimane_annue_future", float("nan")),
    ("retribuzione_annua_futura", "15000"), ("aliquota_futura", float("-inf")),
    ("numero_figli", 1.5), ("numero_figli", -1), ("mesi_posticipo_sanitario", True),
    ("date_nascita_figli", ["2000-01-01"]), ("altre_gestioni", "GS"),
    ("altre_gestioni", [1]), ("servizio_militare", "false"),
    ("computo_gs", "false"), ("sanitario", 0), ("opzione_contributiva", "no"),
])
def test_assistito_non_valido(dati, campo, valore):
    dati["assistito"][campo] = valore
    with pytest.raises(ValueError, match=campo):
        caso_da_dizionario(dati)


@pytest.mark.parametrize("campo", ["primo_contributo", "settimane_totali"])
def test_mancanti(dati, campo):
    del dati["assistito"][campo]
    with pytest.raises(ValueError, match=campo):
        caso_da_dizionario(dati)


@pytest.mark.parametrize("sezione,valore", [
    ("assistito", []), ("retribuzioni", {"anno": 2000}), ("contributi", [True]),
    ("periodi", ["FPLD"]), ("retribuzione", [{"anno": 2000}]),
])
def test_tabella_errata(dati, sezione, valore):
    dati[sezione] = valore
    with pytest.raises(ValueError, match=sezione):
        caso_da_dizionario(dati)


@pytest.mark.parametrize("sezione,campo,valore", [
    ("retribuzioni", "anno", 2010.5), ("contributi", "anno", True),
    ("contributi", "anno", 0), ("retribuzioni", "anno", 10000),
    ("retribuzioni", "imponibile", float("nan")), ("retribuzioni", "imponibile", True),
    ("retribuzioni", "settimane", -4), ("retribuzioni", "aliquota", "testo"),
    ("retribuzioni", "settimane", float("inf")), ("retribuzioni", "gestione", False),
    ("contributi", "effettive", float("nan")), ("contributi", "figurative", -1),
    ("contributi", "settimanne", 52), ("retribuzioni", "aliquta", 32),
])
def test_riga_errata(dati, sezione, campo, valore):
    riga = {"anno": 2020}
    if sezione == "retribuzioni":
        riga["imponibile"] = 20000
    riga[campo] = valore
    dati[sezione] = [riga]
    with pytest.raises(ValueError, match=campo):
        caso_da_dizionario(dati)


@pytest.mark.parametrize("sezione", ["contributi", "retribuzioni"])
def test_anno_assente(dati, sezione):
    dati[sezione] = [{}]
    with pytest.raises(ValueError, match="anno"):
        caso_da_dizionario(dati)


def test_zero_settimane_e_data_valida(dati):
    dati["assistito"].update(settimane_totali=0, settimane_figurative=0,
                              settimane_figurative_malattia=0, settimane_figurative_disoccupazione=0,
                              data_cessazione=date(2027, 1, 1))
    assert caso_da_dizionario(dati).settimane_totali == 0


def test_cli_senza_risultati_parziali(tmp_path, capsys):
    file = tmp_path / "errore.toml"
    file.write_text('[assistito]\nsesso="F"\ndata_nascita=1960-01-01\ndata_riferimento=2026-01-01\n'
                    'primo_contributo=2001-01-01\nsettimane_totali=nan\n', encoding="utf-8")
    assert main(["calcola", str(file), "--anonimo", "--json"]) == 2
    esito = capsys.readouterr()
    assert "settimane_totali" in esito.err and not esito.out


def test_mcp_errore_senza_valori_privati(tmp_path):
    pytest.importorskip("mcp")
    from mariapensioni.server_mcp import calcola_pensione

    file = tmp_path / "errore.toml"
    file.write_text('[assistito]\nsesso="F"\ndata_nascita=1960-01-01\ndata_riferimento=2026-01-01\n'
                    'primo_contributo=2001-01-01\nsettimane_totali=52\n[[retribuzioni]]\n'
                    'imponibile=12345\n', encoding="utf-8")
    esito = calcola_pensione(str(file))
    assert esito.startswith("Errore") and "anno" in esito and "12345" not in esito


@pytest.mark.parametrize("campo,valore", [("imponibile", float("nan")), ("settimane", True), ("aliquota", "x")])
def test_cumulo_errore_economico_conserva_diritto(campo, valore):
    dati = tomllib.loads((ESEMPI / "cumulo.toml").read_text(encoding="utf-8"))
    riga = dati["retribuzioni"][-1]
    riga["gestione"] = "Gestione Separata (GS)"
    riga[campo] = valore
    c = caso_da_dizionario(dati)
    assert c.anni_incompleti_gs == [riga["anno"]]
    assert not c.anni_incompleti_cumulo
    esito = simula(c, Ipotesi(data_elaborazione=date(2026, 4, 1))).esiti_cumulo[0]
    assert esito.diritto and esito.importo is None
    assert str(riga["anno"]) in esito.motivo_senza_importo


@pytest.mark.parametrize("modo", ["senza imponibile", "riga assente", "completo"])
def test_anno_fpld_senza_dati_segnalato_nella_stima_ordinaria(modo):
    # Il cumulo si ferma. La stima ordinaria resta, più bassa, e deve dirlo.
    d = tomllib.loads((ESEMPI / "cumulo.toml").read_text(encoding="utf-8"))
    if modo == "riga assente":
        d["retribuzioni"] = [r for r in d["retribuzioni"] if r["anno"] != 2010]
    elif modo == "senza imponibile":
        del next(r for r in d["retribuzioni"] if r["anno"] == 2010)["imponibile"]
    r = simula(caso_da_dizionario(d), Ipotesi(data_elaborazione=date(2026, 12, 22)))
    assert any(e.importo_mensile for e in r.esiti)
    assert any("FPLD 2010" in a and "inferiore al dovuto" in a for a in r.avvisi) == (modo != "completo")


def test_anno_successivo_all_estratto_segnalato(dati):
    ipotesi = Ipotesi(data_elaborazione=date(2026, 4, 1))
    prima = simula(caso_da_dizionario(dati), ipotesi)
    assert not any("successivi alla data dell'estratto" in a for a in prima.avvisi)
    anno = dati["assistito"]["data_riferimento"].year + 1
    dati["retribuzioni"].append({"anno": anno, "imponibile": 26000.0, "settimane": 52})
    dopo = simula(caso_da_dizionario(dati), ipotesi)
    # Il dato non entra nel calcolo: l'importo resta uguale e l'avviso lo dice.
    assert [e.importo_mensile for e in dopo.esiti] == [e.importo_mensile for e in prima.esiti]
    assert any(a.startswith(f"Dati del {anno} successivi alla data dell'estratto") for a in dopo.avvisi)


@pytest.mark.parametrize("esempio,gestione", [("cumulo", "FPLD"), ("cumulo", "GS"), ("cumulo", "ART"),
                                              ("enti_locali", "CPDEL"), ("stato", "CTPS")])
def test_riga_successiva_all_estratto_non_sospende_gli_importi(esempio, gestione):
    def importi(d):
        r = simula(caso_da_dizionario(d), Ipotesi(data_elaborazione=date(2026, 4, 1)))
        return ([e.importo_mensile for e in r.esiti], [e.importo for e in r.esiti_cumulo],
                any("successivi alla data dell'estratto" in a for a in r.avvisi))

    dati = tomllib.loads((ESEMPI / f"{esempio}.toml").read_text(encoding="utf-8"))
    ordinari, cumulo, avviso = importi(dati)
    assert not avviso and (any(ordinari) or any(cumulo))
    dati.setdefault("retribuzioni", []).append(
        {"anno": 2027, "gestione": gestione, "imponibile": 11000.0, "settimane": 52, "aliquota": 25.0})
    dati.setdefault("contributi", []).append({"anno": 2027, "gestione": gestione, "effettive": 52})
    assert importi(dati) == (ordinari, cumulo, True)
