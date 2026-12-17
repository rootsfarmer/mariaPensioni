"""Punto di ingresso del motore: dalla posizione dell'assistito agli esiti per prestazione."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .avvisi import Avvisi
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


def simula(caso: Caso, ipotesi: Ipotesi | None = None, normativa: Normativa | None = None) -> Risultato:
    ipotesi = ipotesi or Ipotesi()
    normativa = normativa or Normativa()
    avvisi = Avvisi()

    if caso.gestione != "FPLD":
        raise ValueError(
            f"Gestione {caso.gestione} non ancora supportata: la versione 0.1 calcola solo il FPLD."
        )
    if not caso.contributivo_puro:
        avvisi.aggiungi(
            "Contributi anteriori al 1996: il calcolo misto (quote A e B) arriverà nella versione 0.2. "
            "Per ora vengono verificati solo i requisiti di accesso."
        )
    if caso.settimane_figurative_malattia == 0 and caso.settimane_figurative_disoccupazione == 0:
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
    )
