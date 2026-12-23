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

Nel sistema misto la quota C comprende solo i contributi dal 1996 (dal 2012 per chi
aveva 18 anni al 1995). Con l'opzione contributiva entrano anche gli anni prima del 1996,
valorizzati come spiegato in `calcola_contributivo`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from math import isfinite

from .avvisi import Avvisi
from .date_utils import eta_in_mesi, formatta_mesi
from .modelli import Caso, Ipotesi
from .normativa import Normativa
from .opzione import contributi_ante_1996, retribuzioni_ante_1996


@dataclass
class AnnoLavoro:
    """Un anno di retribuzione: dall'estratto conto o ipotizzato per il futuro."""

    anno: int
    imponibile: float
    settimane: float
    stimato: bool  # True se contiene retribuzione futura ipotizzata
    aliquota: float | None = None
    gestione: str = "FPLD"


@dataclass
class RigaMontante:
    anno: int
    gestione: str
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


def anni_di_lavoro(caso: Caso, fino_al: date, massimale=None) -> list[AnnoLavoro]:
    """Retribuzioni anno per anno: quelle dell'estratto più quelle future ipotizzate.

    Righe dello stesso anno si sommano solo se hanno la stessa gestione e la stessa aliquota
    (es. un anno da dipendente e da iscritto alla Gestione Separata resta su due righe).

    Il futuro va dal giorno dopo la data dell'estratto fino a `fino_al` (o alla cessazione),
    in proporzione ai giorni. Esempio: retribuzione futura 36.500 €, estratto al 30/11/2026:
    nel 2026 si aggiungono 31 giorni su 365, cioè 3.100 € e 4,4 settimane.

    `massimale`: se indicato, funzione anno -> massimale contributivo annuo; in un anno
    le retribuzioni (estratto più ipotesi) non lo superano.
    """
    anni: dict[tuple, AnnoLavoro] = {}
    for r in caso.retribuzioni:
        if r.anno > caso.data_riferimento.year:
            continue
        gestione = r.gestione or caso.gestione
        chiave = (r.anno, gestione, r.aliquota)
        if chiave in anni:
            anni[chiave].imponibile += r.imponibile
            anni[chiave].settimane += r.settimane
        else:
            anni[chiave] = AnnoLavoro(r.anno, r.imponibile, r.settimane, False, r.aliquota, gestione)

    inizio = caso.data_riferimento + timedelta(days=1)
    fine = fino_al if caso.data_cessazione is None else min(fino_al, caso.data_cessazione)
    if caso.retribuzione_annua_futura > 0 and fine >= inizio:
        for anno in range(inizio.year, fine.year + 1):
            da = max(inizio, date(anno, 1, 1))
            a = min(fine, date(anno, 12, 31))
            frazione = ((a - da).days + 1) / _giorni_nell_anno(anno)
            imponibile = caso.retribuzione_annua_futura * frazione
            if massimale is not None:
                # il massimale vale per tutto l'anno: la parte futura riempie solo quello
                # che resta dopo le retribuzioni già nell'estratto per lo stesso anno
                gia = sum(x.imponibile for x in anni.values() if x.anno == anno)
                imponibile = min(imponibile, max(massimale(anno) - gia, 0))
            settimane = caso.settimane_annue_future * frazione
            # il lavoro futuro è nella gestione del caso, con l'aliquota futura se indicata
            chiave = (anno, caso.gestione, caso.aliquota_futura)
            if chiave in anni:
                anni[chiave].imponibile += imponibile
                anni[chiave].settimane += settimane
                anni[chiave].stimato = True
            else:
                anni[chiave] = AnnoLavoro(anno, imponibile, settimane, True, caso.aliquota_futura, caso.gestione)
    return sorted(anni.values(), key=lambda a: (a.anno, a.gestione))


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
    caso: Caso,
    decorrenza: date,
    normativa: Normativa,
    ipotesi: Ipotesi,
    avvisi: Avvisi,
    dal_anno: int = 1996,
    mesi_eta_in_piu: int = 0,
) -> CalcoloContributivo:
    """Quota contributiva della pensione con la decorrenza indicata.

    - `dal_anno`: primo anno di contributi della quota (1996, oppure 2012 per chi aveva
      18 anni al 1995). Con l'opzione contributiva si prendono anche gli anni prima del 1996.
    - `mesi_eta_in_piu`: per il beneficio delle madri si usa il coefficiente di un'età
      superiore (12 mesi con 1 o 2 figli, 24 con 3 o più).

    Contributi prima del 1996:
    - opzione contributiva: circ. INPS 181/2001, spiegata in `opzione.py`;
    - computo nella Gestione Separata: stima, imponibile x aliquota x B[anno] / B[1995]
      (coefficienti della quota B riportati al 1995), poi i tassi ordinari dal 1996.
    """
    anno_d = decorrenza.year
    anni_ipotizzati: set[int] = set()
    anni_da_verificare: set[int] = set()
    righe: list[RigaMontante] = []
    # Massimale contributivo (art. 2, c. 18, L. 335/1995): per contributivi puri, optanti
    # e computo, la retribuzione futura ipotizzata oltre il massimale non conta. Le
    # retribuzioni già nell'estratto restano come sono: lì l'INPS l'ha già applicato.
    def massimale(anno: int) -> float:
        valore = normativa.massimale_contributivo(anno, ipotesi.inflazione_futura, avvisi)
        if caso.retribuzione_annua_futura > valore * 0.5:  # segnalato solo se può incidere
            avvisi.aggiungi_anno(
                "oltre_massimale", anno,
                "Retribuzione ipotizzata del {anni} ridotta al massimale contributivo (art. 2, c. 18, L. 335/1995).",
                "Retribuzioni ipotizzate degli anni {anni} ridotte al massimale contributivo (art. 2, c. 18, L. 335/1995).",
            )
            if caso.computo_gs and not caso.contributivo_puro:
                # circ. INPS 184/2015 e 6/2020: il computo segue le condizioni dell'opzione,
                # ma nessuna fonte dice in modo esplicito che vale anche il massimale
                avvisi.aggiungi(
                    "Computo: massimale contributivo applicato come per l'opzione (circ. INPS 184/2015); "
                    "nessuna fonte lo dice in modo esplicito, da verificare.",
                )
        return valore

    if caso.opzione_contributiva:
        # Si suppone che l'opzione si eserciti nell'anno della decorrenza.
        for p in contributi_ante_1996(retribuzioni_ante_1996(caso), anno_d, normativa, caso.gestione):
            fattore = fattore_capitalizzazione(p.rivalutati_dal, anno_d, normativa, ipotesi, anni_ipotizzati, anni_da_verificare)
            righe.append(RigaMontante(p.anno, caso.gestione, p.imponibile, p.aliquota, p.contributi, fattore, p.contributi * fattore, False))

    for a in anni_di_lavoro(caso, decorrenza - timedelta(days=1), massimale if caso.calcolo_contributivo else None):
        prima_del_1996 = a.anno < 1996
        if a.anno > anno_d:
            continue
        # Le altre gestioni entrano solo con il computo in Gestione Separata.
        if a.gestione != caso.gestione and not caso.computo_gs:
            continue
        if prima_del_1996 and not caso.computo_gs:  # con l'opzione sono già stati calcolati sopra
            continue
        if not prima_del_1996 and a.anno < dal_anno:
            continue
        aliquota = a.aliquota if a.aliquota is not None else normativa.aliquota_computo(a.gestione, a.anno)
        imponibile = a.imponibile
        contributi = imponibile * aliquota / 100
        if prima_del_1996:
            rapporto = normativa.rapporto_quota_b_al_1995(a.anno)
            if rapporto is None:
                avvisi.aggiungi_anno(
                    "opzione_senza_coefficiente", a.anno,
                    "Retribuzione del {anni} senza coefficiente di rivalutazione: esclusa dal computo.",
                    "Retribuzioni degli anni {anni} senza coefficiente di rivalutazione: escluse dal computo.",
                )
                continue
            contributi *= rapporto
            fattore = fattore_capitalizzazione(1996, anno_d, normativa, ipotesi, anni_ipotizzati, anni_da_verificare)
        else:
            fattore = fattore_capitalizzazione(a.anno, anno_d, normativa, ipotesi, anni_ipotizzati, anni_da_verificare)
        righe.append(RigaMontante(a.anno, a.gestione, imponibile, aliquota, contributi, fattore, contributi * fattore, a.stimato))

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
    coefficiente = normativa.coefficiente_trasformazione(eta_mesi + mesi_eta_in_piu, anno_d, avvisi)
    importo_annuo = montante * coefficiente / 100
    if not isfinite(importo_annuo):
        raise ValueError("Proiezione fuori intervallo. Verificare importi e tasso futuro.")
    return CalcoloContributivo(
        decorrenza=decorrenza,
        eta_mesi=eta_mesi,
        righe=righe,
        montante=montante,
        coefficiente=coefficiente,
        importo_annuo=importo_annuo,
        importo_mensile=importo_annuo / 13,
    )
