"""Computo nella Gestione Separata (art. 3 DM 282/1996; msg. INPS 219/2013, punto 7).

Chi ha contributi prima del 1996 e almeno un mese nella Gestione Separata può chiedere
di portare TUTTI i contributi (FPLD, artigiani, commercianti...) nella Gestione Separata.
Effetti:
- la pensione si calcola tutta con il contributivo (anche gli anni prima del 1996);
- si accede alle pensioni dei contributivi puri: anticipata a 64 anni e vecchiaia a 71 anni;
- è una scelta irrevocabile, e di solito riduce l'importo: va confrontata.

Condizioni, tutte necessarie:
1. meno di 18 anni di contributi al 31/12/1995 (meno di 936 settimane);
2. almeno 15 anni di contributi in tutto (780 settimane);
3. almeno 5 anni dopo il 1995 (260 settimane);
4. almeno un mese nella Gestione Separata.

Il programma controlla le condizioni alla data dell'estratto e, se ci sono, rifà tutto il
calcolo con il computo, così i due risultati si possono mettere a confronto.
"""

from __future__ import annotations

from .modelli import SETTIMANE_18_ANNI, Caso

SETTIMANE_15_ANNI = 780
SETTIMANE_5_ANNI = 260
SETTIMANE_UN_MESE = 52 / 12  # 4,33 settimane


def settimane_in_gestione_separata(caso: Caso) -> float:
    """Settimane nella Gestione Separata: tutte se è la gestione del caso, altrimenti quelle indicate a parte."""
    return caso.settimane_totali if caso.gestione == "GS" else caso.settimane_gestione_separata


def computo_pertinente(caso: Caso) -> bool:
    """Il computo ha senso solo per chi ha contributi prima del 1996 e qualcosa nella Gestione Separata."""
    return not caso.contributivo_puro and settimane_in_gestione_separata(caso) > 0


def condizioni_mancanti(caso: Caso) -> list[str]:
    """Condizioni del computo non soddisfatte alla data dell'estratto (lista vuota: computo possibile)."""
    mancanti = []
    complessive = caso.settimane_totali + caso.settimane_gestione_separata
    if caso.settimane_al_1995 is None:
        mancanti.append("indicare nel caso le settimane al 31/12/1995 (settimane_al_1995)")
    elif caso.settimane_al_1995 >= SETTIMANE_18_ANNI:
        mancanti.append("al 31/12/1995 aveva già 18 anni di contributi")
    if complessive < SETTIMANE_15_ANNI:
        mancanti.append("meno di 15 anni di contributi in tutto")
    if caso.settimane_al_1995 is not None and complessive - caso.settimane_al_1995 < SETTIMANE_5_ANNI:
        mancanti.append("meno di 5 anni di contributi dopo il 1995")
    if settimane_in_gestione_separata(caso) < SETTIMANE_UN_MESE:
        mancanti.append("meno di un mese di contributi nella Gestione Separata")
    return mancanti
