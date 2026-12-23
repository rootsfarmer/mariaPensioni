"""Prove per le casse pubbliche CPDEL, CPS, CPI e CPUG, con dati INVENTATI e conti fatti a mano."""

from datetime import date
from pathlib import Path

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.pubblici import quote_pubbliche
from mariapensioni.retributivo import calcola_quote
from mariapensioni.simulazione import simula

ELABORAZIONE = Ipotesi(data_elaborazione=date(2026, 3, 1))


def ente_locale(**modifiche) -> Caso:
    """Dipendente CPDEL di prova: 9 anni al 1992, 11 al 1994, 12 al 1995; ultima retribuzione 40.000.

    Ha 2.227 settimane = 42 anni e 10 mesi: l'anticipata matura subito (28/02/2026).
    Retribuzione 2025 di 36.000 (coefficiente 1 nel 2026): la media della quota B è 36.000.
    """
    dati = dict(
        sesso="M",
        data_nascita=date(1960, 5, 10),
        gestione="CPDEL",
        data_riferimento=date(2026, 2, 28),
        primo_contributo=date(1983, 1, 1),
        settimane_totali=2227,
        settimane_al_1992=468,  # 9 anni = 108 mesi
        settimane_al_1994=572,  # 11 anni = 132 mesi
        settimane_al_1995=624,  # 12 anni = 144 mesi
        ultima_retribuzione_annua=40000.0,
        numero_figli=0,
        altre_gestioni=[],
        servizio_militare=True,
        retribuzioni=[AnnoRetributivo(anno=2025, imponibile=36000)],
    )
    dati.update(modifiche)
    return Caso(**dati)


def esito(caso: Caso, codice: str, ipotesi: Ipotesi = ELABORAZIONE):
    """Risultato di una prestazione e avvisi del calcolo."""
    r = simula(caso, ipotesi)
    return next(e for e in r.esiti if e.codice == codice), r


def parte_retributiva(e) -> float:
    """Importo mensile senza la quota C (contributiva): è la parte che si calcola a mano."""
    return e.importo_mensile - e.calcolo.importo_mensile


def test_vecchiaia_vecchio_importo():
    # Vecchiaia a 67 anni (10/05/2026), decorrenza 01/06/2026: nessuna riduzione.
    # Quota A: 9 anni, tabella 965/1965 = 30,819% x 40.000 = 12.327,60.
    # Quota B: (32,865 - 30,819) + 2% = 4,046%, ma il tetto (L. 335/1995 art. 2 c. 19) è la tabella a 12 anni:
    # 33,955 - 30,819 = 3,136% x 36.000 = 1.128,96.
    # Totale 13.456,56 l'anno = 1.035,12 al mese (13 mensilità).
    e, _ = esito(ente_locale(data_nascita=date(1959, 5, 10)), "vecchiaia")
    assert e.decorrenza == date(2026, 6, 1)
    assert [q.importo_annuo for q in e.quote_retributive] == [pytest.approx(12327.6), pytest.approx(1128.96)]
    assert parte_retributiva(e) == pytest.approx(13456.56 / 13)


def test_anticipata_con_riduzione():
    # Stesso caso, anticipata (28/02/2026), meno di 15 anni al 1995: vale il minore dei due.
    # Nuovo (allegato II, 2,5% l'anno): A = 22,5% x 40.000 = 9.000; B = (27,5 - 22,5 + 2) = 7% x 36.000 = 2.520.
    # Nuovo = 11.520 l'anno = 886,15 al mese; vecchio 1.035,12; riduzione 148,97.
    e, _ = esito(ente_locale(), "anticipata")
    assert parte_retributiva(e) == pytest.approx(11520 / 13)
    nota = next(n for n in e.note if n.startswith("L. 213/2023"))
    assert "vecchio importo 1.035,12 €, nuovo importo 886,15 €, riduzione 148,97 €" in nota


def test_sanitario_con_posticipo():
    # Riduzione annua 13.456,56 - 11.520 = 1.936,56; per i sanitari cala di 1/36 per mese di posticipo.
    def importo(mesi):
        return parte_retributiva(esito(ente_locale(sanitario=True, mesi_posticipo_sanitario=mesi), "anticipata")[0])

    assert importo(0) == pytest.approx(11520 / 13)  # nessun posticipo: riduzione intera
    # 1 mese: riduzione 1.936,56 x 35/36 = 1.882,7667 -> 13.456,56 - 1.882,7667 = 11.573,7933 l'anno.
    assert importo(1) == pytest.approx(11573.7933 / 13)
    # 18 mesi: metà riduzione = 968,28 -> 12.488,28 l'anno.
    assert importo(18) == pytest.approx(12488.28 / 13)
    # 36 mesi (e oltre): riduzione annullata, resta il vecchio importo 13.456,56.
    assert importo(36) == pytest.approx(13456.56 / 13)
    assert importo(50) == pytest.approx(13456.56 / 13)


def test_finestre_2026_2027_2028():
    # La finestra viene da dati/pubblici.toml, per anno di maturazione (la maturazione è la data dell'estratto).
    # 2026: 2.227 settimane (42a10m) il 28/02/2026 + 5 mesi = 28/07/2026 -> decorrenza 01/08/2026.
    # 2027: 2.231 (42a11m) il 15/03/2027 + 7 mesi = 15/10/2027 -> 01/11/2027.
    # 2028: 2.240 (43a1m) il 15/03/2028 + 9 mesi = 15/12/2028 -> 01/01/2029.
    casi = [
        (2026, date(2026, 2, 28), 2227, date(2026, 3, 1), 5, date(2026, 8, 1)),
        (2027, date(2027, 3, 15), 2231, date(2027, 3, 20), 7, date(2027, 11, 1)),
        (2028, date(2028, 3, 15), 2240, date(2028, 3, 20), 9, date(2029, 1, 1)),
    ]
    for anno, riferimento, settimane, elaborazione, mesi, decorrenza in casi:
        caso = ente_locale(data_riferimento=riferimento, settimane_totali=settimane)
        e, _ = esito(caso, "anticipata", Ipotesi(data_elaborazione=elaborazione))
        assert e.data_maturazione == riferimento
        assert e.decorrenza == decorrenza
        assert f"Finestra di {mesi} mesi per la maturazione nel {anno}." in e.note
    n = Normativa()
    assert [n.finestra_anticipata(a) for a in (2023, 2024, 2025, 2029)] == [3, 3, 4, 9]


def test_requisiti_entro_2023_nessuna_riduzione():
    # Requisiti il 01/12/2023 (finestra 3 mesi dalla prima riga): si applica il vecchio importo, senza riduzione.
    # Retribuzione del 2022 = 36.000 x 1,1105 (coefficiente quota B, decorrenza 2026) = 39.978 di media.
    # Quota B = 3,136% x 39.978 = 1.253,71; quota A = 12.327,60; totale 13.581,31 l'anno = 1.044,72 al mese.
    caso = ente_locale(data_riferimento=date(2023, 12, 1), retribuzioni=[AnnoRetributivo(anno=2022, imponibile=36000)])
    e, _ = esito(caso, "anticipata", Ipotesi(data_elaborazione=date(2023, 12, 5)))
    assert e.decorrenza == date(2024, 4, 1)
    assert parte_retributiva(e) == pytest.approx(13581.31008 / 13)
    assert any("riduzione 0,00 € (non si applica: requisiti entro il 31/12/2023)" in n for n in e.note)


def test_almeno_15_anni_al_1995():
    # 12 anni al 1992, 14 al 1994, 15 (180 mesi) al 1995: nessuna riduzione.
    # A = 33,955% x 40.000 = 13.582; B = 4,318%, ma il tetto è 37,5 - 33,955 = 3,545% x 36.000 = 1.276,20;
    # totale 14.858,20 = 1.142,94 al mese.
    caso = ente_locale(settimane_al_1992=624, settimane_al_1994=728, settimane_al_1995=780)
    e, _ = esito(caso, "anticipata")
    assert parte_retributiva(e) == pytest.approx(14858.2 / 13)
    assert any("riduzione 0,00 € (non si applica: almeno 15 anni" in n for n in e.note)


def test_mesi_per_difetto():
    # 625 settimane x 12 / 52 = 144,23: contano 144 mesi, come 624 settimane (A = 13.582).
    quote = calcola_quote(ente_locale(settimane_al_1992=625, settimane_al_1994=728, settimane_al_1995=780),
                          date(2026, 8, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert quote[0].importo_annuo == pytest.approx(13582.0)


def test_dati_mancanti_niente_importo_e_avviso():
    # Senza ultima retribuzione (o senza settimane al 1994): nessun importo, un avviso, nessun errore.
    for campo in ("ultima_retribuzione_annua", "settimane_al_1994"):
        e, r = esito(ente_locale(**{campo: None}), "anticipata")
        assert e.importo_mensile is None
        assert any("Quote retributive non calcolate: indicare nel caso settimane_al_1994 e ultima_retribuzione_annua" in a
                   for a in r.avvisi)


def test_riga_della_tabella_mancante(tmp_path):
    # Tabella 965/1965 senza la riga dei 9 anni (DA VERIFICARE): il servizio al 1992 cade li' -> nessuna stima.
    for tabella in (Path(__file__).parent.parent / "src/mariapensioni/dati").glob("*.toml"):
        nome, testo = tabella.name, tabella.read_text(encoding="utf-8")
        if nome == "pubblici.toml":
            testo = testo.replace("9 = 30.819\n", "", 1)
        (tmp_path / nome).write_text(testo, encoding="utf-8")
    r = simula(ente_locale(), ELABORAZIONE, Normativa(tmp_path))
    e = next(x for x in r.esiti if x.codice == "anticipata")
    assert e.importo_mensile is None
    assert any("manca la riga dell'anno 9" in a for a in r.avvisi)


def test_cpug_oltre_25_anni():
    # CPUG (Tabella A L. 16/1986), 26 anni al 1992, 27 al 1994, 28 al 1995 (retributivo), 30 al 2011 (360 mesi).
    # A = 57,627% x 40.000 = 23.050,80. B = (60,253 - 57,627) + 2% x (360 - 324)/12 = 2,626 + 6 = 8,626% x 36.000 = 3.105,36.
    # Con la 965/1965 (CPDEL) dal 26° anno i valori sono diversi: A = 57,3% -> 22.920; B = (59,7 - 57,3 + 6)% -> 3.024.
    dati = dict(settimane_al_1992=1352, settimane_al_1994=1404, settimane_al_1995=1456, settimane_al_2011=1560)
    for gestione, quota_a, quota_b in (("CPUG", 23050.8, 3105.36), ("CPDEL", 22920.0, 3024.0)):
        quote = calcola_quote(ente_locale(gestione=gestione, **dati), date(2026, 8, 1), Normativa(),
                              ELABORAZIONE, Avvisi())
        assert [q.importo_annuo for q in quote] == [pytest.approx(quota_a), pytest.approx(quota_b)]


def test_aliquote_come_nel_prospetto_inps():
    # Percentuali di un prospetto INPS della Cassa Sanitari (sistema misto); basi di 100.000 inventate.
    # 11 anni e 8 mesi al 1992 = 33,586; 14 anni e 8 mesi al 1995 = 37,086, cioè il tetto; quota B 3,500.
    # Senza tetto sarebbe 35,874 (13 anni e 8 mesi) + 2 = 37,874. Scarto ammesso: un millesimo e mezzo.
    a, b = quote_pubbliche(140, 164, 176, 100000, 100000, Normativa().aliquote_pubbliche("CPS"))
    assert a.aliquota == pytest.approx(33.586, abs=0.0015)
    assert b.aliquota == pytest.approx(3.5, abs=0.0015)


def test_avvisi_sempre_presenti():
    _, r = esito(ente_locale(), "vecchiaia")
    for frase in ("coefficienti di rivalutazione da verificare per le casse pubbliche",
                  "2 per cento dopo il 1995 con la L. 213/2023 da verificare",
                  "aliquote dei mesi ricavate dalla curva"):
        assert any(frase in a for a in r.avvisi)


def test_opzione_computo_e_tetto_da_verificare():
    # Retribuzione 80.000 sopra il tetto (56.224): avviso. Contributi in Gestione Separata: computo da verificare.
    caso = ente_locale(ultima_retribuzione_annua=80000.0, settimane_gestione_separata=10)
    e, r = esito(caso, "anticipata")
    assert any("oltre il tetto pensionabile" in a and "da verificare" in a for a in r.avvisi)
    assert any(v.titolo == "Computo nella Gestione Separata" and "da verificare" in v.testo for v in r.verifiche)
    assert r.esiti_computo == []
    assert any("opzione contributiva non calcolato" in n and "da verificare" in n for n in e.note)


def test_esempio_5_circolare_inpdap_1_1994():
    # Esempio ufficiale in lire: (retribuzione rivalutata, mesi). Su 72 mesi se ne escludono al massimo 18.
    from mariapensioni.retributivo import _esclusioni_b

    esempio = [(48200000, 12), (46807698, 12), (46731264, 1), (46037030, 5), (46725000, 5), (45390000, 1),
               (46507980, 11), (46869101, 1), (29136975, 3), (28128388, 9), (27838033, 4), (27269910, 8)]
    righe = {i: (valore * mesi * 52 / 12, mesi * 52 / 12) for i, (valore, mesi) in enumerate(esempio)}
    escluso, settimane = _esclusioni_b(righe, pubblica=True)
    assert settimane * 12 / 52 == pytest.approx(18)
    media = (sum(v for v, _ in righe.values()) - escluso) / (sum(s for _, s in righe.values()) - settimane)
    assert media == pytest.approx(44931051, abs=1)


def test_valore_uguale_alla_soglia_non_escluso():
    # Media (4 × 100 + 75) / 5 = 95, soglia 76: 75 si esclude. Con 4 × 105 + 80 la soglia è 80: 80 resta.
    from mariapensioni.retributivo import _esclusioni_b

    assert _esclusioni_b({a: (v * 52, 52) for a, v in enumerate([100, 100, 100, 100, 75])}, True)[1] == 52
    assert _esclusioni_b({a: (v * 52, 52) for a, v in enumerate([105, 105, 105, 105, 80])}, True) == (0, 0)


@pytest.mark.parametrize("al_1992,media,avviso", [(468, 32675, True), (780, 27282.5, False)])
def test_retribuzioni_basse_solo_con_meno_di_15_anni(al_1992, media, avviso):
    # Rivalutate: 11.105 (2022), 31.296 (2023), 30.729 (2024), 36.000 (2025). Media 27.282,50, soglia 21.826.
    # Con meno di 15 anni al 1992 esce il 2022: 12 mesi su 48, cioè il 25%. Restano 98.025 / 3 = 32.675.
    caso = ente_locale(settimane_al_1992=al_1992, settimane_al_1994=al_1992 + 104, settimane_al_1995=al_1992 + 130,
                       retribuzioni=[AnnoRetributivo(anno=a, imponibile=v) for a, v in
                                     [(2022, 10000), (2023, 30000), (2024, 30000), (2025, 36000)]])
    avvisi = Avvisi()
    quota = calcola_quote(caso, date(2026, 6, 1), Normativa(), ELABORAZIONE, avvisi)[1]
    assert quota.retribuzione_media == pytest.approx(media)
    note = [a for a in avvisi if "12 mesi esclusi" in a and "dedotta" in a]
    assert bool(note) is avviso


def test_retribuzioni_basse_e_riduzione_legge_213():
    # Stesse retribuzioni della prova precedente: media B 32.675 (senza esclusione sarebbe 27.282,50).
    # Vecchio = 12.327,60 + 3,136% x 32.675 = 13.352,29. Nuovo = 9.000 + 7% x 32.675 = 11.287,25.
    # Si paga il minore. Senza esclusione il nuovo sarebbe 10.909,78.
    e, _ = esito(ente_locale(retribuzioni=[AnnoRetributivo(anno=a, imponibile=v) for a, v in
                                          [(2022, 10000), (2023, 30000), (2024, 30000), (2025, 36000)]]), "anticipata")
    assert parte_retributiva(e) == pytest.approx(11287.25 / 13)
    nota = next(n for n in e.note if n.startswith("L. 213/2023"))
    assert "vecchio importo 1.027,10 €, nuovo importo 868,25 €, riduzione 158,85 €" in nota
