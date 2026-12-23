"""Quadro comparativo comune a PDF, terminale e IA. Non ricalcola le prestazioni."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from . import __version__
from .simulazione import Risultato

SOLO_DIRITTO = "Il programma verifica solo il diritto."


@dataclass
class Alternativa:
    nome: str
    gruppo: str
    decorrenza: date
    maturazione: date | None
    mensile: float | None
    motivo: str
    calcoli: tuple
    quote: tuple
    annuo: float | None = None
    opzione: float | None = None
    integrato: float | None = None
    da_verificare: bool = False

    def lordo_annuo(self, mensile: float) -> float:
        # Per il cumulo il totale è già disponibile prima della divisione per 13.
        return self.annuo if self.annuo is not None else mensile * 13


def alternative(r):
    voci = []
    for e in r.esiti_cumulo:
        if not e.diritto or not e.decorrenza:
            continue
        i = e.importo
        motivo = e.motivo_senza_importo or SOLO_DIRITTO
        voci.append(Alternativa(
            e.nome, "Periodi di più gestioni", e.decorrenza, e.data_maturazione,
            i.lordo_mensile_13 if i else None, motivo,
            i.dettaglio_contributivo if i else (),
            (("FPLD", i.quota_fpld_annua), ("GS", i.quota_gs_annua)) if i else (),
            i.lordo_annuo if i else None))
    for esiti, computo in ((r.esiti, r.caso.computo_gs), (r.esiti_computo, True)):
        for e in esiti:
            if not e.applicabile or not e.decorrenza or e.esito not in ("maturabile", "già maturato"):
                continue
            gruppo = "Computo GS, confronto" if computo else r.caso.gestione
            quote = [(f"Quota {q.nome}", q.importo_annuo) for q in e.quote_retributive or () if q.settimane]
            if e.calcolo:
                quote.append(("Contributiva", e.calcolo.importo_annuo))
            voci.append(Alternativa(
                e.nome, gruppo, e.decorrenza, e.data_maturazione, e.importo_mensile,
                "Controllare i requisiti e gli avvisi.", (e.calcolo,) if e.calcolo else (), tuple(quote),
                opzione=e.importo_opzione, integrato=e.importo_integrato,
                da_verificare=bool(r.anni_fpld_da_verificare and not computo)))
    return sorted(voci, key=lambda a: a.decorrenza)


def righe_opzioni(voci):
    """Ogni variante ha una riga. L'annuo usa gli importi prima degli arrotondamenti."""
    for voce in voci:
        yield voce, voce.gruppo, voce.mensile
        if voce.opzione is not None:
            yield voce, voce.gruppo + " • Opzione contributiva", voce.opzione
        if voce.integrato is not None:
            yield voce, "Con integrazione se spettante per reddito", voce.integrato


def senza_decorrenza(r: Risultato):
    gruppo = "Computo GS" if r.caso.computo_gs else r.caso.gestione
    for esiti, nome in ((r.esiti, gruppo), (r.esiti_computo, "Computo GS")):
        for e in esiti:
            if e.applicabile and not e.decorrenza and e.esito != "non applicabile":
                yield e.nome + " • " + nome, e.esito
    for e in r.esiti_cumulo:
        if not e.decorrenza:
            stato = "Preventivo da richiedere" if e.codice == "ricongiunzione" else e.stato.replace("_", " ")
            yield e.nome, stato


def confronto(r: Risultato) -> dict:
    """Riporta separatamente una data senza importo e un esito senza data."""
    righe = []
    for voce, gruppo, mensile in righe_opzioni(alternative(r)):
        data = voce.maturazione
        riga = {
            "prestazione": voce.nome,
            "gruppo": gruppo,
            "maturazione": data.isoformat() if data else None,
            "decorrenza": voce.decorrenza.isoformat(),
            "lordo_mensile_13": None,
            "lordo_annuo": None,
        }
        if data and r.anonimo:
            riga["maturazione"] = data.strftime("%Y-%m")
        if mensile is None:
            riga["motivo_senza_importo"] = voce.motivo
        else:
            riga["lordo_mensile_13"] = round(mensile, 2)
            riga["lordo_annuo"] = round(voce.lordo_annuo(mensile), 2)
            if voce.da_verificare:
                riga["da_verificare"] = True
        righe.append(riga)

    dati = {
        "programma": f"mariaPensioni {__version__}",
        "anonimo": r.anonimo,
        "data_elaborazione": r.ipotesi.data_elaborazione.isoformat(),
        "opzioni": righe,
        "senza_decorrenza": [{"prestazione": n, "esito": s} for n, s in senza_decorrenza(r)],
        "ipotesi": {
            "tasso_capitalizzazione_futuro": r.ipotesi.tasso_capitalizzazione_futuro,
            "inflazione_futura": r.ipotesi.inflazione_futura,
        },
        "avvisi": r.avvisi,
        "avvertenza": "Gli importi delle diverse opzioni non si sommano. " + r.avvertenza,
        "aggiornamenti_tabelle": {n: d.isoformat() for n, d in r.aggiornamenti_tabelle.items()},
    }
    if r.anni_fpld_da_verificare:
        dati["anni_fpld_da_verificare"] = r.anni_fpld_da_verificare
    return dati


def opzioni_json(r: Risultato) -> str:
    return json.dumps(confronto(r), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
