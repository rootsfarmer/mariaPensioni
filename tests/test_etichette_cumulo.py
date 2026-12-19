import pytest

from mariapensioni.cumulo import _normalizza_gestione


@pytest.mark.parametrize("nome", [
    "non FPLD", "NOFPLD", "GS S.p.A.", "codice GS", "altra: GS",
    "senza gestione separata", "studio ART", "esclusi commercianti",
])
def test_non_dedurre_gestione_da_testo_libero(nome):
    assert _normalizza_gestione(nome) not in {"FPLD", "GS", "ART", "COM"}


@pytest.mark.parametrize(("nome", "codice"), [
    ("Gestione Separata: 722 settimane (2013-2026)", "GS"),
    ("Gestione Separata: mesi accreditati non indicati nell'estratto", "GS"),
    ("lavoro dipendente (FPLD): 52 settimane (2020-2020)", "FPLD"),
    ("artigiani: 4 settimane", "ART"),
    ("commercianti: 8 settimane", "COM"),
    ("  gestione   separata (GS) ", "GS"),
    (" fpld ", "FPLD"),
    ("Fondo pensioni lavoratori dipendenti", "FPLD"),
    ("Fondo pensioni lavoratori dipendenti (FPLD)", "FPLD"),
    ("Artigiani (ART)", "ART"),
    ("Commercianti (COM)", "COM"),
])
def test_etichette_estratto_e_caso(nome, codice):
    assert _normalizza_gestione(nome) == codice


def test_valore_non_testuale_non_identifica_una_gestione():
    assert _normalizza_gestione(None) not in {"FPLD", "GS", "ART", "COM"}
