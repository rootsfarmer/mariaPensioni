"""Calcolo contributivo: montante individuale e quota C (L. 335/1995).

Il calcolo in quattro passi:

1. Contributi di ogni anno = imponibile x aliquota di computo (FPLD: 33%).
   Esempio: 30.000 € x 33% = 9.900 €.
2. Ogni anno di contributi si rivaluta con i tassi di capitalizzazione degli anni
   successivi, fino all'anno che precede di due la decorrenza.
   Esempio, decorrenza 2026: i contributi del 2023 si moltiplicano per il tasso 2023
   e per il tasso 2024; quelli del 2025 e del 2026 non si rivalutano.
3. Montante = somma dei contributi rivalutati.
4. Pensione annua = montante x coefficiente di trasformazione dell'età alla decorrenza;
   pensione mensile = annua / 13.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .avvisi import Avvisi
from .date_utils import eta_in_mesi, formatta_mesi
from .modelli import Caso, Ipotesi
from .normativa import Normativa


@dataclass
class RigaMontante:
    anno: int
    imponibile: float
    aliquota: float
    contributi: float
    fattore: float
    rivalutati: float
    stimato: bool  # contribuzione futura ipotizzata


@dataclass
class CalcoloContributivo:
    decorrenza: date
    eta_mesi: int
    righe: list[RigaMontante]
    montante: float
    coefficiente: float  # percentuale
    importo_annuo: float
    importo_mensile: float  # lordo per 13 mensilità

    @property
    def eta_testo(self) -> str:
        return formatta_mesi(self.eta_mesi)


def _giorni_nell_anno(anno: int) -> int:
    return (date(anno + 1, 1, 1) - date(anno, 1, 1)).days


def imponibili_per_anno(caso: Caso, fino_al: date) -> dict[int, tuple[float, bool]]:
    """Imponibili annui: quelli dell'estratto più la retribuzione futura ipotizzata,
    pro rata dal giorno dopo la data di riferimento fino a `fino_al` (o alla cessazione)."""
    anni: dict[int, tuple[float, bool]] = {}
    for r in caso.retribuzioni:
        if r.anno <= caso.data_riferimento.year:
            precedente = anni.get(r.anno, (0.0, False))[0]
            anni[r.anno] = (precedente + r.imponibile, False)

    inizio = caso.data_riferimento + timedelta(days=1)
    fine = fino_al
    if caso.data_cessazione is not None:
        fine = min(fine, caso.data_cessazione)
    if caso.retribuzione_annua_futura > 0 and fine >= inizio:
        for anno in range(inizio.year, fine.year + 1):
            da = max(inizio, date(anno, 1, 1))
            a = min(fine, date(anno, 12, 31))
            quota = ((a - da).days + 1) / _giorni_nell_anno(anno)
            importo = caso.retribuzione_annua_futura * quota
            precedente, _ = anni.get(anno, (0.0, False))
            anni[anno] = (precedente + importo, True)
    return dict(sorted(anni.items()))


def fattore_capitalizzazione(
    anno_contributi: int,
    anno_decorrenza: int,
    normativa: Normativa,
    ipotesi: Ipotesi,
    anni_ipotizzati: set[int],
    anni_da_verificare: set[int],
) -> float:
    """Prodotto dei tassi degli anni da `anno_contributi` a `anno_decorrenza` - 2."""
    fattore = 1.0
    for anno in range(anno_contributi, anno_decorrenza - 1):
        tasso = normativa.tasso_capitalizzazione(anno)
        if tasso is None:
            tasso = 1.0 + ipotesi.tasso_capitalizzazione_futuro
            anni_ipotizzati.add(anno)
        elif normativa.tasso_da_verificare(anno):
            anni_da_verificare.add(anno)
        fattore *= tasso
    return fattore


def calcola_contributivo(
    caso: Caso, decorrenza: date, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi
) -> CalcoloContributivo:
    """Importo della pensione interamente contributiva con decorrenza indicata."""
    anno_d = decorrenza.year
    anni_ipotizzati: set[int] = set()
    anni_da_verificare: set[int] = set()
    righe: list[RigaMontante] = []
    for anno, (imponibile, stimato) in imponibili_per_anno(caso, decorrenza - timedelta(days=1)).items():
        if anno < 1996 or anno > anno_d:
            continue
        aliquota = next(
            (r.aliquota for r in caso.retribuzioni if r.anno == anno and r.aliquota is not None),
            None,
        )
        if aliquota is None:
            aliquota = normativa.aliquota_computo(caso.gestione, anno)
        contributi = imponibile * aliquota / 100
        fattore = fattore_capitalizzazione(anno, anno_d, normativa, ipotesi, anni_ipotizzati, anni_da_verificare)
        righe.append(RigaMontante(anno, imponibile, aliquota, contributi, fattore, contributi * fattore, stimato))

    percentuale = f"{ipotesi.tasso_capitalizzazione_futuro * 100:.2f}".replace(".", ",")
    for anno in anni_ipotizzati:
        avvisi.aggiungi_anno(
            "tasso_ipotizzato", anno,
            f"Tasso di capitalizzazione dell'anno {{anni}} non ancora pubblicato: ipotizzato {percentuale}% annuo.",
            f"Tassi di capitalizzazione degli anni {{anni}} non ancora pubblicati: ipotizzato {percentuale}% annuo.",
        )
    for anno in anni_da_verificare:
        avvisi.aggiungi_anno(
            "tasso_da_verificare", anno,
            "Tasso di capitalizzazione dell'anno {anni} da verificare su fonte ufficiale.",
            "Tassi di capitalizzazione degli anni {anni} da verificare su fonte ufficiale.",
        )
    if any(r.stimato for r in righe):
        avvisi.aggiungi(
            "Retribuzioni future ipotizzate costanti, pari alla retribuzione annua futura indicata nel caso."
        )

    montante = sum(r.rivalutati for r in righe)
    eta_mesi = eta_in_mesi(caso.data_nascita, decorrenza)
    coefficiente = normativa.coefficiente_trasformazione(eta_mesi, anno_d, avvisi)
    importo_annuo = montante * coefficiente / 100
    return CalcoloContributivo(
        decorrenza=decorrenza,
        eta_mesi=eta_mesi,
        righe=righe,
        montante=montante,
        coefficiente=coefficiente,
        importo_annuo=importo_annuo,
        importo_mensile=importo_annuo / 13,
    )
