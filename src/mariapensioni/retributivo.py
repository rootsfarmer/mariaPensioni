"""Quote retributive A e B, per chi ha contributi prima del 1996 (sistema misto o retributivo).

La pensione retributiva di ogni quota è, in breve:

    retribuzione media annua rivalutata  x  anni di contributi della quota  x  2%

- Quota A: anni fino al 31/12/1992; retribuzione media delle ultime 260 settimane (5 anni)
  prima della pensione, rivalutata con i coefficienti della quota A.
- Quota B: anni dal 1993 al 1995 (misto) o fino al 2011 (chi aveva 18 anni al 1995);
  con almeno 15 anni al 1992 si usano le ultime 520 settimane (780 per ART e COM).
  Con meno di 15 anni, FPLD, ART e COM usano il periodo della quota A più le settimane
  dal 1993, con l'esclusione dei valori bassi dalla sola media. Le casse pubbliche usano
  solo gli anni dal 1993, con la stessa esclusione.
- Gli anni delle quote A e B insieme non superano 40 (2.080 settimane).

Esempio: media rivalutata 30.000 €, 10 anni in quota A -> 30.000 x 10 x 2% = 6.000 € l'anno.

Il 2% vale fino al tetto pensionabile (56.224 € nel 2026); la parte di retribuzione che lo
supera rende di meno, per fasce (tabella `dati/rendimenti.toml`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil, fsum, isclose

from .avvisi import Avvisi
from .contributivo import AnnoLavoro, anni_di_lavoro
from .date_utils import formatta_euro
from .modelli import Caso, Ipotesi
from .normativa import Normativa
from .pubblici import MESI_MASSIMI, MESI_SOGLIA_1995, importo_retributivo, quote_legge_213, quote_pubbliche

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


def _esclusioni_b(anni: dict[int, tuple[float, float]], pubblica: bool = False) -> tuple[float, float]:
    """Importo rivalutato e settimane da sottrarre, a finestra già selezionata.

    D.Lgs. 373/1993, artt. 1 e 2. La soglia è unica e si calcola solo sugli anni dal 1993,
    prima delle esclusioni.
    - Gestioni private: circ. INPS 86 del 14/03/1994, § 2.2, lett. d-i. Massimo 25% in settimane,
      arrotondato per eccesso, valori pari o inferiori alla soglia.
    - Casse pubbliche: circ. INPDAP 1 del 14/01/1994, a.3 ed esempio 5. Massimo 25% in mesi interi,
      solo valori inferiori alla soglia.
    """
    settimane = fsum(s for _, s in anni.values())
    if not settimane:
        return 0.0, 0.0
    soglia = 0.8 * fsum(totale for totale, _ in anni.values()) / settimane
    # Il piccolo margine evita di perdere un mese per i decimali: 72 mesi -> 18.
    limite = int(settimane * 12 / 52 / 4 + 1e-9) * 52 / 12 if pubblica else ceil(settimane / 4)
    escluso = tolte = 0.0
    for media, durata in sorted((totale / s, s) for totale, s in anni.values()):
        # L'uguaglianza si riconosce anche con lo scarto di rappresentazione dei decimali.
        pari = isclose(media, soglia, rel_tol=1e-14)
        if (pari and pubblica) or (media > soglia and not pari) or limite <= 0:
            break
        parte = min(durata, limite - tolte)
        escluso += media * parte
        tolte += parte
        if tolte >= limite:
            break
    return escluso, tolte


def retribuzione_media(
    anni: list[AnnoLavoro],
    settimane_volute: float | None,
    quota: str,
    anno_decorrenza: int,
    normativa: Normativa,
    ipotesi: Ipotesi,
    avvisi: Avvisi,
    *,
    escludi_basse: bool = False,
    pubblica: bool = False,
) -> tuple[float, float]:
    """Retribuzione media annua rivalutata e settimane usate.

    Si parte dall'anno più recente e si torna indietro finché si raccolgono le settimane
    volute. Dell'anno in cui ci si ferma si prende solo la parte che serve.
    Con `settimane_volute` = None si usano tutti gli anni forniti.
    Media annua = somma delle retribuzioni rivalutate / settimane x 52.
    """
    somma = 0.0
    settimane = 0.0
    dal_1993 = {}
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
        valore = a.imponibile * parte * coefficiente
        durata = a.settimane * parte
        somma += valore
        settimane += durata
        if escludi_basse and a.anno >= 1993 and durata > 0:
            # Più righe con aliquote diverse nello stesso anno formano un'unica media.
            totale, s = dal_1993.get(a.anno, (0.0, 0.0))
            dal_1993[a.anno] = (totale + valore, s + durata)
        if settimane_volute is not None and settimane >= settimane_volute:
            break
    if dal_1993:
        escluso, tolte = _esclusioni_b(dal_1993, pubblica)
        if tolte:
            somma -= escluso
            settimane -= tolte
            quante = tolte * 12 / 52 if pubblica else tolte
            numero = f"{round(quante, 1):g}".replace(".", ",")
            unita = ("mese escluso", "mesi esclusi") if pubblica else ("settimana esclusa", "settimane escluse")
            escluse = unita[0] if numero == "1" else unita[1]
            # Meno di 15 anni al 1992 vuol dire sempre sistema misto, nato dopo le norme del 1993 e 1994.
            fonte = ("artt. 1 e 2 D.Lgs. 373/1993, circ. INPDAP 1/1994; nel sistema misto applicazione dedotta: "
                     "confermare con l'INPS") if pubblica else "circ. INPS 86/1994, punto 2.2"
            avvisi.aggiungi(
                f"Quota B (decorrenza {anno_decorrenza}) — {numero} {escluse} dalla sola media "
                f"per valori bassi. Anzianità invariata ({fonte})."
            )
    if settimane <= 0:
        return 0.0, 0.0
    return somma / settimane * 52, settimane


def _mesi(settimane: float) -> int:
    """Mesi interi di servizio: settimane x 12 / 52, per difetto. Esempio: 625 settimane -> 144 mesi."""
    return int(settimane * 12 // 52)


def mesi_pubblici(caso: Caso) -> tuple[int, int, int]:
    """Mesi di servizio al 31/12/1992, al 31/12/1994 e alla fine del periodo retributivo.

    Fine del periodo: 31/12/1995 nel sistema misto, 31/12/2011 per chi aveva 18 anni al 1995.
    """
    fine = caso.settimane_al_2011 if caso.sistema == "retributivo" else caso.settimane_al_1995
    return _mesi(caso.settimane_al_1992), _mesi(caso.settimane_al_1994), _mesi(fine)


def _quote_pubbliche(
    caso: Caso, media_a: float, media_b: float, usate_b: float, anno_d: int, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi
) -> list[Quota] | None:
    """Quote A e B di CPDEL, CPS, CPI, CPUG e Stato (CTPS) con pubblici.py.

    Quota A sull'ultima retribuzione annua, quota B sulla media rivalutata. Se la tabella non ha
    la riga che serve, o i mesi sono incoerenti: nessun importo e un avviso, mai una stima.
    """
    m92, m94, m_fine = mesi_pubblici(caso)
    try:
        a, b = quote_pubbliche(m92, m94, m_fine, media_a, media_b, normativa.aliquote_pubbliche(caso.gestione),
                               normativa.tabella_lineare(caso.gestione))
    except ValueError as errore:
        avvisi.aggiungi(f"Quote retributive non calcolate ({caso.gestione}): {errore}")
        return None
    if b.aliquota > 0 and media_b <= 0:
        avvisi.aggiungi("Quote retributive non calcolate: mancano le retribuzioni per la media della quota B.")
        return None
    if max(media_a, media_b) > normativa.tetto_pensionabile(anno_d, ipotesi.inflazione_futura, Avvisi()):
        avvisi.aggiungi("Retribuzione oltre il tetto pensionabile: per le casse pubbliche non è applicato, da verificare.")
    mesi_a, mesi_b = min(m92, MESI_MASSIMI), min(m_fine, MESI_MASSIMI) - min(m92, MESI_MASSIMI)
    # Stato: la base della quota A è su 12 mensilità e la quota si paga anche a dicembre come tredicesima,
    # quindi in un anno vale 13/12. Così il programma, che divide sempre per 13, dà il mese giusto.
    annuo_a = a.importo_annuo * 13 / normativa.mensilita_quota_a(caso.gestione)
    return [
        Quota("A", mesi_a * 52 / 12, 52, media_a, annuo_a),
        Quota("B", mesi_b * 52 / 12, usate_b, media_b, b.importo_annuo),
    ]


def riduzione_legge_213(caso: Caso, quote: list[Quota], requisiti_entro_2023: bool, note: list[str]) -> float:
    """Riduzione annua di una pensione anticipata delle casse pubbliche (L. 213/2023, art. 1, c. 157-161).

    Si confronta il vecchio importo (quote A e B con 965/1965 o 16/1986) con il nuovo (aliquote
    dell'allegato II) e vale il minore, salvo requisiti entro il 2023 o 15 anni al 1995. Per i sanitari la
    riduzione cala di 1/36 al mese di posticipo. Scrive nelle note vecchio, nuovo e riduzione (al mese).
    """
    vecchio = quote[0].importo_annuo + quote[1].importo_annuo
    nuova_a, nuova_b = quote_legge_213(*mesi_pubblici(caso), quote[0].retribuzione_media, quote[1].retribuzione_media)
    nuovo = nuova_a.importo_annuo + nuova_b.importo_annuo
    mesi_al_1995 = _mesi(caso.settimane_al_1995)
    dovuto = importo_retributivo(
        vecchio, nuovo, True, requisiti_entro_2023, mesi_al_1995, caso.sanitario, caso.mesi_posticipo_sanitario
    )
    esenzione = " (non si applica: requisiti entro il 31/12/2023)" if requisiti_entro_2023 else (
        " (non si applica: almeno 15 anni al 31/12/1995)" if mesi_al_1995 >= MESI_SOGLIA_1995 else ""
    )
    sanitario = f" Sanitario: {caso.mesi_posticipo_sanitario} mesi di posticipo." if caso.sanitario else ""
    note.append(
        f"L. 213/2023, quote A+B al mese: vecchio importo {formatta_euro(vecchio / 13)}, nuovo importo "
        f"{formatta_euro(nuovo / 13)}, riduzione {formatta_euro((vecchio - dovuto) / 13)}{esenzione}.{sanitario}"
    )
    return vecchio - dovuto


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
    pubblica = normativa.tipo_gestione(caso.gestione) == "pubblici"
    if pubblica and (caso.settimane_al_1994 is None or caso.ultima_retribuzione_annua is None):
        avvisi.aggiungi(
            "Quote retributive non calcolate: indicare nel caso settimane_al_1994 e ultima_retribuzione_annua."
        )
        return None
    if not caso.retribuzioni:
        avvisi.aggiungi("Quote retributive non calcolate: mancano le retribuzioni dell'estratto conto.")
        return None

    anno_d = decorrenza.year
    # Solo gli anni della gestione del caso: le altre gestioni non hanno quote A e B qui.
    anni = [a for a in anni_di_lavoro(caso, decorrenza - timedelta(days=1)) if a.gestione == caso.gestione]

    # Settimane delle due quote, entro il massimo di 40 anni.
    settimane_a = min(caso.settimane_al_1992, SETTIMANE_MASSIME)
    fine_b = caso.settimane_al_2011 if caso.sistema == "retributivo" else caso.settimane_al_1995
    settimane_b = min(max(0.0, fine_b - caso.settimane_al_1992), SETTIMANE_MASSIME - settimane_a)

    # Quota A: ultime 260 settimane (autonomi 520); casse pubbliche: ultima retribuzione annua.
    if pubblica:
        media_a, usate_a = caso.ultima_retribuzione_annua, 52.0
    else:
        settimane_media_a = normativa.settimane_media(caso.gestione, "A", Avvisi())
        media_a, usate_a = retribuzione_media(anni, settimane_media_a, "A", anno_d, normativa, ipotesi, avvisi)
    # Circ. INPS 50 del 23/02/1993, §§ 4.1.1 e 4.1.2. L'anzianità al 1992 è quella
    # della singola gestione. Per il misto il periodo è nella circ. INPS 80/1996, §§ 10.1.3
    # e 10.2.3. L'esclusione dei valori bassi (circ. 86/1994) resta dedotta.
    if caso.settimane_al_1992 < SETTIMANE_15_ANNI:
        dal_1993 = [a for a in anni if a.anno >= 1993]
        if caso.gestione in ("FPLD", "ART", "COM"):
            volute_b = settimane_media_a + fsum(a.settimane for a in dal_1993)
            media_b, usate_b = retribuzione_media(
                anni, volute_b, "B", anno_d, normativa, ipotesi, avvisi, escludi_basse=True
            )
        else:
            media_b, usate_b = retribuzione_media(
                dal_1993, None, "B", anno_d, normativa, ipotesi, avvisi, escludi_basse=True, pubblica=True
            )
    else:
        settimane_media_b = normativa.settimane_media(caso.gestione, "B", avvisi)
        media_b, usate_b = retribuzione_media(anni, settimane_media_b, "B", anno_d, normativa, ipotesi, avvisi)

    if pubblica:
        return _quote_pubbliche(caso, media_a, media_b, usate_b, anno_d, normativa, ipotesi, avvisi)

    # Rendimento: 2% fino al tetto dell'anno di decorrenza, meno sulla parte che lo supera.
    tetto = normativa.tetto_pensionabile(anno_d, ipotesi.inflazione_futura, avvisi)
    per_anno_a = normativa.rendimento_annuo("A", media_a, tetto)
    per_anno_b = normativa.rendimento_annuo("B", media_b, tetto)
    return [
        Quota("A", settimane_a, usate_a, media_a, per_anno_a * settimane_a / 52),
        Quota("B", settimane_b, usate_b, media_b, per_anno_b * settimane_b / 52),
    ]
