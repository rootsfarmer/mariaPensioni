"""Opzione per il calcolo contributivo: quanto valgono i contributi prima del 1996.

Norme: art. 1, c. 23, L. 335/1995; D.Lgs. 180/1997; circ. INPS 181/2001, punto 2.1.

Il montante al 31/12/1995 si calcola così:

1. Si prendono gli ultimi 10 anni di contributi fino al 1995 (520 settimane, o meno se non ci sono).
2. Contributi di ogni anno = retribuzione (entro il massimale dell'anno) x aliquota dell'anno.
   Esempio: 1994, 40.000.000 lire x 26,97% = 10.788.000 lire.
3. Ogni anno si rivaluta fino al 31/12/1995; i contributi del 1995 restano fermi.
4. Media annua = somma dei contributi rivalutati / anni presi in considerazione.
5. Gli anni più vecchi dei 10 contano in proporzione: aliquota dell'anno / media delle aliquote
   dei 10 anni prima dell'opzione. Esempio: 1984, opzione nel 2001: 24,51 / 29,71 = 0,825 anni.
6. Montante al 1995 = media annua x (anni del punto 1 + anni del punto 5).

Poi il montante si rivaluta come gli altri contributi, a cominciare dal tasso del 1996.

Limiti: l'opzione si calcola solo per i dipendenti privati (FPLD) con contributi in una sola
gestione; negli altri casi il calcolo si ferma e dice perché. Con le stesse regole la totalizzazione
valuta anche gli anni prima del 1996 di artigiani e commercianti, con le loro aliquote (12% fino al 1990). Non è compresa la maggiorazione dell'1% dell'aliquota del
1993-1995 sulle retribuzioni oltre la prima fascia: se riguarda il caso, lo si segnala.
"""

from __future__ import annotations

from dataclasses import dataclass

from .modelli import Caso
from .normativa import Normativa

SETTIMANE_RIFERIMENTO = 520  # 10 anni
# Requisiti per scegliere l'opzione (circ. INPS 181/2001, punto 1): conta ogni tipo di contributo.
SETTIMANE_MINIME_TOTALI = 780  # 15 anni
SETTIMANE_MINIME_DAL_1996 = 260  # 5 anni


@dataclass
class ContributoAnte1996:
    """Una parte del montante: i contributi di un anno, o il valore di un anno più vecchio dei 10."""

    anno: int
    imponibile: float  # entro il massimale
    aliquota: float
    contributi: float
    # Anno da cui parte la rivalutazione: quello dei contributi, oppure 1995 per gli anni più
    # vecchi dei 10, che si valutano con la media già riportata al 31/12/1995.
    rivalutati_dal: int


def retribuzioni_ante_1996(caso: Caso) -> list[tuple[int, float, float]]:
    """(anno, imponibile, settimane) degli anni fino al 1995; più righe dello stesso anno si sommano."""
    anni: dict[int, tuple[float, float]] = {}
    for r in caso.retribuzioni:
        if r.anno < 1996:
            imponibile, settimane = anni.get(r.anno, (0.0, 0.0))
            anni[r.anno] = (imponibile + r.imponibile, min(settimane + r.settimane, 52))
    return [(anno, imponibile, settimane) for anno, (imponibile, settimane) in sorted(anni.items())]


def motivo_opzione_non_calcolabile(caso: Caso) -> str | None:
    """Perché l'importo con l'opzione non si può calcolare, oppure None se si può."""
    if caso.gestione != "FPLD":
        return "il calcolo è disponibile solo per i lavoratori dipendenti privati (FPLD)"
    altre_retribuzioni = any(r.gestione not in (None, "FPLD") for r in caso.retribuzioni)
    if altre_retribuzioni or caso.settimane_gestione_separata > 0 or caso.altre_gestioni:
        return "ci sono contributi in più gestioni, e la circ. INPS 181/2001 riguarda chi ne ha una sola"
    if not any(settimane > 0 for _, _, settimane in retribuzioni_ante_1996(caso)):
        return "mancano le retribuzioni degli anni prima del 1996"
    return None


def requisito_opzione_mancante(caso: Caso, settimane_alla_decorrenza: float) -> str | None:
    """Quale requisito manca per poter scegliere l'opzione, oppure None se ci sono tutti.

    Servono almeno 15 anni di contributi, di cui almeno 5 dal 1996 in poi.
    Esempio: 1.000 settimane, di cui 800 al 31/12/1995: dal 1996 sono 200, meno di 260.
    """
    if caso.settimane_al_1995 is None:
        return "non si sa quante settimane ci sono al 31/12/1995"
    if settimane_alla_decorrenza < SETTIMANE_MINIME_TOTALI:
        return f"servono almeno 15 anni di contributi (780 settimane), qui {int(settimane_alla_decorrenza)}"
    dal_1996 = settimane_alla_decorrenza - caso.settimane_al_1995
    if dal_1996 < SETTIMANE_MINIME_DAL_1996:
        return f"servono almeno 5 anni di contributi dal 1996 (260 settimane), qui {int(dal_1996)}"
    return None


def avvertenze_opzione(caso: Caso, normativa: Normativa) -> list[str]:
    """Limiti che riguardano questo caso, da scrivere accanto all'importo."""
    avvertenze = []
    prima = retribuzioni_ante_1996(caso)
    coperte = sum(settimane for _, _, settimane in prima)
    if caso.settimane_al_1995 is not None and abs(caso.settimane_al_1995 - coperte) > 4:
        avvertenze.append(
            f"Le settimane al 1995 sono {caso.settimane_al_1995:.0f}, ma le retribuzioni ne coprono "
            f"{coperte:.0f}: completare le retribuzioni prima del 1996."
        )
    if any(imponibile <= 0 and settimane > 0 for _, imponibile, settimane in prima):
        avvertenze.append("Mancano alcune retribuzioni prima del 1996: importo sottostimato.")
    if any(imponibile > normativa.prima_fascia_ante_1996(anno) for anno, imponibile, _ in prima):
        avvertenze.append(
            "Non è compresa la maggiorazione dell'1% dell'aliquota sulle retribuzioni 1993-1995 oltre "
            "la prima fascia: importo leggermente sottostimato."
        )
    # L'aliquota media è giusta per l'anno intero; per una parte dell'anno servirebbero i mesi.
    incerti = [str(anno) for anno, _, settimane in prima
               if 0 < settimane < 52 and normativa.aliquota_cambiata_nell_anno(anno, caso.gestione)]
    if incerti:
        avvertenze.append(
            f"Anni lavorati solo in parte in cui l'aliquota è cambiata ({', '.join(incerti)}): è usata "
            "l'aliquota media dell'anno, l'importo può variare di poco."
        )
    return avvertenze


def contributi_ante_1996(
    retribuzioni: list[tuple[int, float, float]], anno_opzione: int, normativa: Normativa, gestione: str = "FPLD"
) -> list[ContributoAnte1996]:
    """Contributi degli anni fino al 1995 per il montante di chi sceglie l'opzione.

    `retribuzioni`: elenco di (anno, imponibile in euro, settimane), una voce per anno.
    La somma di contributi x rivalutazione fino al 31/12/1995 è il montante a quella data.

    Se un anno è a cavallo delle 520 settimane si divide in proporzione: una parte entra nella
    media, il resto conta come anno più vecchio.
    """
    parti: list[ContributoAnte1996] = []
    piu_vecchi: list[tuple[int, float, float, float]] = []  # anno, imponibile, aliquota, anni
    settimane_prese = 0.0
    somma_al_1995 = 0.0
    for anno, retribuzione, settimane in sorted(retribuzioni, reverse=True):
        if settimane <= 0:
            continue
        imponibile = min(retribuzione, normativa.massimale_ante_1996(anno))
        aliquota = normativa.aliquota_ante_1996(anno, gestione)
        prese = min(settimane, SETTIMANE_RIFERIMENTO - settimane_prese)
        if prese > 0:
            quota = imponibile * prese / settimane
            contributi = quota * aliquota / 100
            parti.append(ContributoAnte1996(anno, quota, aliquota, contributi, anno))
            somma_al_1995 += contributi * normativa.rivalutazione_al_1995(anno)
            settimane_prese += prese
        resto = settimane - prese
        if resto > 0:
            piu_vecchi.append((anno, imponibile * resto / settimane, aliquota, resto / 52))

    if piu_vecchi:
        media_annua = somma_al_1995 / (settimane_prese / 52)
        media_aliquote = normativa.media_aliquote_opzione(anno_opzione, gestione)
        for anno, imponibile, aliquota, anni in piu_vecchi:
            valore = media_annua * anni * aliquota / media_aliquote
            parti.append(ContributoAnte1996(anno, imponibile, aliquota, valore, 1995))
    return sorted(parti, key=lambda p: p.anno)
