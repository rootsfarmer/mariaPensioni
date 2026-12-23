"""Punto di ingresso del motore: dalla posizione dell'assistito agli esiti per prestazione."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

from .avvisi import Avvisi, elenca_anni
from .computo import computo_pertinente, condizioni_mancanti
from .cumulo import EsitoCumulo, _normalizza_gestione, controlla_anni_fpld, problema_dati_gs, valuta_cumulo
from .date_utils import eta_in_mesi
from .errori import ErroreConDettagli
from .diritto import EsitoPrestazione, verifica_prestazione
from .modelli import Caso, Ipotesi
from .normativa import Normativa
from .verifiche import Verifica, elenca_verifiche, nota_superata_da_vecchiaia

ORDINE_PRESTAZIONI = ("vecchiaia", "anticipata", "anticipata_contributiva", "vecchiaia_contributiva")

# Avvisi sempre presenti per CPDEL, CPS, CPI, CPUG e CTPS (vedi retributivo.py e pubblici.py).
AVVISI_PUBBLICI = (
    "Casse pubbliche: coefficienti di rivalutazione da verificare per le casse pubbliche (usati quelli del FPLD).",
    "Casse pubbliche: la vecchiaia può decorrere dal giorno dopo il compleanno o la cessazione, non dal primo del mese: "
    "da verificare.",
    "Casse pubbliche: aliquota di computo 33% (art. 1, c. 10, L. 335/1995) da verificare per queste casse.",
)

# Solo CPDEL, CPS, CPI e CPUG.
AVVISI_LEGGE_213 = (
    "Casse pubbliche: 2 per cento dopo il 1995 con la L. 213/2023 da verificare.",
    "Casse pubbliche: aliquote dei mesi ricavate dalla curva delle tabelle per anni interi (scarto di qualche millesimo).",
)
# Solo Stato (CTPS).
AVVISI_STATO = (
    "Stato: calcolo per i dipendenti civili (scuola, ministeri); militari e forze di polizia hanno regole proprie.",
    "Stato: 2 per cento per il 1995 con meno di 15 anni di servizio (art. 2, c. 19, L. 335/1995) da confrontare con un atto INPS.",
    "Stato: ultima_retribuzione_annua va indicata su 12 mensilità, senza tredicesima e con il 18% già aggiunto "
    "sulle voci che lo prevedono.",
    "Stato, personale della scuola: la pensione decorre dal 1 settembre se i requisiti si maturano entro il 31 dicembre "
    "(art. 59, c. 9, L. 449/1997): le date del resoconto non ne tengono conto.",
)

AVVERTENZA = (
    "Simulazione indicativa basata sui dati inseriti e sulle tabelle normative del programma. "
    "Requisiti e importi definitivi sono stabiliti dall'INPS."
)


@dataclass
class Risultato:
    caso: Caso
    ipotesi: Ipotesi
    esiti: list[EsitoPrestazione]
    verifiche: list[Verifica]
    avvisi: list[str]
    aggiornamenti_tabelle: dict[str, date]
    avvertenza: str = AVVERTENZA
    eta_alla_elaborazione_mesi: int = 0  # età dell'assistito, in mesi compiuti
    anonimo: bool = False  # True: tolti nome e date di nascita (vedi anonimo.py)
    # Gli stessi esiti con il computo nella Gestione Separata, quando è possibile (per confronto).
    esiti_computo: list[EsitoPrestazione] = field(default_factory=list)
    # Il cumulo può includere anche le due quote e il totale.
    esiti_cumulo: list[EsitoCumulo] = field(default_factory=list)
    anni_fpld_da_verificare: list[int] = field(default_factory=list)

    def avviso_stima_ordinaria(self) -> str:
        if not self.anni_fpld_da_verificare:
            return ""
        anni = elenca_anni(set(self.anni_fpld_da_verificare))
        return f"Stima ordinaria da verificare. Controllare periodi, settimane e retribuzioni FPLD {anni}."


def _caso_con_sigle(caso: Caso) -> Caso:
    """Usa gli stessi codici per le quote ordinarie, il computo e il cumulo.

    Un'etichetta ambigua resta tale. I nomi delle casse pubbliche, non gestite
    dal cumulo, non vengono sostituiti. Il caso consegnato dall'utente resta intatto.
    """
    def sigla(nome):
        codice = _normalizza_gestione(nome)
        return codice if codice in {"FPLD", "GS", "ART", "COM"} else nome

    def con_sigla(riga):
        codice = sigla(riga.gestione) if riga.gestione else None
        return replace(riga, gestione=codice) if codice != riga.gestione else riga

    return replace(caso, gestione=sigla(caso.gestione),
                   retribuzioni=[con_sigla(r) for r in caso.retribuzioni],
                   contributi_per_anno=[con_sigla(r) for r in caso.contributi_per_anno])


def _fino_all_estratto(caso: Caso) -> tuple[Caso, set[int]]:
    """Toglie le righe degli anni successivi all'estratto e restituisce quali anni erano.

    Il futuro si indica con i campi appositi. Se le righe restassero, il calcolo non le
    userebbe ma i controlli su periodi e gestioni potrebbero sospendere un importo corretto.
    """
    ultimo = caso.data_riferimento.year
    oltre = {x.anno for x in (*caso.retribuzioni, *caso.contributi_per_anno) if x.anno > ultimo}
    if not oltre:
        return caso, oltre
    return replace(caso, retribuzioni=[x for x in caso.retribuzioni if x.anno <= ultimo],
                   contributi_per_anno=[x for x in caso.contributi_per_anno if x.anno <= ultimo]), oltre


def simula(caso: Caso, ipotesi: Ipotesi | None = None, normativa: Normativa | None = None) -> Risultato:
    caso, oltre = _fino_all_estratto(_caso_con_sigle(caso))
    ipotesi = ipotesi or Ipotesi()
    normativa = normativa or Normativa()
    avvisi = Avvisi()

    if not normativa.gestione_supportata(caso.gestione):
        ammesse = ", ".join(normativa.gestioni_supportate())
        raise ErroreConDettagli(f"Gestione {caso.gestione} non ancora supportata: si calcolano {ammesse}.",
                               f"Gestione non ancora supportata. Gestione da scegliere fra {ammesse}.")
    if caso.gestione == "GS" and not caso.contributivo_puro and not caso.periodi:
        raise ValueError(
            "Gestione Separata con contributi prima del 1996 (in altre gestioni): indicare come "
            "gestione del caso quella dei contributi più vecchi; il computo nella Gestione Separata "
            "il programma lo calcola da sé per il confronto."
        )
    pubblica = normativa.tipo_gestione(caso.gestione) == "pubblici"
    if pubblica:
        for testo in AVVISI_PUBBLICI + (AVVISI_LEGGE_213 if normativa.vale_legge_213(caso.gestione) else AVVISI_STATO):
            avvisi.aggiungi(testo)
    if normativa.aliquote_da_verificare(caso.gestione):
        avvisi.aggiungi(
            "Commercianti: per il montante si usa l'aliquota IVS (24% dal 2018), senza l'aliquota "
            "aggiuntiva per l'indennizzo di cessazione dell'attività; da verificare su fonte ufficiale."
        )
    for nota in caso.note_importazione:
        avvisi.aggiungi(nota)
    if (
        caso.settimane_figurative_malattia == 0
        and caso.settimane_figurative_disoccupazione == 0
        and caso.settimane_figurative_altra_disoccupazione == 0
    ):
        avvisi.aggiungi(
            "Nessuna settimana figurativa per disoccupazione o malattia indicata: "
            "controllare l'estratto conto, incidono sulla pensione anticipata."
        )

    # 1. Per ogni prestazione: requisiti, data di maturazione, decorrenza, importo.
    problema_gs = problema_dati_gs(caso) if caso.periodi and (
        caso.gestione == "GS" or caso.computo_gs or computo_pertinente(caso)
    ) else ""
    esiti = _esiti(caso, normativa, ipotesi, avvisi, problema_gs)
    senza_dati, incoerenti = controlla_anni_fpld(caso)
    if senza_dati:
        avvisi.aggiungi(
            f"FPLD {elenca_anni(senza_dati)}: retribuzioni o settimane da completare. "
            "La stima ordinaria può essere inferiore al dovuto."
        )
    if incoerenti:
        avvisi.aggiungi(f"FPLD {elenca_anni(incoerenti)}: controllare i periodi sovrapposti o le settimane "
                        "non coerenti con i mesi dichiarati. La stima ordinaria può risentirne.")
    if oltre:
        avvisi.aggiungi(f"Dati del {elenca_anni(oltre)} successivi alla data dell'estratto: non calcolati. Aggiornare "
                        "data_riferimento oppure usare retribuzione_annua_futura e settimane_annue_future.")
    # 2. Domande da fare all'assistito e controlli da eseguire (solo quelli che servono).
    verifiche = elenca_verifiche(caso, esiti)
    # 3. Computo nella Gestione Separata: se è possibile, si rifà tutto il calcolo per confronto.
    esiti_computo: list[EsitoPrestazione] = []
    if pubblica and computo_pertinente(caso):
        verifiche.append(Verifica(
            "Computo nella Gestione Separata",
            "Contributi anche nella Gestione Separata: il computo non è calcolato per le casse pubbliche, da verificare.",
            norma="art. 3 DM 282/1996",
        ))
    if computo_pertinente(caso) and not caso.computo_gs and not pubblica:
        mancanti = condizioni_mancanti(caso)
        if mancanti:
            verifiche.append(Verifica(
                "Computo nella Gestione Separata",
                "Non possibile alla data dell'estratto: " + "; ".join(mancanti) + ".",
                norma="art. 3 DM 282/1996",
            ))
        else:
            esiti_computo = _esiti(replace(caso, computo_gs=True), normativa, ipotesi, avvisi, problema_gs)
            verifiche.append(Verifica(
                "Computo nella Gestione Separata",
                "Computo sospeso. " + (problema_gs or "Controllare la gestione principale negli avvisi.")
                if not esiti_computo else
                "Possibile: il confronto è nella sezione del computo. Tutti i contributi si calcolano "
                "con il contributivo e si accede anche alle pensioni a 64 e 71 anni; la scelta è "
                "irrevocabile. " + ("Per il cumulo consultare le quote nella sezione dedicata." if caso.periodi else
                "Il calcolo senza computo comprende solo la gestione del caso: le altre "
                "darebbero in più una quota con il cumulo o una pensione supplementare, non ancora calcolate."),
                norma="art. 3 DM 282/1996; msg. INPS 219/2013, punto 7",
            ))
    return Risultato(
        caso=caso,
        ipotesi=ipotesi,
        esiti=esiti,
        verifiche=verifiche,
        avvisi=avvisi.come_lista(),
        aggiornamenti_tabelle=normativa.aggiornamenti
        | ({"casse pubbliche (tabelle 965/1965, 16/1986 e 1092/1973, finestre)": normativa.aggiornato_pubblici} if pubblica else {}),
        eta_alla_elaborazione_mesi=eta_in_mesi(caso.data_nascita, ipotesi.data_elaborazione),
        esiti_computo=esiti_computo,
        anni_fpld_da_verificare=sorted(senza_dati | incoerenti),
        esiti_cumulo=valuta_cumulo(caso, normativa, ipotesi.data_elaborazione, ipotesi) if caso.periodi else [],
    )


def _esiti(caso: Caso, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi,
           problema_gs: str) -> list[EsitoPrestazione]:
    """Verifica di tutte le prestazioni, nell'ordine del resoconto."""
    if caso.periodi and any(
        (r.gestione or caso.gestione) == caso.gestione and r.aliquota is not None
        and (type(r.aliquota) not in (int, float) or not 0 < r.aliquota <= 100)
        for r in caso.retribuzioni
    ):
        avvisi.aggiungi("Calcolo ordinario sospeso. Verificare le aliquote della gestione principale.")
        return []
    # Con periodi espliciti una GS incompleta non deve bloccare la verifica del cumulo.
    if caso.periodi and (caso.gestione == "GS" or caso.computo_gs):
        if caso.gestione == "GS" and not caso.contributivo_puro:
            avvisi.aggiungi("Per la simulazione ordinaria indicare come principale la gestione anteriore al 1996.")
            return []
        if problema_gs:
            avvisi.aggiungi(("Computo sospeso. " if caso.computo_gs else "Calcolo GS sospeso. ") + problema_gs)
            return []
    esiti = [
        verifica_prestazione(caso, normativa.prestazioni[codice], normativa, ipotesi, avvisi)
        for codice in ORDINE_PRESTAZIONI
        if codice in normativa.prestazioni
    ]
    # Segnala le anticipate che arriverebbero dopo la vecchiaia.
    nota_superata_da_vecchiaia(esiti)
    return esiti
