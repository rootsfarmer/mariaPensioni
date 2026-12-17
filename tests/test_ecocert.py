"""Prove della lettura dell'ECOCERT, con un testo INVENTATO.

Nel repository non va mai un ECOCERT vero (neppure in PDF): il testo qui sotto imita
solo la struttura del riepilogo, con numeri di fantasia.
"""

from datetime import date

import pytest

from mariapensioni.ecocert import applica_ecocert, riepilogo_da_testo

# Come lo estrae pypdf: i numeri sulla stessa riga della voce.
RIEPILOGO_INVENTATO = """
COMUNICAZIONE ESTRATTO CONTO CERTIFICATIVO
Contributi settimanali utili per il raggiungimento del requisito contributivo previsto per la pensione anticipata a carico del fondo pensione
dei lavoratori dipendenti.
Tipo Contribuzione Per requisito contributivo
collegato all'età
Lavoro dipendente o assimilato (esclusi i contributi agricoli) 1.500 1.500
Figurativi non agricoli (per eventi diversi da disoccupazione e malattia) 52 52
Disoccupazione 80
Malattia (1)
Gestione Separata
Totale contributi dal 01-01-1985 al 31-12-2025 1.552 1.632
I contributi, in alternativa all'età, sono valutati considerando tutta la contribuzione
"""


def test_legge_e_controlla_il_riepilogo():
    [r] = riepilogo_da_testo(RIEPILOGO_INVENTATO)
    assert (r.gestione, r.prestazione) == ("FPLD", "anticipata")
    assert (r.dal, r.al) == (date(1985, 1, 1), date(2025, 12, 31))
    assert r.voci["Disoccupazione"] == (0, 80)  # un solo numero: vale senza l'età
    assert (r.totale_collegato, r.totale_alternativa) == (1552, 1632)


def test_numeri_su_righe_separate():
    # Come lo estraggono altri lettori PDF: ogni numero su una riga a sé.
    testo = RIEPILOGO_INVENTATO.replace(" 1.500 1.500", "\n1.500\n1.500").replace(
        " 1.552 1.632", "\n1.552\n1.632"
    )
    [r] = riepilogo_da_testo(testo)
    assert r.voci["Lavoro dipendente o assimilato"] == (1500, 1500)
    assert r.totale_alternativa == 1632


def test_somma_sbagliata_rifiutata():
    # Una cifra letta male (es. scansione) non deve mai finire nel calcolo.
    with pytest.raises(ValueError, match="somma"):
        riepilogo_da_testo(RIEPILOGO_INVENTATO.replace("52 52", "58 52"))


def test_scansione_senza_riepilogo():
    with pytest.raises(ValueError, match="scansione"):
        riepilogo_da_testo("pagina scansionata senza testo leggibile")


def test_riquadro_pubblico_non_letto_ma_segnalato():
    pubblico = (
        "Contributi utili per il raggiungimento del requisito contributivo a carico della "
        "Cassa Pensioni Lavoratori Dipendenti Enti Locali per la pensione anticipata.\n"
        "Totale contributi dal 01-01-2000 al 31-12-2010 10a 0m 0g 10a 0m 0g\n"
    )
    riepiloghi = riepilogo_da_testo(RIEPILOGO_INVENTATO + pubblico)
    assert [r.gestione for r in riepiloghi] == ["FPLD", "PUBBLICA"]
    assert riepiloghi[1].nota  # non confuso con l'FPLD e non letto


def _dati(settimane, ultimo_anno=2025):
    return {
        "assistito": {"gestione": "FPLD", "settimane_totali": settimane},
        "contributi": [{"anno": ultimo_anno, "gestione": "FPLD"}],
    }


def test_ecocert_sostituisce_le_settimane_dell_xml():
    dati, note = _dati(1620.4), []
    applica_ecocert(dati, note, riepilogo_da_testo(RIEPILOGO_INVENTATO))
    assert dati["assistito"]["settimane_totali"] == 1632
    assert "certificato" in note[-1]


def test_ecocert_piu_vecchio_dell_xml_non_sostituisce():
    dati, note = _dati(1700, ultimo_anno=2026), []
    applica_ecocert(dati, note, riepilogo_da_testo(RIEPILOGO_INVENTATO))
    assert dati["assistito"]["settimane_totali"] == 1700
    assert "più vecchio" in note[-1]


def test_ecocert_con_altre_gestioni_solo_avviso():
    testo = RIEPILOGO_INVENTATO.replace("Gestione Separata\n", "Gestione Separata 0 10\n").replace(
        "1.552 1.632", "1.552 1.642"
    )
    dati, note = _dati(1600), []
    applica_ecocert(dati, note, riepilogo_da_testo(testo))
    assert dati["assistito"]["settimane_totali"] == 1600
    assert "Gestione Separata" in note[-1]
