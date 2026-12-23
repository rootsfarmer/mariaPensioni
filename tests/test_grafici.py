"""Situazione contributiva alla data dell'estratto. Solo dati inventati."""

from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from mariapensioni.grafici import grafici_situazione
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import ContributiAnno, Ipotesi
from mariapensioni.simulazione import simula


ESEMPI = Path(__file__).resolve().parents[1] / "esempi"
IPOTESI = Ipotesi(data_elaborazione=date(2027, 4, 1))


@pytest.mark.parametrize("gestione", ["FPLD", "GS", "EXT"])
def test_riga_futura_non_altera_gestioni_totali_e_buchi(gestione):
    caso = leggi_caso(ESEMPI / "cumulo.toml")
    caso.contributi_per_anno = [
        ContributiAnno(anno=2024, gestione="GS", effettive=52),
        ContributiAnno(anno=2026, gestione="GS", effettive=13),
    ]
    atteso = grafici_situazione(simula(caso, IPOTESI))
    assert any("2025" in r and "nessun contributo" in r for r in atteso)
    assert any("2026" in r and "13" in r for r in atteso)
    caso.contributi_per_anno.extend([
        ContributiAnno(anno=2027, gestione=gestione, effettive=52),
        ContributiAnno(anno=2035, gestione=gestione, figurative=3),
    ])
    originale = deepcopy(caso)
    risultato = simula(caso, IPOTESI)
    assert grafici_situazione(risultato) == atteso
    assert any("2027" in a and "2035" in a for a in risultato.avvisi)
    assert caso == originale


def test_solo_righe_future_mostra_totali_dichiarati_senza_inventare_anni():
    caso = leggi_caso(ESEMPI / "sistema_misto.toml")
    atteso = grafici_situazione(simula(caso, IPOTESI))
    assert not any("Anno per anno" in r for r in atteso)
    caso.contributi_per_anno = [ContributiAnno(anno=2099, gestione="EXT", effettive=52)]
    assert grafici_situazione(simula(caso, IPOTESI)) == atteso
