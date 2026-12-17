"""Prove per la Gestione Separata e il computo (versione 0.3), con casi calcolati a mano."""

from dataclasses import replace
from datetime import date

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.contributivo import calcola_contributivo, fattore_capitalizzazione
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.simulazione import simula
from mariapensioni.sintesi import sintesi

ELABORAZIONE = Ipotesi(data_elaborazione=date(2026, 12, 17))


def esito(esiti, codice):
    return next(e for e in esiti if e.codice == codice)


def collaboratore(**modifiche) -> Caso:
    """Iscritto alla sola Gestione Separata dal 2010; ogni test cambia solo ciò che gli serve."""
    dati = dict(
        sesso="M",
        data_nascita=date(1962, 6, 1),
        gestione="GS",
        data_riferimento=date(2024, 12, 31),
        primo_contributo=date(2010, 1, 1),
        settimane_totali=780,
        retribuzione_annua_futura=0,
        settimane_annue_future=0,
        numero_figli=0,
        altre_gestioni=[],
        servizio_militare=True,
        retribuzioni=[AnnoRetributivo(anno=2024, imponibile=20000, aliquota=33)],
    )
    dati.update(modifiche)
    return Caso(**dati)


def dipendente_con_gs(**modifiche) -> Caso:
    """Dipendente dal 1990 (6 anni al 1995), poi 5 anni di Gestione Separata dal 2020."""
    dati = dict(
        sesso="M",
        data_nascita=date(1962, 6, 1),
        gestione="FPLD",
        data_riferimento=date(2024, 12, 31),
        primo_contributo=date(1990, 1, 1),
        settimane_totali=1300,
        settimane_al_1992=156,
        settimane_al_1995=312,
        settimane_gestione_separata=260,
        retribuzione_annua_futura=0,
        settimane_annue_future=0,
        numero_figli=0,
        altre_gestioni=["Gestione Separata"],
        servizio_militare=True,
        retribuzioni=[AnnoRetributivo(anno=a, imponibile=10000) for a in range(1990, 2020)]
        + [AnnoRetributivo(anno=a, imponibile=20000, aliquota=27, gestione="GS") for a in range(2020, 2025)],
    )
    dati.update(modifiche)
    return Caso(**dati)


# --- Gestione Separata --------------------------------------------------------------------


def test_montante_gestione_separata_con_aliquota_dell_estratto():
    # 2024: 20.000 € x 33% = 6.600 €; decorrenza 2026 a 64 anni: 6.600 x 1,040445.
    calcolo = calcola_contributivo(collaboratore(), date(2026, 6, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert calcolo.montante == pytest.approx(6600 * 1.040445)


def test_gestione_separata_senza_aliquota():
    caso = collaboratore(retribuzioni=[AnnoRetributivo(anno=2024, imponibile=20000)])
    with pytest.raises(ValueError, match="manca l'aliquota del 2024"):
        simula(caso, ELABORAZIONE)


def test_gestione_separata_aliquota_futura():
    # Lavoro futuro nel 2025 al 25% (professionista senza cassa): 30.000 x 25% = 7.500 €.
    caso = collaboratore(retribuzione_annua_futura=30000, settimane_annue_future=52, aliquota_futura=25)
    calcolo = calcola_contributivo(caso, date(2026, 1, 1), Normativa(), ELABORAZIONE, Avvisi())
    riga_2025 = next(x for x in calcolo.righe if x.anno == 2025)
    assert riga_2025.contributi == pytest.approx(7500)


def test_gestione_separata_senza_nota_sulla_cessazione():
    vecchiaia = esito(simula(collaboratore(), ELABORAZIONE).esiti, "vecchiaia")
    assert not any("cessazione" in n for n in vecchiaia.note)


def test_esempio_gestione_separata():
    risultato = simula(leggi_caso("esempi/gestione_separata.toml"), ELABORAZIONE)
    assert esito(risultato.esiti, "vecchiaia").importo_mensile > 0
    assert not risultato.esiti_computo  # contributivo puro: il computo non serve


# --- computo nella Gestione Separata --------------------------------------------------------


def test_computo_montante_a_mano():
    # Con il computo entrano tutti gli anni, ognuno con l'aliquota della sua gestione:
    # - 1995, FPLD: 10.000 x 33% x B[1995]/B[1995] = 3.300 €, capitalizzati dal 1996 al 2024;
    # - 2024, GS: 20.000 x 27% = 5.400 €, capitalizzati con il tasso 2024.
    n = Normativa()
    caso = replace(dipendente_con_gs(), computo_gs=True)
    calcolo = calcola_contributivo(caso, date(2026, 6, 1), n, ELABORAZIONE, Avvisi())
    righe = {(x.anno, x.gestione): x for x in calcolo.righe}
    assert righe[(1995, "FPLD")].contributi == pytest.approx(3300)
    assert righe[(1995, "FPLD")].fattore == pytest.approx(
        fattore_capitalizzazione(1996, 2026, n, ELABORAZIONE, set(), set())
    )
    assert righe[(2024, "GS")].contributi == pytest.approx(5400)
    assert righe[(2024, "GS")].fattore == pytest.approx(1.040445)


def test_senza_computo_la_gestione_separata_resta_fuori():
    calcolo = calcola_contributivo(dipendente_con_gs(), date(2026, 6, 1), Normativa(), ELABORAZIONE, Avvisi())
    assert all(x.gestione == "FPLD" for x in calcolo.righe)
    assert min(x.anno for x in calcolo.righe) == 1996  # sistema misto: quota C dal 1996


def test_computo_confronto_e_pensioni_a_64_e_71_anni():
    risultato = simula(dipendente_con_gs(), ELABORAZIONE)
    # Senza computo la pensione a 64 anni non è applicabile; con il computo sì.
    assert esito(risultato.esiti, "anticipata_contributiva").esito == "non applicabile"
    con_computo = esito(risultato.esiti_computo, "anticipata_contributiva")
    assert con_computo.esito != "non applicabile"
    # Con il computo contano anche le 260 settimane della Gestione Separata: 1.300 + 260.
    assert esito(risultato.esiti_computo, "vecchiaia").settimane_utili == 1560
    assert any(v.titolo == "Computo nella Gestione Separata" and v.testo.startswith("Possibile")
               for v in risultato.verifiche)
    assert "con_computo_gestione_separata" in sintesi(risultato)


def test_computo_non_possibile_con_18_anni_al_1995():
    risultato = simula(dipendente_con_gs(settimane_al_1995=1000, primo_contributo=date(1976, 1, 1)), ELABORAZIONE)
    assert not risultato.esiti_computo
    verifica = next(v for v in risultato.verifiche if v.titolo == "Computo nella Gestione Separata")
    assert "18 anni" in verifica.testo


def test_computo_senza_gestione_separata_non_si_propone():
    risultato = simula(dipendente_con_gs(settimane_gestione_separata=0), ELABORAZIONE)
    assert not risultato.esiti_computo
    assert not any(v.titolo == "Computo nella Gestione Separata" for v in risultato.verifiche)


def test_esempio_misto_con_computo():
    risultato = simula(leggi_caso("esempi/misto_con_computo.toml"), ELABORAZIONE)
    assert risultato.esiti_computo


def test_massimale_nel_computo_segnalato_da_verificare():
    # Con il computo il massimale si applica come per l'opzione, ma il resoconto avvisa
    # che nessuna fonte INPS lo dice in modo esplicito.
    from datetime import date
    from mariapensioni.avvisi import Avvisi
    from mariapensioni.contributivo import calcola_contributivo
    from mariapensioni.modelli import Ipotesi
    from mariapensioni.normativa import Normativa
    from tests.test_calcolo import caso_base
    caso = caso_base(primo_contributo=date(1990, 1, 1), computo_gs=True, retribuzione_annua_futura=200000)
    avvisi = Avvisi()
    calcola_contributivo(caso, date(2028, 1, 1), Normativa(), Ipotesi(data_elaborazione=date(2026, 12, 17)), avvisi)
    assert any("da verificare" in a and "Computo" in a for a in avvisi)
