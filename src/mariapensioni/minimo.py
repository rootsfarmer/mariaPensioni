"""Integrazione al trattamento minimo in base ai redditi.

Regola: art. 6 del D.L. 463/1983, convertito dalla L. 638/1983. Cifre dell'anno: circolare INPS 153/2025,
Allegato 2, Tabella D. Vale per le pensioni con decorrenza dopo il 1994. Non è la regola dell'assegno di invalidità.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Redditi:
    """Redditi annui assoggettabili a IRPEF, senza la pensione da integrare.

    Non contano nemmeno la casa di abitazione, il TFR e gli arretrati a tassazione separata.
    """

    propri: float
    coniuge: float | None = None  # None: persona sola o separata; 0: coniuge senza redditi


def leggi_redditi(propri: float | None, coniuge: float | None = None) -> Redditi | None:
    """None se i redditi non sono indicati: in quel caso il programma scrive solo «se spetta per reddito»."""
    if propri is None and coniuge is None:
        return None
    if propri is None:
        raise ValueError("Indicare anche gli altri redditi dell'assistito: 0 se non ne ha.")
    for valore in (propri, coniuge):
        if valore is not None and (type(valore) not in (int, float) or not 0 <= valore < math.inf):
            raise ValueError("I redditi annui devono essere numeri da 0 in su.")
    return Redditi(propri, coniuge)


def integrazione_annua(pensione_annua: float, minimo_annuo: float, redditi: Redditi) -> float:
    """Quanto si aggiunge alla pensione in un anno: vale il più basso dei tre conti.

    Esempio 2026 (minimo 7.954,05): pensione 5.000 e altri redditi 14.000.
    Fino al minimo mancano 2.954,05, ma al limite di 15.908,10 mancano solo 1.908,10: spettano 1.908,10.
    """
    # Limiti e redditi sono in centesimi: senza arrotondare, al limite esatto resterebbe un residuo di calcolo sopra lo zero.
    spazi = [minimo_annuo - pensione_annua, round(2 * minimo_annuo - redditi.propri, 2)]
    if redditi.coniuge is not None:
        spazi.append(round(4 * minimo_annuo - redditi.propri - redditi.coniuge, 2))
    return max(0.0, min(spazi))
