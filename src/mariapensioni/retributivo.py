"""Quote retributive A e B, per chi ha contributi prima del 1996 (sistema misto o retributivo).

La pensione retributiva di ogni quota è, in breve:

    retribuzione media annua rivalutata  x  anni di contributi della quota  x  2%

- Quota A: anni fino al 31/12/1992; retribuzione media delle ultime 260 settimane (5 anni)
  prima della pensione, rivalutata con i coefficienti della quota A.
- Quota B: anni dal 1993 al 1995 (misto) o fino al 2011 (chi aveva 18 anni al 1995);
  retribuzione media delle ultime 520 settimane (10 anni), rivalutata con i coefficienti
  della quota B. Chi al 1992 aveva meno di 15 anni usa le retribuzioni dal 1993 in poi.
- Gli anni delle quote A e B insieme non superano 40 (2.080 settimane).

Esempio: media rivalutata 30.000 €, 10 anni in quota A -> 30.000 x 10 x 2% = 6.000 € l'anno.

Limiti di questa versione (segnalati nel resoconto):
- il rendimento è sempre 2%: le aliquote più basse per le retribuzioni sopra il tetto
  pensionabile non sono ancora applicate;
- nessuna integrazione al trattamento minimo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .avvisi import Avvisi
from .contributivo import AnnoLavoro, anni_di_lavoro
from .modelli import Caso, Ipotesi
from .normativa import Normativa

RENDIMENTO_ANNUO = 0.02  # 2% per ogni anno di contribuzione
SETTIMANE_MASSIME = 2080  # 40 anni
SETTIMANE_15_ANNI = 780


@dataclass
class Quota:
    """Una quota retributiva (A o B) con i numeri che servono a ricontrollarla."""

    nome: str  # "A" o "B"
    settimane: float  # settimane di contributi della quota
    settimane_media: float  # settimane usate per la retribuzione media
    retribuzione_media: float  # annua, rivalutata
    importo_annuo: float

    @property
    def anni(self) -> float:
        return self.settimane / 52


def retribuzione_media(
    anni: list[AnnoLavoro],
    settimane_volute: float | None,
    quota: str,
    anno_decorrenza: int,
    normativa: Normativa,
    ipotesi: Ipotesi,
    avvisi: Avvisi,
) -> tuple[float, float]:
    """Retribuzione media annua rivalutata e settimane usate.

    Si parte dall'anno più recente e si torna indietro finché si raccolgono le settimane
    volute (260 o 520); dell'anno in cui ci si ferma si prende solo la parte che serve.
    Con `settimane_volute` = None si usano tutti gli anni passati (dal 1993 per la quota B
    di chi aveva meno di 15 anni al 1992).
    Media annua = somma delle retribuzioni rivalutate / settimane x 52.
    """
    somma = 0.0
    settimane = 0.0
    for a in sorted(anni, key=lambda x: x.anno, reverse=True):
        if a.settimane <= 0:
            continue
        coefficiente = normativa.coefficiente_rivalutazione(
            quota, a.anno, anno_decorrenza, ipotesi.inflazione_futura, avvisi
        )
        if coefficiente is None:
            continue
        parte = 1.0
        if settimane_volute is not None and settimane + a.settimane > settimane_volute:
            parte = (settimane_volute - settimane) / a.settimane
        somma += a.imponibile * parte * coefficiente
        settimane += a.settimane * parte
        if settimane_volute is not None and settimane >= settimane_volute:
            break
    if settimane == 0:
        return 0.0, 0.0
    return somma / settimane * 52, settimane


def calcola_quote(
    caso: Caso, decorrenza: date, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi
) -> list[Quota] | None:
    """Quote A e B alla decorrenza indicata. None se mancano i dati per calcolarle."""
    if caso.settimane_al_1992 is None or caso.settimane_al_1995 is None:
        avvisi.aggiungi(
            "Quote retributive non calcolate: indicare nel caso settimane_al_1992 e settimane_al_1995."
        )
        return None
    if caso.sistema == "retributivo" and caso.settimane_al_2011 is None:
        avvisi.aggiungi("Quote retributive non calcolate: indicare nel caso settimane_al_2011.")
        return None
    if not caso.retribuzioni:
        avvisi.aggiungi("Quote retributive non calcolate: mancano le retribuzioni dell'estratto conto.")
        return None

    anno_d = decorrenza.year
    anni = anni_di_lavoro(caso, decorrenza - timedelta(days=1))

    # Settimane delle due quote, entro il massimo di 40 anni.
    settimane_a = min(caso.settimane_al_1992, SETTIMANE_MASSIME)
    fine_b = caso.settimane_al_2011 if caso.sistema == "retributivo" else caso.settimane_al_1995
    settimane_b = min(max(0.0, fine_b - caso.settimane_al_1992), SETTIMANE_MASSIME - settimane_a)

    # Quota A: ultime 260 settimane.
    media_a, usate_a = retribuzione_media(anni, 260, "A", anno_d, normativa, ipotesi, avvisi)
    # Quota B: ultime 520 settimane, oppure tutto dal 1993 se meno di 15 anni al 1992.
    if caso.settimane_al_1992 < SETTIMANE_15_ANNI:
        dal_1993 = [a for a in anni if a.anno >= 1993]
        media_b, usate_b = retribuzione_media(dal_1993, None, "B", anno_d, normativa, ipotesi, avvisi)
    else:
        media_b, usate_b = retribuzione_media(anni, 520, "B", anno_d, normativa, ipotesi, avvisi)

    avvisi.aggiungi(
        "Quote A e B con rendimento del 2% annuo: le aliquote ridotte per le retribuzioni sopra "
        "il tetto pensionabile e l'integrazione al trattamento minimo non sono ancora applicate."
    )
    return [
        Quota("A", settimane_a, usate_a, media_a, media_a * settimane_a / 52 * RENDIMENTO_ANNUO),
        Quota("B", settimane_b, usate_b, media_b, media_b * settimane_b / 52 * RENDIMENTO_ANNUO),
    ]
