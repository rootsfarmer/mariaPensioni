"""Controllo dei contributi mancanti intorno alla nascita dei figli (dati inventati)."""

from datetime import date

from mariapensioni.anonimo import anonimizza
from mariapensioni.modelli import ContributiAnno
from mariapensioni.simulazione import simula
from tests.test_calcolo import ELABORAZIONE, caso_base


def _madre(nascite, anni):
    return caso_base(
        sesso="F", numero_figli=len(nascite), date_nascita_figli=nascite,
        contributi_per_anno=[ContributiAnno(anno=a, gestione="FPLD", effettive=s) for a, s in anni.items()],
    )


def _maternita(r):
    return next(v for v in r.verifiche if v.titolo == "Maternità fuori dal rapporto di lavoro").testo


def test_buco_nell_anno_della_nascita():
    # Nascita a maggio 1990, quell'anno solo 20 settimane: il periodo di maternità
    # (marzo-agosto, circa 22 settimane) può essere scoperto.
    testo = _maternita(simula(_madre([date(1990, 5, 15)], {1989: 52, 1990: 20, 1991: 52}), ELABORAZIONE))
    assert "nascita del 05/1990" in testo
    assert "1990: 20 settimane su 52" in testo


def test_nascita_prima_del_lavoro():
    # Nessun contributo negli anni della nascita: tutto il periodo è da accreditare.
    testo = _maternita(simula(_madre([date(1984, 11, 3)], {1990: 52}), ELABORAZIONE))
    assert "1984: 0 settimane" in testo and "1985: 0 settimane" in testo


def test_anni_coperti_nessun_buco():
    testo = _maternita(simula(_madre([date(1995, 6, 1)], {1995: 52}), ELABORAZIONE))
    assert "coperti per intero" in testo


def test_senza_dati_per_anno_resta_il_promemoria():
    caso = caso_base(sesso="F", numero_figli=1, date_nascita_figli=[date(1995, 6, 1)])
    assert "Controllare nell'estratto" in _maternita(simula(caso, ELABORAZIONE))


def test_giorno_di_nascita_dei_figli_mai_nei_resoconti():
    r = simula(_madre([date(1990, 5, 15)], {1990: 20}), ELABORAZIONE)
    for testo in (_maternita(r), _maternita(anonimizza(r))):
        assert "15/05/1990" not in testo
