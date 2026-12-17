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
    from mariapensioni.contributivo import anni_di_lavoro

    anni = {a.anno: a for a in anni_di_lavoro(caso, date(2026, 12, 31))}
    assert anni[2026].imponibile == pytest.approx(3100)
    assert anni[2026].stimato


# --- quote retributive A e B (sistema misto) ----------------------------------------------


def test_quote_a_e_b():
    # 20.000 € l'anno dal 2016 al 2025; 800 settimane al 1992, 900 al 1995; decorrenza 2026.
    # Quota A: media degli ultimi 5 anni con i coefficienti A (2021-2025):
    #   20.000 x (1,1646 + 1,0773 + 1,0221 + 1,0140 + 1) / 5 = 21.112 € l'anno;
    #   21.112 x 800/52 anni x 2% = 6.496,00 € l'anno.
    # Quota B: media degli ultimi 10 anni con i coefficienti B (2016-2025), somma 11,8027:
    #   20.000 x 11,8027 / 10 = 23.605,40 €; x 100/52 anni x 2% = 907,90 € l'anno.
    from mariapensioni.retributivo import calcola_quote

    caso = caso_base(
        primo_contributo=date(1977, 1, 1),
        settimane_totali=2000,
        settimane_al_1992=800,
        settimane_al_1995=900,
        data_riferimento=date(2025, 12, 31),
        retribuzione_annua_futura=0,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=20000) for a in range(2016, 2026)],
    )
    assert caso.sistema == "misto"
    a, b = calcola_quote(caso, date(2026, 6, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert a.retribuzione_media == pytest.approx(21112)
    assert a.importo_annuo == pytest.approx(21112 * 800 / 52 * 0.02)
    assert b.retribuzione_media == pytest.approx(23605.4)
    assert b.importo_annuo == pytest.approx(23605.4 * 100 / 52 * 0.02)


def test_rendimento_sopra_il_tetto():
    # Quota A, 70.000 €, tetto 56.224 €: 56.224 x 2% + 13.776 x 1,5% = 1.331,12 € per anno.
    n = Normativa()
    assert n.rendimento_annuo("A", 70000, 56224) == pytest.approx(1124.48 + 206.64)
    # Quota B, 120.000 €: 2% fino a 56.224; 1,6% fino a 74.777,92; 1,35% fino a 93.331,84;
    # 1,1% fino a 106.825,60; 0,9% oltre.
    atteso = (56224 * 0.02 + (74777.92 - 56224) * 0.016 + (93331.84 - 74777.92) * 0.0135
              + (106825.6 - 93331.84) * 0.011 + (120000 - 106825.6) * 0.009)
    assert n.rendimento_annuo("B", 120000, 56224) == pytest.approx(atteso)
    # Sotto il tetto: sempre il 2%.
    assert n.rendimento_annuo("A", 30000, 56224) == pytest.approx(600)


def test_benefici_madri():
    # Donna contributiva con 2 figli: il resoconto mostra le due alternative.
    caso = caso_base(
        sesso="F",
        data_nascita=date(1960, 3, 1),
        primo_contributo=date(1996, 1, 1),
        settimane_totali=1500,
        numero_figli=2,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=30000) for a in range(1996, 2027)],
    )
    v = esito(simula(caso, ELABORAZIONE), "vecchiaia")
    note = " ".join(v.note)
    assert "coefficiente dell'età +1 anno" in note
    assert "anticipo dell'età di 8 mesi" in note


def test_integrazione_al_minimo():
    # Misto con retribuzioni basse: pensione sotto il minimo -> nota sull'integrazione.
    caso = caso_base(
        primo_contributo=date(1990, 1, 1),
        settimane_totali=1100,
        settimane_al_1992=156,
        settimane_al_1995=312,
        retribuzione_annua_futura=6000,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=6000) for a in range(1990, 2027)],
    )
    v = esito(simula(caso, ELABORAZIONE), "vecchiaia")
    assert v.importo_mensile < 611.85
    assert v.importo_integrato is not None
    assert any("trattamento minimo" in n for n in v.note)


def test_nota_cassazione_anche_se_non_maturabile():
    # 2.300 settimane in tutto ma 900 di malattia e nessun contributo futuro: per l'INPS
    # (35 anni effettivi) l'anticipata non matura mai; senza il vincolo i requisiti ci sono già.
    caso = caso_base(
        settimane_totali=2300,
        settimane_figurative=900,
        settimane_figurative_malattia=900,
        settimane_annue_future=0,
        retribuzione_annua_futura=0,
    )
    a = esito(simula(caso, ELABORAZIONE), "anticipata")
    assert a.esito == "non maturabile"
    nota = next(n for n in a.note if "35 anni effettivi" in n)
    # requisiti già presenti all'estratto (30/11/2026) + finestra di 3 mesi -> 01/03/2027
    assert "il 30/11/2026, decorrenza 01/03/2027" in nota


def test_anticipo_madri_con_requisito_dell_anno_giusto():
    # Nata il 01/10/1960, contributiva, 3 figli: anticipo di 12 mesi sui 67 anni e 3 mesi.
    # Senza anticipo matura il 01/01/2028 (67a3m); con l'anticipo l'età ridotta va confrontata
    # con il requisito del 2027 (67a1m - 12 mesi = 66a1m): il 01/11/2026, decorrenza 01/12/2026,
    # ma non prima del mese dopo l'elaborazione (01/01/2027).
    caso = caso_base(
        sesso="F",
        data_nascita=date(1960, 10, 1),
        primo_contributo=date(1996, 1, 1),
        settimane_totali=1500,
        numero_figli=3,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=30000) for a in range(1996, 2027)],
    )
    v = esito(simula(caso, ELABORAZIONE), "vecchiaia")
    nota = next(n for n in v.note if "anticipo dell'età di 12 mesi" in n)
    assert "decorrenza 01/01/2027" in nota


def test_misto_confronto_con_opzione():
    # Nel sistema misto il resoconto riporta anche l'importo con l'opzione contributiva.
    from mariapensioni.input_caso import leggi_caso
    from pathlib import Path

    caso = leggi_caso(Path(__file__).parent.parent / "esempi" / "sistema_misto.toml")
    v = esito(simula(caso, ELABORAZIONE), "vecchiaia")
    assert v.quote_retributive is not None
    assert v.importo_mensile > 0 and v.importo_opzione > 0
    assert any("opzione contributiva" in n for n in v.note)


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


def test_anticipata_conta_la_naspi():
    # 2.227 settimane di cui 30 di NASpI: per i 42 anni e 10 mesi contano tutte, come negli
    # ECOCERT dell'INPS; i 35 anni effettivi ci sono comunque. Stessa data senza NASpI.
    r = simula(
        caso_base(settimane_totali=2227, settimane_figurative=30, settimane_figurative_disoccupazione=30),
        ELABORAZIONE,
    )
    assert esito(r, "anticipata").data_maturazione == date(2026, 11, 30)


def test_anticipata_naspi_fuori_dai_35_anni_effettivi():
    # Se la NASpI serve a raggiungere i 35 anni effettivi, la data si sposta.
    r = simula(
        caso_base(settimane_totali=2227, settimane_figurative=600, settimane_figurative_disoccupazione=600),
        ELABORAZIONE,
    )
    assert esito(r, "anticipata").data_maturazione > date(2026, 11, 30)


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


def test_massimale_contributivo_sulle_retribuzioni_future():
    # Contributivo puro (primo contributo 2000) che guadagna 200.000 € l'anno: negli anni
    # interi conta solo il massimale (122.295 € nel 2026, circ. INPS 6/2026); il massimale
    # è annuo, quindi negli anni lavorati solo in parte il taglio può non scattare.
    from mariapensioni.avvisi import Avvisi
    from mariapensioni.contributivo import calcola_contributivo
    from mariapensioni.normativa import Normativa
    caso = caso_base(primo_contributo=date(2000, 1, 1), data_riferimento=date(2025, 12, 31),
                     settimane_totali=1400, retribuzione_annua_futura=200000)
    avvisi = Avvisi()
    calcolo = calcola_contributivo(caso, date(2028, 1, 1), Normativa(), ELABORAZIONE, avvisi)
    riga_2026 = next(r for r in calcolo.righe if r.anno == 2026)
    assert riga_2026.imponibile == pytest.approx(122295)
    assert any("massimale contributivo" in a for a in avvisi)


def test_massimale_anno_con_estratto_e_ipotesi():
    # Estratto al 30/06/2026 con 100.000 € già nel 2026 e 200.000 € l'anno ipotizzati:
    # nel 2026 il totale si ferma al massimale (122.295 €), non 100.000 + 100.000.
    from mariapensioni.contributivo import anni_di_lavoro
    caso = caso_base(
        primo_contributo=date(2000, 1, 1), data_riferimento=date(2026, 6, 30),
        retribuzione_annua_futura=200000,
        retribuzioni=[AnnoRetributivo(anno=2026, imponibile=100000, settimane=26)],
    )
    anni = anni_di_lavoro(caso, date(2026, 12, 31), massimale=lambda anno: 122295)
    assert sum(a.imponibile for a in anni if a.anno == 2026) == pytest.approx(122295)


def test_massimale_anno_parziale_per_cessazione():
    # Cessa il 30/06/2027 con 200.000 € l'anno: nel 2027 lavora mezzo anno e
    # guadagna circa 99.000 €, sotto il massimale: nessun taglio.
    from mariapensioni.contributivo import anni_di_lavoro
    caso = caso_base(primo_contributo=date(2000, 1, 1), data_cessazione=date(2027, 6, 30),
                     retribuzione_annua_futura=200000)
    anni = anni_di_lavoro(caso, date(2027, 12, 31), massimale=lambda anno: 122295)
    assert sum(a.imponibile for a in anni if a.anno == 2027) == pytest.approx(200000 * 181 / 365)
