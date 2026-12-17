"""Punto di ingresso del motore: dalla posizione dell'assistito agli esiti per prestazione."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .avvisi import Avvisi
from .date_utils import eta_in_mesi
from .diritto import EsitoPrestazione, verifica_prestazione
from .modelli import Caso, Ipotesi
from .normativa import Normativa
from .verifiche import Verifica, elenca_verifiche, nota_superata_da_vecchiaia

ORDINE_PRESTAZIONI = ("vecchiaia", "anticipata", "anticipata_contributiva", "vecchiaia_contributiva")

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


def simula(caso: Caso, ipotesi: Ipotesi | None = None, normativa: Normativa | None = None) -> Risultato:
    ipotesi = ipotesi or Ipotesi()
    normativa = normativa or Normativa()
    avvisi = Avvisi()

    if not normativa.gestione_supportata(caso.gestione):
        raise ValueError(
            f"Gestione {caso.gestione} non ancora supportata: si calcolano "
            f"{', '.join(normativa.gestioni_supportate())}."
        )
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
    esiti = [
        verifica_prestazione(caso, normativa.prestazioni[codice], normativa, ipotesi, avvisi)
        for codice in ORDINE_PRESTAZIONI
        if codice in normativa.prestazioni
    ]
    # 2. Segnala le anticipate che arriverebbero dopo la vecchiaia.
    nota_superata_da_vecchiaia(esiti)
    # 3. Domande da fare all'assistito e controlli da eseguire (solo quelli che servono).
    verifiche = elenca_verifiche(caso, esiti)
    return Risultato(
        caso=caso,
        ipotesi=ipotesi,
        esiti=esiti,
        verifiche=verifiche,
        avvisi=avvisi.come_lista(),
        aggiornamenti_tabelle=normativa.aggiornamenti,
        eta_alla_elaborazione_mesi=eta_in_mesi(caso.data_nascita, ipotesi.data_elaborazione),
    )
