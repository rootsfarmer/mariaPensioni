"""Casi inventati per il diritto in cumulo e totalizzazione; nessun importo pensionistico."""

from dataclasses import replace
from datetime import date
import json

import pytest

from mariapensioni.anonimo import anonimizza
from mariapensioni.cumulo import valuta_cumulo
from mariapensioni.input_caso import caso_da_dizionario
from mariapensioni.modelli import Caso, Ipotesi, PeriodoAssicurativo
from mariapensioni.normativa import Normativa
from mariapensioni.report_testo import resoconto_json, resoconto_testo
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi


ELABORAZIONE = date(2026, 3, 31)


def p(gestione, dal, al, tipo="lavoro"):
    return PeriodoAssicurativo(gestione, date.fromisoformat(dal), date.fromisoformat(al), tipo)


def caso(periodi, *, nascita=date(1959, 1, 10), sesso="F", altre=("GS",), pensione=False,
         ricongiunzione=False, domanda_ricongiunzione=None, data_riferimento=date(2026, 12, 31)):
    return Caso(
        sesso=sesso,
        data_nascita=nascita,
        gestione="FPLD",
        data_riferimento=data_riferimento,
        primo_contributo=min((x.dal for x in periodi), default=date(2000, 1, 1)),
        settimane_totali=2200,
        settimane_figurative=0,
        settimane_annue_future=0,
        retribuzione_annua_futura=0,
        numero_figli=0,
        altre_gestioni=list(altre) if altre is not None else None,
        periodi=list(periodi),
        pensione_diretta=pensione,
        ricongiunzione_accettata=ricongiunzione,
        data_domanda_ricongiunzione=domanda_ricongiunzione,
    )


def risultato(codice, periodi, **opzioni):
    esiti = valuta_cumulo(caso(periodi, **opzioni), Normativa(), ELABORAZIONE)
    return next(e for e in esiti if e.codice == codice)


def test_tabella_caricata_da_toml():
    n = Normativa()
    assert n.regole_cumulo["prestazioni"]["cumulo_anticipata"]["finestra_mesi"] == 3
    assert n.aggiornamenti["cumulo e totalizzazione"] == date(2026, 12, 28)


@pytest.mark.parametrize("codice,periodi,nascita,maturazione,decorrenza", [
    (
        "cumulo_vecchiaia",
        [p("FPLD", "2006-04-01", "2015-03-31"), p("GS", "2015-04-01", "2026-03-31")],
        date(1959, 1, 10), date(2026, 3, 31), date(2026, 4, 1),
    ),
    (
        "cumulo_anticipata",
        [p("FPLD", "1985-01-01", "2014-12-31"), p("GS", "2015-01-01", "2026-10-31")],
        date(1966, 7, 10), date(2026, 10, 31), date(2027, 2, 1),
    ),
    (
        "totalizzazione_vecchiaia",
        [p("FPLD", "1996-01-01", "2007-12-31"), p("GS", "2008-01-01", "2015-12-31")],
        date(1960, 2, 4), date(2026, 2, 4), date(2027, 9, 1),
    ),
    (
        "totalizzazione_anzianita",
        [p("FPLD", "1985-03-01", "2015-12-31"), p("GS", "2016-01-01", "2026-02-28")],
        date(1966, 9, 12), date(2026, 2, 28), date(2027, 12, 1),
    ),
])
def test_requisiti_e_finestre_2026(codice, periodi, nascita, maturazione, decorrenza):
    e = risultato(codice=codice, periodi=periodi, nascita=nascita)
    assert (e.diritto, e.data_maturazione, e.decorrenza) == (True, maturazione, decorrenza)


def test_nato_il_29_febbraio():
    e = risultato(
        "totalizzazione_vecchiaia",
        [p("FPLD", "1990-01-01", "2005-12-31"), p("GS", "2006-01-01", "2015-12-31")],
        nascita=date(1960, 2, 29),
    )
    assert (e.data_maturazione, e.decorrenza) == (date(2026, 2, 28), date(2027, 9, 1))


# Circolare INPS 28/2026, Allegato 2. Le date sono contate a mano dalla nascita.
@pytest.mark.parametrize("codice,nascita,maturazione,decorrenza", [
    ("cumulo_vecchiaia", date(1959, 12, 31), date(2026, 12, 31), date(2027, 1, 1)),  # ultimo giorno con 67 anni
    ("cumulo_vecchiaia", date(1960, 1, 10), date(2027, 2, 10), date(2027, 3, 1)),    # 67 anni e 1 mese
    ("cumulo_vecchiaia", date(1960, 12, 10), date(2028, 3, 10), date(2028, 4, 1)),   # 67 e 1 cadrebbe nel 2028: 67 e 3
    ("totalizzazione_vecchiaia", date(1961, 3, 10), date(2027, 4, 10), date(2028, 11, 1)),
    ("totalizzazione_vecchiaia", date(1962, 3, 10), date(2028, 6, 10), date(2030, 1, 1)),
])
def test_eta_2027_e_2028(codice, nascita, maturazione, decorrenza):
    periodi = [p("FPLD", "1990-01-01", "2005-12-31"), p("GS", "2006-01-01", "2015-12-31")]
    e = risultato(codice, periodi, nascita=nascita)
    assert (e.stato, e.data_maturazione, e.decorrenza) == ("diritto_maturabile", maturazione, decorrenza)
    assert "non ancora stabiliti" not in " ".join(e.note)


def test_dopo_il_2028_ultimi_requisiti_con_avviso():
    periodi = [p("FPLD", "1990-01-01", "2005-12-31"), p("GS", "2006-01-01", "2015-12-31")]
    e = risultato("cumulo_vecchiaia", periodi, nascita=date(1963, 1, 10))
    assert (e.stato, e.diritto, e.data_maturazione) == ("diritto_maturabile", True, date(2030, 4, 10))
    assert "31/12/2028 non ancora stabiliti" in " ".join(e.note)


@pytest.mark.parametrize("codice,sesso,mesi_2026", [
    ("cumulo_anticipata", "F", 41 * 12 + 10), ("cumulo_anticipata", "M", 42 * 12 + 10),
    ("totalizzazione_anzianita", "F", 41 * 12),
])
def test_contributi_a_cavallo_degli_anni(codice, sesso, mesi_2026):
    """Chi arriva a dicembre conserva il requisito; dopo serve un mese in più, tre nel 2028."""
    def con_fine(fine, mesi):
        primo = fine.year * 12 + fine.month - mesi
        inizio = date(primo // 12, primo % 12 + 1, 1)
        periodi = [PeriodoAssicurativo("FPLD", inizio, date(2009, 12, 31)),
                   PeriodoAssicurativo("GS", date(2010, 1, 1), fine)]
        c = caso(periodi, sesso=sesso, data_riferimento=fine)
        return next(e for e in valuta_cumulo(c, Normativa(), fine) if e.codice == codice)

    for fine, in_piu in ((date(2026, 12, 31), 0), (date(2027, 2, 28), 1), (date(2027, 12, 31), 1), (date(2028, 3, 31), 3)):
        giusto = con_fine(fine, mesi_2026 + in_piu)
        assert (giusto.stato, giusto.data_maturazione) == ("diritto_maturato", fine)
        assert giusto.mesi_richiesti == mesi_2026 + in_piu
        corto = con_fine(fine, mesi_2026 + in_piu - 1)
        assert (corto.stato, corto.mesi_richiesti) == ("requisito_contributivo_mancante", mesi_2026 + in_piu)


def test_nota_sui_35_anni_solo_con_lavoro_dipendente():
    periodi = [p("ART", "1983-01-01", "2010-12-31"), p("GS", "2011-01-01", "2025-12-31")]
    c = replace(caso(periodi), gestione="ART")
    e = next(x for x in valuta_cumulo(c, Normativa(), ELABORAZIONE) if x.codice == "cumulo_anticipata")
    assert e.diritto and "FPLD" not in " ".join(e.note)


def test_periodo_successivo_all_estratto_si_ferma():
    periodi = [p("FPLD", "2000-01-01", "2009-12-31"), p("GS", "2010-01-01", "2026-03-31")]
    e = risultato("cumulo_vecchiaia", periodi, data_riferimento=date(2026, 2, 28))
    assert e.stato == "da_verificare"
    assert "dopo la data dell'estratto" in " ".join(e.note)


@pytest.mark.parametrize("domanda,decorrenza", [
    (date(2027, 8, 31), date(2027, 9, 1)),
    (date(2027, 9, 1), date(2027, 10, 1)),
    (date(2028, 1, 17), date(2028, 2, 1)),
])
def test_domanda_tardiva_sposta_la_decorrenza(domanda, decorrenza):
    periodi = [p("FPLD", "1996-01-01", "2007-12-31"), p("GS", "2008-01-01", "2017-12-31")]
    e = valuta_cumulo(caso(periodi, nascita=date(1960, 2, 4)), Normativa(), domanda)
    totale = next(x for x in e if x.codice == "totalizzazione_vecchiaia")
    assert totale.decorrenza == decorrenza


@pytest.mark.parametrize("data_domanda,stato", [
    (date(2006, 3, 3), "escluso"),
    (date(2006, 3, 2), "da_verificare"),
    (None, "da_verificare"),
])
def test_ricongiunzione_accettata_usa_la_data_della_domanda(data_domanda, stato):
    periodi = [p("FPLD", "1988-01-01", "2015-12-31"), p("GS", "2016-01-01", "2020-12-31")]
    e = risultato(
        "totalizzazione_vecchiaia", periodi, ricongiunzione=True,
        domanda_ricongiunzione=data_domanda,
    )
    assert e.stato == stato


def test_35_anni_netti_esempio_inps():
    # Messaggio INPS 2053/2020, quesito 5: 42 anni e 10 mesi in tutto, 37 anni e 10 mesi al netto.
    periodi = [
        p("FPLD", "1984-01-01", "2015-12-31"),
        p("FPLD", "2016-01-01", "2020-12-31", "disoccupazione"),
        p("GS", "2021-01-01", "2026-10-31"),
    ]
    e = risultato("cumulo_anticipata", periodi, sesso="M", nascita=date(1964, 5, 10))
    assert (e.diritto, e.mesi_utili) == (True, 514)
    assert (e.data_maturazione, e.decorrenza) == (date(2026, 10, 31), date(2027, 2, 1))


def test_35_anni_netti_mancanti():
    # 384 + 96 + 34 = 514 mesi, ma senza la disoccupazione sono 418: ne servono 420.
    periodi = [
        p("FPLD", "1984-01-01", "2015-12-31"),
        p("FPLD", "2016-01-01", "2023-12-31", "disoccupazione"),
        p("GS", "2024-01-01", "2026-10-31"),
    ]
    e = risultato("cumulo_anticipata", periodi, sesso="M", nascita=date(1964, 5, 10))
    assert (e.diritto, e.stato) == (False, "requisito_35_anni_mancante")
    assert (e.mesi_utili, e.mesi_richiesti) == (418, 420)


def test_35_anni_netti_spostano_la_maturazione():
    # I 502 mesi totali si raggiungono a ottobre 2022, i 420 netti (240 + 180) solo a febbraio 2026.
    periodi = [
        p("FPLD", "1981-01-01", "2000-12-31"),
        p("FPLD", "2001-01-01", "2011-02-28", "disoccupazione"),
        p("GS", "2011-03-01", "2026-02-28"),
    ]
    e = risultato("cumulo_anticipata", periodi, nascita=date(1962, 5, 10))
    assert (e.data_maturazione, e.decorrenza) == (date(2026, 2, 28), date(2026, 6, 1))


def test_totalizzazione_anzianita_esclude_malattia_e_disoccupazione():
    periodi = [
        p("FPLD", "1985-01-01", "1989-12-31"),
        p("FPLD", "1990-01-01", "1992-12-31", "disoccupazione"),
        p("FPLD", "1993-01-01", "2024-12-31"),
        p("GS", "2025-01-01", "2025-12-31"),
    ]
    e = risultato("totalizzazione_anzianita", periodi)
    assert (e.diritto, e.mesi_utili) == (False, 456)


def test_anticipata_maschile_con_requisito_contributivo_insufficiente():
    periodi = [p("FPLD", "1984-02-01", "2014-12-31"), p("GS", "2015-01-01", "2026-09-30")]
    e = risultato("cumulo_anticipata", periodi, sesso="M")
    assert (e.diritto, e.mesi_utili, e.mesi_richiesti) == (False, 512, 514)


def test_mesi_sovrapposti_non_si_sommano_due_volte():
    periodi = [p("FPLD", "2006-04-01", "2026-03-31"), p("GS", "2006-04-01", "2026-03-31")]
    e = risultato("cumulo_vecchiaia", periodi)
    assert (e.mesi_utili, e.mesi_sovrapposti) == (240, 240)


def test_cumulo_vecchiaia_sotto_i_240_mesi_distinti():
    periodi = [p("FPLD", "2005-01-01", "2014-12-31"), p("GS", "2014-01-01", "2023-12-31")]
    e = risultato("cumulo_vecchiaia", periodi)
    assert (e.diritto, e.mesi_utili, e.mesi_sovrapposti) == (False, 228, 12)


def test_riepiloghi_incoerenti_o_non_riconosciuti_richiedono_verifica():
    periodi = [p("FPLD", "2000-01-01", "2019-12-31"), p("GS", "2020-01-01", "2024-12-31")]
    for voce in (
        "GS: 12 settimane (2024-2020)", "GS: 12 settimane (0000-2020)",
        "GS: 0 settimane", "GS: 999 settimane (2020-2020)",
        "annotazione privata di prova: 12 settimane",
    ):
        esito = risultato("cumulo_vecchiaia", periodi, altre=(voce,))
        assert (esito.diritto, esito.stato) == (None, "da_verificare")
        assert "ANNOTAZIONE PRIVATA" not in " ".join(esito.note).upper()
    valido = risultato("cumulo_vecchiaia", periodi, altre=("GS: 52 settimane (2020-2020)",))
    assert valido.diritto is True


def test_note_ambigue_non_confermano_la_gestione():
    periodi = [p("FPLD", "2000-01-01", "2019-12-31"), p("GS", "2020-01-01", "2024-12-31")]
    for nota in ("esclusa", "722 settimane - da verificare", "0 mesi (2013-2026) / ex CPDEL"):
        esito = risultato("cumulo_vecchiaia", periodi, altre=(f"Gestione Separata: {nota}",))
        assert (esito.diritto, esito.stato) == (None, "da_verificare")
        assert nota.upper() not in " ".join(esito.note).upper()


def test_una_sola_gestione_e_altre_gestioni_mancanti_si_fermano():
    uno = risultato("cumulo_vecchiaia", [p("FPLD", "2000-01-01", "2019-12-31")], altre=())
    assert (uno.diritto, uno.stato) == (None, "da_verificare")

    periodi = [p("FPLD", "2000-01-01", "2019-12-31")]
    mancanti = risultato("cumulo_vecchiaia", periodi, altre=("Gestione Separata: 100 settimane",))
    assert mancanti.stato == "da_verificare"
    assert "Aggiungere i periodi" in " ".join(mancanti.note)

    periodi.append(p("GS", "2020-01-01", "2024-12-31"))
    artigiani = risultato("cumulo_vecchiaia", periodi, altre=("GS", "Gestione artigiani"))
    assert artigiani.stato == "da_verificare"
    assert "Aggiungere i periodi" in " ".join(artigiani.note)


def test_gestione_non_supportata_e_pensione_diretta():
    non_supportata = risultato(
        "cumulo_vecchiaia",
        [p("FPLD", "2000-01-01", "2009-12-31"), p("CPDEL", "2010-01-01", "2019-12-31")],
        altre=("CPDEL",),
    )
    assert non_supportata.stato == "da_verificare"

    diretta = risultato(
        "cumulo_vecchiaia",
        [p("FPLD", "2000-01-01", "2009-12-31"), p("GS", "2010-01-01", "2019-12-31")],
        pensione=True,
    )
    assert diretta.stato == "escluso"


def test_ricongiunzione_mostra_solo_di_chiedere_il_costo():
    periodi = [p("FPLD", "2000-01-01", "2009-12-31"), p("GS", "2010-01-01", "2019-12-31")]
    esiti = valuta_cumulo(caso(periodi), Normativa(), ELABORAZIONE)
    e = next(x for x in esiti if x.codice == "ricongiunzione")
    assert e.stato == "costo_da_chiedere_all_ente"
    assert "chiedere" in " ".join(e.note)


def test_input_periodi_e_campi_facoltativi():
    caso_letto = caso_da_dizionario({
        "assistito": {
            "sesso": "F", "data_nascita": date(1960, 1, 1), "gestione": "FPLD",
            "data_riferimento": date(2026, 1, 31), "primo_contributo": date(2000, 1, 1),
            "settimane_totali": 1000, "altre_gestioni": ["GS"],
            "pensione_diretta": False, "ricongiunzione_accettata": False,
        },
        "periodi": [{"gestione": "FPLD", "dal": date(2000, 1, 1), "al": date(2009, 12, 31)}],
    })
    assert caso_letto.periodi[0].gestione == "FPLD"
    assert caso_letto.periodi[0].tipo == "lavoro"


def test_input_periodo_incompleto_dice_cosa_manca():
    with pytest.raises(ValueError, match="mancano: al"):
        caso_da_dizionario({
            "assistito": {
                "sesso": "F", "data_nascita": date(1960, 1, 1), "gestione": "FPLD",
                "data_riferimento": date(2026, 1, 31), "primo_contributo": date(2000, 1, 1),
                "settimane_totali": 1000,
            },
            "periodi": [{"gestione": "FPLD", "dal": date(2000, 1, 1)}],
        })


@pytest.mark.parametrize("dal,al", [
    (date(2000, 1, 2), date(2000, 12, 31)),
    (date(2000, 1, 1), date(2000, 12, 30)),
])
def test_periodi_devono_coprire_mesi_interi(dal, al):
    with pytest.raises(ValueError):
        PeriodoAssicurativo("FPLD", dal, al)


def test_simulazione_report_sintesi_e_anonimizzazione():
    periodi = [p("FPLD", "2006-04-01", "2015-03-31"), p("GS", "2015-04-01", "2026-03-31")]
    c = caso(periodi, data_riferimento=date(2026, 3, 31))
    r = simula(c, Ipotesi(data_elaborazione=ELABORAZIONE), Normativa())
    assert r.esiti_cumulo
    assert "CUMULO E TOTALIZZAZIONE (solo diritto, senza importi)" in resoconto_testo(r)
    assert "esiti_cumulo_totalizzazione" in sintesi(r)

    anonimo = anonimizza(r)
    testo_json = json.loads(resoconto_json(anonimo))
    e = next(x for x in testo_json["esiti_cumulo"] if x["codice"] == "cumulo_vecchiaia")
    assert e["data_maturazione"] == "2026-03"
    assert "2026-03-31" not in resoconto_testo(anonimo)


def test_senza_periodi_non_aggiunge_esiti_cumulo_al_json():
    c = caso([], altre=())
    r = simula(c, Ipotesi(data_elaborazione=ELABORAZIONE), Normativa())
    dati = json.loads(resoconto_json(r))
    assert r.esiti_cumulo == []
    assert "esiti_cumulo" not in dati
    assert "esiti_cumulo_totalizzazione" not in sintesi(r)


def test_altre_gestioni_senza_periodi_chiede_di_aggiungerli():
    r = simula(
        caso([], altre=("Gestione Separata",)),
        Ipotesi(data_elaborazione=ELABORAZIONE),
        Normativa(),
    )
    voce = next(v for v in r.verifiche if v.titolo == "Cumulo, totalizzazione, ricongiunzione")
    assert "aggiungere" in voce.testo.lower()
