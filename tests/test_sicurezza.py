"""Militari, polizia e vigili del fuoco: solo date. Dati INVENTATI, conti fatti a mano nei commenti."""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cli import main
from mariapensioni.import_estratto import caso_da_estratto
from mariapensioni.input_caso import caso_da_dizionario, leggi_caso
from mariapensioni.modelli import Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.report_testo import resoconto_testo
from mariapensioni.sicurezza import aumenti, servizio_utile
from mariapensioni.simulazione import simula
from test_import_pubblici import con_maggiorazioni, riga, xml  # noqa: F401  (xml è una fixture)

NORMATIVA = Normativa()
ELABORAZIONE = Ipotesi(data_elaborazione=date(2026, 12, 30))
POLIZIA = "Servizio di istituto con percezione dell'indennita' mensile (1/5)"
ESEMPIO = Path(__file__).parents[1] / "esempi" / "polizia.toml"


def caso(nascita=date(1970, 5, 20), dal=1991, aumento_fino=2010, **altro):
    """Servizio pieno dal 1° gennaio di "dal" al 31/12/2025, con un quinto registrato fino a "aumento_fino"."""
    contributi = [{"anno": a, "gestione": "CTPS", "effettive": 52.0,
                   **({"aumento": 10.4} if a <= aumento_fino else {"servizio_senza_aumento": 52.0})}
                  for a in range(dal, 2026)]
    return caso_da_dizionario({"assistito": {
        "nome": "Prova", "sesso": "M", "data_nascita": nascita, "gestione": "CTPS", "comparto_sicurezza": True,
        "data_riferimento": date(2025, 12, 31), "primo_contributo": date(dal, 1, 1),
        "settimane_totali": 52.0 * (2026 - dal), "settimane_annue_future": 52.0, "altre_gestioni": [], **altro,
    }, "contributi": contributi})


def esiti(c, ipotesi=ELABORAZIONE):
    return {e.codice.removeprefix("comparto_"): e for e in simula(c, ipotesi).esiti}


def test_aumento_sommato_una_volta_e_al_massimo_cinque_anni():
    c = caso()
    # 20 anni con un quinto = 4 anni; 35 + 4 = 39 anni.
    assert aumenti(c, c.data_riferimento, NORMATIVA) == pytest.approx(4 * 52)
    assert servizio_utile(c, c.data_riferimento, NORMATIVA) == pytest.approx(39 * 52)
    # 35 anni con un quinto = 7 anni, ma ne contano 5.
    tutto = caso(aumento_fino=2025)
    assert aumenti(tutto, tutto.data_riferimento, NORMATIVA) == 5 * 52
    # Con l'ipotesi "anche dove manca" si arriva allo stesso limite.
    assert aumenti(c, c.data_riferimento, NORMATIVA, anche_mancanti=True) == 5 * 52


def test_date_delle_tre_strade():
    e = esiti(caso())
    # 39 anni a fine 2025: 41 anni e 3 mesi (requisito 2028) alla fine di marzo 2028, più 15 mesi.
    assert e["anzianita"].data_maturazione.replace(day=1) in (date(2028, 3, 1), date(2028, 4, 1))
    assert e["anzianita"].decorrenza in (date(2029, 7, 1), date(2029, 8, 1))
    # 58 anni e 3 mesi il 20/08/2028, più 12 mesi.
    assert e["eta"].data_maturazione == date(2028, 8, 20) and e["eta"].decorrenza == date(2029, 9, 1)
    # 60 anni il 20/05/2030 con un'anzianità già maturata: mese dopo.
    assert e["limite_eta"].data_maturazione == date(2030, 5, 20) and e["limite_eta"].decorrenza == date(2030, 6, 1)
    assert all(x.note[0].startswith("Importo non calcolato.") for x in e.values())


def test_requisito_raggiunto_prima_dell_estratto():
    # Dal 1985 con un quinto fino al 2010 (5 anni): 41 anni alla fine del 2020, 15 mesi dopo = 1/4/2022.
    # La finestra è finita da tempo: la prima data utile è il mese dopo la verifica.
    e = esiti(caso(nascita=date(1966, 3, 10), dal=1985))["anzianita"]
    assert abs((e.data_maturazione - date(2020, 12, 31)).days) <= 2
    assert e.decorrenza == date(2027, 1, 1) and any("Finestra già conclusa" in n for n in e.note)


def test_finestra_ancora_aperta_dopo_l_estratto():
    # 58 anni il 10/03/2026 con più di 35 anni: decorrenza dal 1/4/2027, non dal mese della verifica.
    e = esiti(caso(nascita=date(1968, 3, 10)))["eta"]
    assert e.data_maturazione == date(2026, 3, 10) and e.decorrenza == date(2027, 4, 1)


def test_limite_di_eta_senza_anzianita_maturata():
    # Dal 2004, nato il 15/06/1966: 60 anni nel 2026 con 22 anni di servizio e nessuna anzianità.
    c = caso(nascita=date(1966, 6, 15), dal=2004)
    e = esiti(c)["limite_eta"]
    # 61 anni il 15/06/2027, ma nel 2027 ne servono 61 e 1 mese: 15/07/2027, più 12 mesi.
    assert e.data_maturazione == date(2027, 7, 15) and e.decorrenza == date(2028, 8, 1)
    assert any("importo minimo" in n for n in e.note)  # primo contributo dopo il 1995
    # Con il limite a 63 anni tutto si sposta: 64 anni e 3 mesi il 15/09/2030.
    alto = esiti(replace(c, limite_eta=63))["limite_eta"]
    assert alto.nome == "Limite di età (63 anni)" and alto.data_maturazione == date(2030, 9, 15)


def test_nota_con_gli_anni_senza_aumento():
    e = esiti(caso())["anzianita"]
    nota = next(n for n in e.note if "un quinto spetta" in n)
    assert "2011-2025" in nota
    # Senza anni mancanti e con il limite dei 5 anni già raggiunto non c'è niente da segnalare.
    assert not any("un quinto spetta" in n for x in esiti(caso(aumento_fino=2025)).values() for n in x.note)


def test_mese_in_piu_dal_2028_solo_segnalato():
    assert any("L. 199/2025" in n for n in esiti(caso())["eta"].note)
    assert not any("L. 199/2025" in n for n in esiti(caso(nascita=date(1968, 3, 10)))["eta"].note)
    assert not any("L. 199/2025" in n for n in esiti(caso())["limite_eta"].note)


def test_campi_controllati():
    with pytest.raises(ValueError, match="CTPS"):
        caso(gestione="CPDEL")
    with pytest.raises(ValueError, match="limite_eta"):
        caso(limite_eta=80)


def carriera(dal=1991, fino=2026, aumento_fino=2010):
    return "".join(con_maggiorazioni(r, POLIZIA) if a <= aumento_fino else r
                   for a in range(dal, fino) for r in [riga("Stato", a, tipo="Contratto a tempo indeterminato")])


def test_estratto_riconosciuto(xml):  # noqa: F811
    dati, note = caso_da_estratto(xml(carriera(), sesso="M"))
    assert dati["assistito"]["comparto_sicurezza"] is True and dati["assistito"]["gestione"] == "CTPS"
    c = leggi_caso(xml(carriera(), sesso="M"))
    assert c.settimane_totali == 35 * 52  # l'aumento resta fuori dal servizio
    assert sum(x.aumento for x in c.contributi_per_anno) == pytest.approx(4 * 52)
    assert sum(x.servizio_senza_aumento for x in c.contributi_per_anno) == pytest.approx(15 * 52)
    assert any("confermare" in n for n in note) and not any("ultima_retribuzione" in n for n in note)


def test_misura_dell_aumento(xml):  # noqa: F811
    imbarco = "Imbarco su mezzi di superficie - L. 78/83, art.18 (misura 3,5%, diritto 1/3)"
    campagna = "Impiego operativo di campagna - L. 187/76, art.17 (1/5)"
    # Due maggiorazioni sullo stesso periodo: vale la più alta, senza sommarle.
    c = leggi_caso(xml(con_maggiorazioni(riga("Stato", 2000), campagna, imbarco), sesso="M"))
    assert c.contributi_per_anno[0].aumento == pytest.approx(52 / 3)
    ignota = con_maggiorazioni(riga("Stato", 2001), "Impiego operativo di campagna")
    c = leggi_caso(xml(ignota, sesso="M"))
    assert c.contributi_per_anno[0].aumento == 0
    assert any("senza una misura leggibile" in n for n in c.note_importazione)


def test_chi_non_e_del_comparto(xml):  # noqa: F811
    civile = leggi_caso(xml("".join(riga("Stato", a) for a in range(1996, 2026)), sesso="M"))
    assert not civile.comparto_sicurezza and all(x.aumento == 0 for x in civile.contributi_per_anno)
    # La polizia locale sta nella cassa degli enti locali.
    locale = riga("Cassa Pensione Dipendenti Enti Locali", tipo="Polizia municipale")
    assert not leggi_caso(xml(locale)).comparto_sicurezza
    with pytest.raises(ValueError, match="Cassa Stato"):
        caso_da_estratto(xml(locale), "sicurezza")
    # Un civile con molti anni di lavori insalubri e pochi di campagna non è riconosciuto da solo.
    insalubri = "".join(con_maggiorazioni(riga("Stato", a), "Servizi per lavori insalubri (1/4)") for a in range(1990, 2010))
    misto = insalubri + con_maggiorazioni(riga("Stato", 2010), POLIZIA)
    with pytest.raises(ValueError, match="Scegliere il tipo di simulazione"):
        caso_da_estratto(xml(misto))
    assert caso_da_estratto(xml(misto), "sicurezza")[0]["assistito"]["comparto_sicurezza"] is True


def test_pubblico_e_privato_insieme(xml):  # noqa: F811
    from test_import_estratto import _riga
    prima = _riga("1988-01-01", "1988-12-31", "FPLD", "Lavoro", "Settimane", 52, 52, 9000)
    dopo = _riga("2020-01-01", "2020-12-31", "FPLD", "Lavoro", "Settimane", 52, 52, 20000)
    # Lavoro privato prima del corpo: regole del comparto, con il privato elencato a parte.
    c = leggi_caso(xml(prima + carriera(), sesso="M"))
    assert c.comparto_sicurezza and c.settimane_totali == 35 * 52 and len(c.altre_gestioni) == 1
    assert "Ricongiunzione" in [v.titolo for v in simula(c, ELABORAZIONE).verifiche]
    # Lavoro privato dopo il corpo: regole del privato, salvo scelta diversa.
    ex = xml(carriera(1991, 2000) + dopo, sesso="M")
    assert leggi_caso(ex).gestione == "FPLD"
    assert leggi_caso(ex, "sicurezza").comparto_sicurezza
    assert leggi_caso(ex, "privato").gestione == "FPLD"


def test_scelta_del_tipo(xml, capsys):  # noqa: F811
    with pytest.raises(ValueError, match="non ci sono contributi da dipendente pubblico"):
        from test_import_estratto import _riga
        caso_da_estratto(xml(_riga("2020-01-01", "2020-12-31", "FPLD", "Lavoro", "Settimane", 52, 52, 20000)), "pubblico")
    with pytest.raises(ValueError, match="non riconosciuto"):
        caso_da_estratto(xml(carriera()), "altro")
    with pytest.raises(ValueError, match="solo con un estratto XML"):
        leggi_caso(ESEMPIO, "sicurezza")
    assert main(["calcola", str(xml(carriera(), sesso="M")), "--tipo", "sicurezza", "--opzioni"]) == 0
    assert "Limite di et" in capsys.readouterr().out


def test_vista_anonima_e_json(capsys):
    r = anonimizza(simula(leggi_caso(ESEMPIO), ELABORAZIONE))
    testo = resoconto_testo(r)
    assert "20/05/" not in testo and "20/08/" not in testo and "Esempio agente" not in testo
    assert main(["calcola", str(ESEMPIO), "--sintesi", "--anonimo", "--data-elaborazione", "2026-12-30"]) == 0
    assert json.loads(capsys.readouterr().out)
