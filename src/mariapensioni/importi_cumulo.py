"""Quote di FPLD, artigiani, commercianti e Gestione Separata in cumulo e in totalizzazione.

- Cumulo: ogni gestione calcola la sua quota con le proprie regole e i propri redditi, su tutti i
  suoi periodi, anche se coincidono con quelli di un'altra (L. 228/2012, art. 1, c. 245; circ.
  INPS 120/2013, § 3, e 140/2017, § 3).
- I 18 anni al 31/12/1995, che decidono il sistema, si contano su tutte le gestioni insieme,
  senza ripetere i mesi sovrapposti (c. 246). Esempio: 12 anni da dipendente e 8 da artigiano,
  tutti prima del 1996, fanno 20 anni: tutte e due le quote sono retributive fino al 2011.
- I 15 anni al 31/12/1992, che decidono la media della quota B, si contano nella singola gestione
  (circ. INPS 50/1993, § 4.1.2). Per il cumulo è dedotto dal c. 245: se incide, lo dice un avviso.
- Totalizzazione: quote contributive, anche per gli anni prima del 1996, con le regole
  dell'opzione (art. 4, c. 2, D.Lgs. 42/2006, D.Lgs. 180/1997). Se i soli contributi di una
  gestione danno una pensione autonoma alla decorrenza, la sua quota segue il sistema di quella
  gestione (circ. INPS 69/2006, § 9.1). L'interessato può chiedere il contributivo, se più favorevole
  (scheda INPS sulla totalizzazione): l'avvertenza riporta entrambe le cifre.
"""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from math import isfinite

from .avvisi import Avvisi, elenca_anni
from .contributivo import CalcoloContributivo, calcola_contributivo
from .date_utils import eta_in_mesi, formatta_euro
from .diritto import con_integrazione, importo_misto
from .import_estratto import SETTIMANE_ANNO
from .modelli import SETTIMANE_18_ANNI, AnnoRetributivo, Caso, INIZIO_CONTRIBUTIVO, Ipotesi
from .normativa import Normativa
from .opzione import avvertenze_opzione


# Gestioni calcolate, nell'ordine in cui si mostrano, con il nome da scrivere nei resoconti.
NOMI_QUOTE = {"FPLD": "FPLD", "ART": "artigiani", "COM": "commercianti", "GS": "GS"}
AUTONOMI = ("ART", "COM")


@dataclass(frozen=True)
class QuotaGestione:
    gestione: str  # FPLD, ART, COM o GS
    sistema: str  # contributivo, misto o retributivo
    annua: float  # lordo annuo

    @property
    def nome(self) -> str:
        return NOMI_QUOTE[self.gestione]


@dataclass(frozen=True)
class ImportoCumulo:
    # I quattro campi FPLD e GS ripetono l'elenco `quote`: restano per chi legge già il JSON.
    # Valgono None se la gestione non c'è.
    quota_fpld_annua: float | None
    sistema_fpld: str | None
    quota_gs_annua: float | None
    sistema_gs: str | None
    lordo_annuo: float
    lordo_mensile_13: float
    avvisi: tuple[str, ...]
    # Conserva i conteggi già eseguiti per il dettaglio annuale del PDF e del JSON.
    dettaglio_contributivo: tuple[CalcoloContributivo, ...] = ()
    quote: tuple[QuotaGestione, ...] = ()  # una per gestione, nell'ordine di NOMI_QUOTE
    integrato: float | None = None  # al mese, con l'integrazione al minimo


SETTIMANE_15_ANNI = 780


@dataclass(kw_only=True)
class PosizioneInCumulo(Caso):
    """I contributi di una sola gestione. Il sistema però dipende da tutte le gestioni insieme."""

    settimane_al_1995_totali: float = 0

    @property
    def sistema(self) -> str:
        if self.gestione == "GS" or self.contributivo_integrale:
            return "contributivo"
        if self.settimane_al_1995_totali >= SETTIMANE_18_ANNI:
            return "retributivo"  # anche se in questa gestione si è iniziato dopo il 1995
        return "contributivo" if self.contributivo_puro else "misto"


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


def settimane_totali_al_1995(settimane: dict[str, Counter], mesi: dict[str, set[int]]) -> float:
    """Settimane al 31/12/1995 di tutte le gestioni, contando una volta sola i mesi in comune.

    Esempio: 1990 con 52 settimane da dipendente e 52 da commerciante. I mesi in comune sono 12,
    cioè 52 settimane: 52 + 52 - 52 = 52.
    """
    totale = 0.0
    for anno in {a for s in settimane.values() for a in s if a <= 1995}:
        presenti = [m for elenco in mesi.values() for m in elenco if m // 12 == anno]
        comuni = len(presenti) - len(set(presenti))
        somma = sum(s[anno] for s in settimane.values())
        totale += min(somma - comuni * SETTIMANE_ANNO / 12, SETTIMANE_ANNO) if comuni else somma
    return totale


def _posizione(caso: Caso, gestione: str, mesi: set[int], righe: list[AnnoRetributivo],
               settimane: Counter, totali_al_1995: float) -> PosizioneInCumulo:
    proprie = [r for r in righe if r.gestione == gestione]

    def fino(anno):
        return sum(n for a, n in settimane.items() if a <= anno)

    anno, mese = divmod(min(mesi), 12)
    return PosizioneInCumulo(sesso=caso.sesso, data_nascita=caso.data_nascita, gestione=gestione,
                settimane_al_1995_totali=totali_al_1995,
                data_riferimento=caso.data_riferimento, primo_contributo=date(anno, mese + 1, 1),
                settimane_totali=sum(settimane.values()), settimane_al_1992=fino(1992),
                settimane_al_1995=fino(1995), settimane_al_2011=fino(2011),
                retribuzioni=proprie, settimane_annue_future=0)


def problemi_importazione(caso: Caso, *, includi_altre: bool) -> str:
    """Un totale annuo positivo può coprire solo parte dei periodi importati.

    `includi_altre`: controlla anche FPLD, artigiani e commercianti, non solo la Gestione Separata.
    """
    problemi = []
    if includi_altre:
        disoccupazione = set(caso.anni_disoccupazione_fpld)
        altri = set(caso.anni_incompleti_cumulo) - disoccupazione
        if disoccupazione:
            problemi.append(f"FPLD {elenca_anni(disoccupazione)}: disoccupazione senza retribuzione.")
        if altri:
            problemi.append(f"FPLD {elenca_anni(altri)}: completare retribuzioni e settimane.")
        if caso.anni_incompleti_autonomi:
            problemi.append(f"Artigiani o commercianti {elenca_anni(set(caso.anni_incompleti_autonomi))}: "
                            "completare redditi e settimane.")
    if caso.anni_incompleti_gs:
        problemi.append(f"GS {elenca_anni(set(caso.anni_incompleti_gs))}: verificare mesi, reddito, contributi e aliquota.")
    return " ".join(problemi)


def _pensione_autonoma(p: Caso, decorrenza: date, normativa: Normativa) -> bool:
    """I soli contributi di questa gestione bastano, alla decorrenza, per la vecchiaia o l'anticipata ordinaria?"""
    eta = eta_in_mesi(p.data_nascita, decorrenza)
    for codice in ("vecchiaia", "anticipata"):
        validi = [x for x in normativa.prestazioni[codice].periodi if x.dal <= decorrenza]
        if not validi:
            continue
        regola = max(validi, key=lambda x: x.dal)
        eta_ok = not regola.eta or eta >= regola.eta[p.sesso].in_mesi
        if eta_ok and p.settimane_totali >= regola.contributi[p.sesso].in_settimane:
            return True
    return False


def _in_totalizzazione(p: PosizioneInCumulo, decorrenza: date, normativa: Normativa, ipotesi: Ipotesi,
                       avvisi: Avvisi) -> PosizioneInCumulo:
    """Sceglie il sistema della quota di una gestione e spiega nelle avvertenze il motivo."""
    if p.sistema == "contributivo":
        return p
    nome = NOMI_QUOTE[p.gestione]
    dove = "nel FPLD" if p.gestione == "FPLD" else f"nella gestione {nome}"
    contributivo = replace(p, opzione_contributiva=True)
    if _pensione_autonoma(p, decorrenza, normativa):
        # Solo per confronto: il programma non sceglie da solo l'importo maggiore.
        altro = calcola_contributivo(contributivo, decorrenza, normativa, ipotesi, Avvisi()).importo_annuo
        avvisi.aggiungi(f"Totalizzazione: quota {nome} con il sistema {p.sistema}, perché i soli contributi {nome} "
                        "danno una pensione autonoma (circ. INPS 69/2006, § 9.1). Se più favorevole si può chiedere "
                        f"il contributivo: la quota {nome} sarebbe {formatta_euro(altro)} l'anno.")
        return p
    if p.contributivo_puro:
        return contributivo  # iniziata dopo il 1995: non ci sono anni vecchi da spiegare
    avvisi.aggiungi(f"Totalizzazione: quota {nome} tutta contributiva, anche per gli anni prima del 1996 "
                    "(art. 4, c. 2, D.Lgs. 42/2006).")
    if p.settimane_totali >= SETTIMANE_15_ANNI:
        avvisi.aggiungi(f"Totalizzazione: con almeno 15 anni {dove} verificare le deroghe del D.Lgs. 503/1992. "
                        f"Se danno diritto alla vecchiaia, la quota {nome} segue il suo sistema.")
    if p.gestione in AUTONOMI and any(r.anno <= 1990 for r in p.retribuzioni):
        avvisi.aggiungi(f"Totalizzazione, {nome}: fino al 30/6/1990 i contributi erano in tutto o in parte fissi. Si usano i "
                        "redditi dell'estratto con l'aliquota del 12%: controllare i redditi con l'INPS.")
    for testo in avvertenze_opzione(p, normativa):
        avvisi.aggiungi(testo if p.gestione == "FPLD" else f"Quota {nome}. {testo}")
    return contributivo


def _avvisi_autonomi(posizioni: dict[str, PosizioneInCumulo], avvisi: Avvisi, istituto: str) -> None:
    """Punti da confermare quando ci sono artigiani o commercianti."""
    totalizzazione = istituto == "totalizzazione"
    retributive = [p for g, p in posizioni.items() if g != "GS"]
    totali_1995 = retributive[0].settimane_al_1995_totali
    # I mesi interi e le settimane possono differire di poco: vicino alla soglia serve l'ECOCERT.
    con_sistema_proprio = any(p.sistema != "contributivo" for p in retributive)
    if con_sistema_proprio and len(retributive) > 1 and abs(totali_1995 - SETTIMANE_18_ANNI) <= SETTIMANE_ANNO / 6:
        avvisi.aggiungi(f"Al 31/12/1995 risultano {totali_1995:.0f} settimane in tutte le gestioni, vicino alle "
                        f"{SETTIMANE_18_ANNI} che decidono il sistema di calcolo: controllare l'ECOCERT.")
    # Per la pensione nella gestione autonoma la circolare 50/1993 è esplicita: nessun avviso.
    if istituto != "autonoma" and con_sistema_proprio and len(retributive) > 1 and sum(p.settimane_al_1992 for p in retributive) >= SETTIMANE_15_ANNI and any(
        0 < p.settimane_al_1992 < SETTIMANE_15_ANNI for p in retributive
    ):
        avvisi.aggiungi("Quota B: i 15 anni al 31/12/1992 sono contati in ogni gestione da sola (circ. INPS 50/1993, "
                        "§ 4.1.2). " + ("Per la totalizzazione è dedotto" if totalizzazione else
                                          "Per il cumulo è dedotto dall'art. 1, c. 245, L. 228/2012")
                        + ": confermare con l'INPS.")
    if "FPLD" in posizioni:
        if istituto == "cumulo":  # qui c'è anche la Gestione Separata
            avvisi.aggiungi("Con lavoro dipendente e autonomo verificare anche la pensione nella gestione autonoma "
                            "(art. 16 L. 233/1990), senza la Gestione Separata: qui non calcolata.")
        if totalizzazione:
            avvisi.aggiungi("Totalizzazione: per la pensione autonoma si contano i soli contributi della singola gestione "
                            "(circ. INPS 69/2006, § 9.1), senza sommare lavoro dipendente e autonomo: confermare con l'INPS.")


def _quota(p: PosizioneInCumulo, decorrenza: date, normativa: Normativa, ipotesi: Ipotesi,
           avvisi: Avvisi) -> tuple[QuotaGestione, CalcoloContributivo]:
    """Quota annua di una gestione: solo contributiva, oppure quote A e B più quella contributiva."""
    if p.sistema == "contributivo":
        contributiva = calcola_contributivo(p, decorrenza, normativa, ipotesi, avvisi)
        return QuotaGestione(p.gestione, p.sistema, contributiva.importo_annuo), contributiva
    _, contributiva, quote = importo_misto(p, decorrenza, normativa, ipotesi, avvisi)
    if not quote or any(q.settimane and not q.settimane_media for q in quote):
        raise ValueError(f"Retribuzioni {p.gestione} insufficienti per le quote A e B.")
    annua = sum(q.importo_annuo for q in quote) + contributiva.importo_annuo
    return QuotaGestione(p.gestione, p.sistema, annua), contributiva


def calcola_importo(caso: Caso, righe: list[AnnoRetributivo], mesi: dict[str, set[int]],
                    decorrenza: date, normativa: Normativa, ipotesi: Ipotesi,
                    *, istituto: str = "cumulo") -> ImportoCumulo:
    """Quote annue e totale. `mesi`: mesi di ogni gestione presente (anno x 12 + mese - 1)."""
    # istituto: "cumulo", "autonoma" (pensione nella gestione autonoma, stesse quote) o "totalizzazione".
    totalizzazione = istituto == "totalizzazione"
    dove = "nella gestione autonoma" if istituto == "autonoma" else f"in {istituto}"
    if caso.contributivo_integrale:
        raise ValueError("Verificare l'opzione contributiva o il computo già indicato.")
    if any(p.al >= decorrenza or p.dal < caso.data_nascita for p in caso.periodi):
        raise ValueError("Verificare i periodi rispetto a nascita e decorrenza.")
    if "GS" in mesi and min(mesi["GS"]) // 12 < INIZIO_CONTRIBUTIVO.year:
        raise ValueError("GS prima del 1996: riscatti non gestiti nel calcolo in cumulo e totalizzazione.")
    problemi = problemi_importazione(caso, includi_altre=True)
    if problemi:
        raise ValueError(problemi)
    if any(r.gestione not in mesi for r in righe):
        raise ValueError("Retribuzioni di una gestione senza periodi.")
    gestioni = [g for g in NOMI_QUOTE if g in mesi]
    settimane = {g: verifica_anni(g, mesi[g], [r for r in righe if r.gestione == g]) for g in gestioni}
    totali_al_1995 = settimane_totali_al_1995(settimane, mesi)
    posizioni = {g: _posizione(caso, g, mesi[g], righe, settimane[g], totali_al_1995) for g in gestioni}
    avvisi = Avvisi()
    # Cumulo e gestione autonoma: la pensione è una sola e il minimo si confronta con il totale. Serve una quota retributiva di FPLD,
    # artigiani o commercianti (art. 6 D.L. 463/1983; per il cumulo circ. INPS 140/2017, § 5.2).
    # Con il solo contributivo non spetta (art. 1, c. 16, L. 335/1995).
    integrabile = not totalizzazione and any(p.sistema != "contributivo" for p in posizioni.values())
    avvisi.aggiungi("Stima su periodi mensili." + (
        "" if integrabile else " L'integrazione al minimo non è inclusa." if totalizzazione else
        " Contributiva: l'integrazione al minimo non spetta."))
    if decorrenza > caso.data_riferimento and (caso.settimane_annue_future > 0 or caso.retribuzione_annua_futura > 0):
        avvisi.aggiungi(f"La stima {dove} usa solo i contributi già presenti. Esclusi i versamenti futuri.")
    if totalizzazione:
        if ipotesi.data_elaborazione.year != decorrenza.year:
            avvisi.aggiungi("Totalizzazione: rivalutazione fino al 31/12 prima della decorrenza (art. 2, c. 2, D.Lgs. "
                            "180/1997). L'art. 4 del D.Lgs. 42/2006 indica la domanda: confermare con l'INPS.")
        posizioni = {g: _in_totalizzazione(p, decorrenza, normativa, ipotesi, avvisi) for g, p in posizioni.items()}
    if any(g in posizioni for g in AUTONOMI):
        _avvisi_autonomi(posizioni, avvisi, istituto)
    # Con più quote retributive l'avviso sulla quota B deve dire di quale gestione parla.
    con_quota_b = [g for g, p in posizioni.items() if p.sistema != "contributivo"]
    quote, dettaglio = [], []
    for g, p in posizioni.items():
        propri = Avvisi()
        quota, contributiva = _quota(p, decorrenza, normativa, ipotesi, propri)
        avvisi.unisci(propri, lambda testo: testo.replace("Quota B (", f"Quota B {NOMI_QUOTE[g]} (", 1)
                      if len(con_quota_b) > 1 else testo)
        quote.append(quota)
        dettaglio.append(contributiva)
    totale = sum(q.annua for q in quote)
    if not isfinite(totale) or min(q.annua for q in quote) <= 0:
        raise ValueError("Verificare gli imponibili e le aliquote delle gestioni.")
    integrato = None
    if integrabile:
        propri = Avvisi()
        minimo = normativa.trattamento_minimo(decorrenza.year, propri)
        if totale / 13 < minimo:
            integrato, nota = con_integrazione(totale / 13, minimo, ipotesi)
            avvisi.unisci(propri, lambda testo: testo)
            avvisi.aggiungi(nota)
    per_gestione = {q.gestione: q for q in quote}
    fpld, gs = per_gestione.get("FPLD"), per_gestione.get("GS")
    return ImportoCumulo(
        fpld.annua if fpld else None, fpld.sistema if fpld else None,
        gs.annua if gs else None, gs.sistema if gs else None,
        totale, totale / 13, tuple(avvisi), tuple(dettaglio), tuple(quote), integrato)
