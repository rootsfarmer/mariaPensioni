"""Prove del calcolo contributivo e della verifica del diritto, con casi calcolati a mano."""

from datetime import date

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.contributivo import calcola_contributivo, fattore_capitalizzazione
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.simulazione import simula

ELABORAZIONE = Ipotesi(data_elaborazione=date(2026, 12, 17))


def caso_base(**modifiche) -> Caso:
    """Lavoratore dipendente di prova; ogni test cambia solo ciò che gli serve."""
    dati = dict(
        sesso="M",
        data_nascita=date(1960, 5, 10),
        data_riferimento=date(2026, 11, 30),
        primo_contributo=date(1985, 1, 1),
        settimane_totali=1500,
        retribuzione_annua_futura=30000,
        numero_figli=0,
        altre_gestioni=[],
        servizio_militare=True,
    )
    dati.update(modifiche)
    return Caso(**dati)


def esito(risultato, codice):
    return next(e for e in risultato.esiti if e.codice == codice)


# --- capitalizzazione -------------------------------------------------------------------


def test_fattore_capitalizzazione():
    n = Normativa()
    ipotizzati, da_verificare = set(), set()
    # Contributi 2024, decorrenza 2026: solo il tasso 2024.
    assert fattore_capitalizzazione(2024, 2026, n, ELABORAZIONE, ipotizzati, da_verificare) == pytest.approx(1.040445)
    # Contributi 2023, decorrenza 2026: tassi 2023 e 2024.
    assert fattore_capitalizzazione(2023, 2026, n, ELABORAZIONE, ipotizzati, da_verificare) == pytest.approx(
        1.036622 * 1.040445
    )
    # Contributi dell'anno prima della decorrenza: nessuna rivalutazione.
    assert fattore_capitalizzazione(2025, 2026, n, ELABORAZIONE, ipotizzati, da_verificare) == 1.0
    assert not ipotizzati


def test_tasso_futuro_ipotizzato():
    n = Normativa()
    ipotizzati, da_verificare = set(), set()
    # 2026 non è ancora pubblicato: si usa il 3% delle ipotesi.
    fattore = fattore_capitalizzazione(2026, 2028, n, ELABORAZIONE, ipotizzati, da_verificare)
    assert fattore == pytest.approx(1.03)
    assert ipotizzati == {2026}


def test_importo_contributivo_a_mano():
    # Un solo anno di contributi: 2024, 20.000 € x 33% = 6.600 €.
    # Decorrenza 01/06/2026 a 64 anni e 0 mesi (nata il 01/06/1962).
    # Montante = 6.600 x 1,040445 = 6.866,937; coefficiente 2026 a 64 anni = 5,088%.
    # Pensione annua = 349,39 €; mensile = 26,88 €.
    caso = caso_base(
        sesso="F",
        data_nascita=date(1962, 6, 1),
        primo_contributo=date(2024, 1, 1),
        settimane_totali=52,
        retribuzioni=[AnnoRetributivo(anno=2024, imponibile=20000)],
        retribuzione_annua_futura=0,
        data_riferimento=date(2024, 12, 31),
    )
    calcolo = calcola_contributivo(caso, date(2026, 6, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert calcolo.montante == pytest.approx(6600 * 1.040445)
    assert calcolo.coefficiente == pytest.approx(5.088)
    assert calcolo.importo_mensile == pytest.approx(6600 * 1.040445 * 0.05088 / 13)


def test_retribuzione_futura_pro_rata():
    # Dal 01/12/2026 al 31/12/2026: 31 giorni su 365 di 36.500 € = 3.100 €.
    caso = caso_base(primo_contributo=date(2000, 1, 1), retribuzione_annua_futura=36500)
    from mariapensioni.contributivo import imponibili_per_anno

    anni = imponibili_per_anno(caso, date(2026, 12, 31))
    assert anni[2026][0] == pytest.approx(3100)


# --- requisiti e date -------------------------------------------------------------------


def test_vecchiaia_requisito_del_2027():
    # Nato il 10/05/1960: 67 anni il 10/05/2027, ma nel 2027 servono 67 anni e 1 mese.
    r = simula(caso_base(), ELABORAZIONE)
    v = esito(r, "vecchiaia")
    assert v.data_maturazione == date(2027, 6, 10)
    assert v.decorrenza == date(2027, 7, 1)
    assert v.requisito_eta == "67 anni e 1 mese"


def test_vecchiaia_compie_67_nel_2026():
    # Nato il 15/12/1959: 67 anni il 15/12/2026, regola del 2026 -> decorrenza 01/01/2027.
    r = simula(caso_base(data_nascita=date(1959, 12, 15)), ELABORAZIONE)
    v = esito(r, "vecchiaia")
    assert v.data_maturazione == date(2026, 12, 15)
    assert v.decorrenza == date(2027, 1, 1)


def test_vecchiaia_scivola_nel_2028():
    # Nato il 20/12/1960: con la regola 2027 (67a1m) maturerebbe il 20/01/2028,
    # ma nel 2028 servono 67 anni e 3 mesi -> 20/03/2028, decorrenza 01/04/2028.
    r = simula(caso_base(data_nascita=date(1960, 12, 20)), ELABORAZIONE)
    v = esito(r, "vecchiaia")
    assert v.data_maturazione == date(2028, 3, 20)
    assert v.decorrenza == date(2028, 4, 1)


def test_anticipata_con_finestra_di_tre_mesi():
    # Uomo con 2.227 settimane al 30/11/2026 (42 anni e 10 mesi, regola 2026):
    # matura al 30/11/2026, finestra fino al 28/02/2027, decorrenza 01/03/2027.
    r = simula(caso_base(settimane_totali=2227), ELABORAZIONE)
    a = esito(r, "anticipata")
    assert a.data_maturazione == date(2026, 11, 30)
    assert a.decorrenza == date(2027, 3, 1)


def test_anticipata_esclude_la_naspi():
    # 2.227 settimane, ma 30 sono NASpI: per l'anticipata ne restano 2.197; servono più mesi.
    r = simula(
        caso_base(settimane_totali=2227, settimane_figurative=30, settimane_figurative_disoccupazione=30),
        ELABORAZIONE,
    )
    assert esito(r, "anticipata").data_maturazione > date(2027, 1, 1)


def test_cessazione_senza_contributi_sufficienti():
    # Smette di lavorare subito con 900 settimane: niente vecchiaia (servono 1.040).
    r = simula(caso_base(settimane_totali=900, data_cessazione=date(2026, 11, 30)), ELABORAZIONE)
    assert esito(r, "vecchiaia").esito == "non maturabile"


def test_prestazioni_contributive_solo_dopo_il_1995():
    r = simula(caso_base(), ELABORAZIONE)
    assert esito(r, "anticipata_contributiva").esito == "non applicabile"
    assert esito(r, "vecchiaia").importo_mensile is None  # calcolo misto dalla versione 0.2


def test_soglia_ridotta_per_le_madri():
    from mariapensioni.diritto import moltiplicatore_soglia

    periodo = Normativa().prestazioni["anticipata_contributiva"].periodi[0]
    assert moltiplicatore_soglia(caso_base(sesso="F", numero_figli=0), periodo) == 3.0
    assert moltiplicatore_soglia(caso_base(sesso="F", numero_figli=1), periodo) == 2.8
    assert moltiplicatore_soglia(caso_base(sesso="F", numero_figli=3), periodo) == 2.6
    assert moltiplicatore_soglia(caso_base(sesso="M", numero_figli=3), periodo) == 3.0


def test_anticipata_contributiva_slitta_se_importo_basso():
    # Contributiva pura con retribuzioni basse: a 64 anni l'importo non arriva a 3 volte
    # l'assegno sociale, quindi la maturazione deve slittare (o non arrivare).
    caso = caso_base(
        data_nascita=date(1962, 6, 1),
        primo_contributo=date(2000, 1, 1),
        settimane_totali=1400,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=15000) for a in range(2000, 2027)],
        retribuzione_annua_futura=15000,
    )
    a = esito(simula(caso, ELABORAZIONE), "anticipata_contributiva")
    assert a.soglia_importo is not None
    if a.data_maturazione is not None:
        assert a.importo_mensile >= a.soglia_importo
        assert any("slitta" in n for n in a.note)
    else:
        assert a.esito == "non maturabile"


# --- verifiche --------------------------------------------------------------------------


def titoli_verifiche(risultato):
    return [v.titolo for v in risultato.verifiche]


def test_domanda_figli_solo_alle_donne_senza_dato():
    assert "Figli" in titoli_verifiche(simula(caso_base(sesso="F", numero_figli=None), ELABORAZIONE))
    assert "Figli" not in titoli_verifiche(simula(caso_base(sesso="F", numero_figli=0), ELABORAZIONE))
    assert "Figli" not in titoli_verifiche(simula(caso_base(sesso="M", numero_figli=None), ELABORAZIONE))


def test_maternita_con_date_dei_figli():
    caso = caso_base(sesso="F", numero_figli=1, date_nascita_figli=[date(1990, 3, 1)])
    assert "Maternità fuori dal rapporto di lavoro" in titoli_verifiche(simula(caso, ELABORAZIONE))


def test_servizio_militare_solo_se_serve():
    assert "Servizio militare" in titoli_verifiche(simula(caso_base(servizio_militare=None), ELABORAZIONE))
    assert "Servizio militare" not in titoli_verifiche(simula(caso_base(servizio_militare=True), ELABORAZIONE))


def test_altre_gestioni_cumulo_e_totalizzazione():
    r = simula(caso_base(altre_gestioni=["Gestione Separata"]), ELABORAZIONE)
    assert "Cumulo, totalizzazione, ricongiunzione" in titoli_verifiche(r)
    r = simula(caso_base(altre_gestioni=None), ELABORAZIONE)
    assert "Contributi in altre gestioni" in titoli_verifiche(r)
