"""Quote in cumulo FPLD e Gestione Separata (circolare INPS 140/2017, §3)."""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from math import isfinite

from .avvisi import Avvisi, elenca_anni
from .contributivo import CalcoloContributivo, calcola_contributivo
from .diritto import importo_misto
from .import_estratto import SETTIMANE_ANNO
from .modelli import AnnoRetributivo, Caso, INIZIO_CONTRIBUTIVO, Ipotesi
from .normativa import Normativa


@dataclass(frozen=True)
class ImportoCumulo:
    quota_fpld_annua: float
    sistema_fpld: str
    quota_gs_annua: float
    sistema_gs: str
    lordo_annuo: float
    lordo_mensile_13: float
    avvisi: tuple[str, ...]
    # Conserva i conteggi già eseguiti per il dettaglio annuale del PDF e del JSON.
    dettaglio_contributivo: tuple[CalcoloContributivo, ...] = ()


def _positivo(x):
    return type(x) in (float, int) and isfinite(x) and x > 0


def settimane_coerenti(numero_mesi: int, settimane: float) -> bool:
    # Confrontare direttamente i due estremi: sottraendo settimane frazionarie
    # uno scarto di un mese esatto può risultare appena sotto la soglia.
    minimo = (numero_mesi - 1) * SETTIMANE_ANNO / 12
    massimo = (numero_mesi + 1) * SETTIMANE_ANNO / 12
    return minimo < settimane < massimo and settimane <= SETTIMANE_ANNO + 0.01


def verifica_anni(gestione: str, mesi: set[int], proprie: list[AnnoRetributivo]) -> Counter:
    # I mesi comuni alle due gestioni restano in entrambe le quote.
    attesi = Counter(m // 12 for m in mesi)
    settimane = Counter()
    for r in proprie:
        if r.anno not in attesi:
            raise ValueError(f"{gestione} {r.anno}: retribuzione senza periodo corrispondente.")
        if not _positivo(r.imponibile) or not _positivo(r.settimane):
            raise ValueError(f"{gestione} {r.anno}: retribuzione o settimane mancanti o non valide.")
        if gestione == "GS" or r.aliquota is not None:
            if not _positivo(r.aliquota) or r.aliquota > 100:
                raise ValueError(f"{gestione} {r.anno}: indicare l'aliquota di computo in percentuale.")
        settimane[r.anno] += r.settimane
    for anno, numero in sorted(attesi.items()):
        if anno not in settimane:
            raise ValueError(f"{gestione}: manca la retribuzione del {anno}.")
        if not settimane_coerenti(numero, settimane[anno]):
            raise ValueError(f"{gestione} {anno}: settimane non coerenti con i mesi dichiarati.")

    return settimane


def _posizione(caso: Caso, gestione: str, mesi: set[int], righe: list[AnnoRetributivo]) -> Caso:
    proprie = [r for r in righe if r.gestione == gestione]
    settimane = verifica_anni(gestione, mesi, proprie)

    def fino(anno):
        return sum(n for a, n in settimane.items() if a <= anno)

    anno, mese = divmod(min(mesi), 12)
    return Caso(sesso=caso.sesso, data_nascita=caso.data_nascita, gestione=gestione,
                data_riferimento=caso.data_riferimento, primo_contributo=date(anno, mese + 1, 1),
                settimane_totali=sum(settimane.values()), settimane_al_1992=fino(1992),
                settimane_al_1995=fino(1995), settimane_al_2011=fino(2011),
                retribuzioni=proprie, settimane_annue_future=0)


def problemi_importazione(caso: Caso, *, includi_fpld: bool) -> str:
    """Un totale annuo positivo può coprire solo parte dei periodi importati."""
    problemi = []
    if includi_fpld:
        disoccupazione = set(caso.anni_disoccupazione_fpld)
        altri = set(caso.anni_incompleti_cumulo) - disoccupazione
        if disoccupazione:
            problemi.append(f"FPLD {elenca_anni(disoccupazione)}: disoccupazione senza retribuzione.")
        if altri:
            problemi.append(f"FPLD {elenca_anni(altri)}: completare retribuzioni e settimane.")
    if caso.anni_incompleti_gs:
        problemi.append(f"GS {elenca_anni(set(caso.anni_incompleti_gs))}: verificare mesi, reddito, contributi e aliquota.")
    return " ".join(problemi)


def calcola_importo(caso: Caso, righe: list[AnnoRetributivo], mesi: dict[str, set[int]],
                    decorrenza: date, normativa: Normativa, ipotesi: Ipotesi) -> ImportoCumulo:
    if caso.contributivo_integrale:
        raise ValueError("Verificare l'opzione contributiva o il computo già indicato.")
    if any(p.al >= decorrenza or p.dal < caso.data_nascita for p in caso.periodi):
        raise ValueError("Verificare i periodi rispetto a nascita e decorrenza.")
    if min(mesi["GS"]) // 12 < INIZIO_CONTRIBUTIVO.year:
        raise ValueError("GS prima del 1996: riscatti non gestiti nel calcolo in cumulo.")
    problemi = problemi_importazione(caso, includi_fpld=True)
    if problemi:
        raise ValueError(problemi)
    # Senza GS ante 1996 l'anzianità complessiva a quella data è tutta nel FPLD.
    f = _posizione(caso, "FPLD", mesi["FPLD"], righe)
    g = _posizione(caso, "GS", mesi["GS"], righe)
    avvisi = Avvisi()
    avvisi.aggiungi("Stima su periodi mensili. L'integrazione al minimo non è inclusa.")
    if decorrenza > caso.data_riferimento and (caso.settimane_annue_future > 0 or caso.retribuzione_annua_futura > 0):
        avvisi.aggiungi("La stima in cumulo usa solo i contributi già presenti. Esclusi i versamenti futuri.")
    if f.contributivo_puro:
        contributiva = calcola_contributivo(f, decorrenza, normativa, ipotesi, avvisi)
        fpld = contributiva.importo_annuo
    else:
        _, contributiva, quote = importo_misto(f, decorrenza, normativa, ipotesi, avvisi)
        if not quote or any(q.settimane and not q.settimane_media for q in quote):
            raise ValueError("Retribuzioni FPLD insufficienti per le quote A e B.")
        fpld = sum(q.importo_annuo for q in quote) + contributiva.importo_annuo
    separata = calcola_contributivo(g, decorrenza, normativa, ipotesi, avvisi)
    gs = separata.importo_annuo
    totale = fpld + gs
    if not isfinite(totale) or min(fpld, gs) <= 0:
        raise ValueError("Verificare gli imponibili e le aliquote delle due gestioni.")
    return ImportoCumulo(fpld, f.sistema, gs, g.sistema, totale, totale / 13, tuple(avvisi),
                         (contributiva, separata))
