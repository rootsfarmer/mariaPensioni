"""Quadro comparativo comune a PDF, terminale e IA. Non ricalcola le prestazioni."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from . import __version__
from .netto import Netto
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
    redditi_noti: bool = False  # l'integrazione è calcolata sui redditi indicati
    da_verificare: bool = False
    avvisi: tuple[str, ...] = ()

    def lordo_annuo(self, mensile: float) -> float:
        # Per il cumulo il totale è già disponibile prima della divisione per 13. L'importo integrato è un altro.
        return self.annuo if self.annuo is not None and mensile == self.mensile else mensile * 13


def motivo_senza_importo(r: Risultato, e) -> str:
    """Usa solo le cause già segnalate dal calcolo per questa prestazione."""
    if e.importo_mensile is not None:
        return ""
    # La prima nota può descrivere la finestra, anziché spiegare il dato mancante.
    cause = [n.removeprefix("Importo non calcolato. ") for n in e.note
             if n.startswith(("Importo non calcolato.", "Soglia di importo non verificabile."))]
    if cause:
        return " ".join(cause)
    if not e.decorrenza:
        return ""
    # Le cause delle quote A e B sono negli avvisi generali. Non attribuire
    # a una prestazione la causa di un'altra se ce n'è più di una.
    if e.calcolo is not None and e.quote_retributive is None:
        cause = [a for a in r.avvisi if a.startswith("Quote retributive non calcolate")]
        if len(cause) == 1:
            return cause[0]
        return "Quote retributive non calcolate. Controllare i dati negli avvisi."
    return "Controllare i requisiti e gli avvisi."


def gruppo_principale(r: Risultato) -> str:
    if r.caso.comparto_sicurezza:
        return "Militari e polizia"
    return "Computo GS" if r.caso.computo_gs else r.caso.gestione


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
            # Una gestione senza contributi dopo il 1995 non ha righe da mostrare anno per anno.
            tuple(d for d in i.dettaglio_contributivo if d.righe) if i else (),
            tuple((q.nome[0].upper() + q.nome[1:], q.annua) for q in i.quote) if i else (),
            i.lordo_annuo if i else None, integrato=i.integrato if i else None,
            redditi_noti=r.ipotesi.redditi is not None, avvisi=i.avvisi if i else ()))
    for esiti, gruppo, computo in ((r.esiti, gruppo_principale(r), r.caso.computo_gs),
                                   (r.esiti_computo, "Computo GS, confronto", True)):
        for e in esiti:
            if not e.applicabile or not e.decorrenza or e.esito not in ("maturabile", "già maturato"):
                continue
            quote = [(f"Quota {q.nome}", q.importo_annuo) for q in e.quote_retributive or () if q.settimane]
            if e.calcolo:
                quote.append(("Contributiva", e.calcolo.importo_annuo))
            voci.append(Alternativa(
                e.nome, gruppo, e.decorrenza, e.data_maturazione, e.importo_mensile,
                motivo_senza_importo(r, e), (e.calcolo,) if e.calcolo else (), tuple(quote),
                opzione=e.importo_opzione, integrato=e.importo_integrato,
                redditi_noti=r.ipotesi.redditi is not None,
                da_verificare=bool(r.anni_fpld_da_verificare and not computo),
                # Come nel cumulo: la spiegazione dell'integrazione sta accanto all'importo.
                # Per militari e polizia tutte le note riguardano la data.
                avvisi=tuple(n for n in e.note if ("integrazione" in n and "minimo" in n)
                             or (r.caso.comparto_sicurezza and not n.startswith("Importo non calcolato")))))
    return sorted(voci, key=lambda a: a.decorrenza)


def righe_opzioni(voci):
    """Ogni variante ha una riga. L'annuo usa gli importi prima degli arrotondamenti."""
    for voce in voci:
        yield voce, voce.gruppo, voce.mensile
        if voce.opzione is not None:
            yield voce, voce.gruppo + " • Opzione contributiva", voce.opzione
        if voce.integrato is not None:
            yield voce, ("Con integrazione al minimo" if voce.redditi_noti else
                         "Con integrazione se spettante per reddito"), voce.integrato


def netto_di(r: Risultato, voce: Alternativa, mensile: float) -> Netto | None:
    return r.ipotesi.netto(voce.lordo_annuo(mensile))


def gestioni_escluse(r: Risultato) -> str:
    """La stima ordinaria riguarda una sola gestione: lo si dice in prima pagina, vicino agli importi."""
    altre = r.caso.altre_gestioni
    stimate = any(e.importo_mensile is not None for e in r.esiti)
    if not altre or not stimate or r.caso.computo_gs or any(e.importo for e in r.esiti_cumulo):
        return ""
    return (f" La stima {r.caso.gestione} non comprende le quote di {', '.join(altre)}. "
            "Sommando le gestioni l'importo può essere più alto: verificare prima della domanda.")


def avvertenza_opzioni(voci, r: Risultato):
    return _avvertenza_importi(voci) + gestioni_escluse(r)


def _avvertenza_importi(voci):
    if not voci:
        return "Da verificare. Nessuna decorrenza disponibile."
    if all(v.mensile is None and v.opzione is None and v.integrato is None for v in voci):
        return "Nessun importo stimabile con i dati disponibili."
    return "Gli importi delle diverse opzioni non si sommano."


def senza_decorrenza(r: Risultato):
    for esiti, nome in ((r.esiti, gruppo_principale(r)), (r.esiti_computo, "Computo GS")):
        for e in esiti:
            if e.applicabile and not e.decorrenza and e.esito != "non applicabile":
                yield e.nome + " • " + nome, e.esito, motivo_senza_importo(r, e)
    for e in r.esiti_cumulo:
        if not e.decorrenza:
            stato = "Preventivo da richiedere" if e.codice == "ricongiunzione" else e.stato.replace("_", " ")
            yield e.nome, stato, e.motivo_senza_importo


def confronto(r: Risultato) -> dict:
    """Riporta separatamente una data senza importo e un esito senza data."""
    righe = []
    voci = alternative(r)
    for voce, gruppo, mensile in righe_opzioni(voci):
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
            if netto := netto_di(r, voce, mensile):
                riga["netto_mensile_13_stimato"] = round(netto.mensile, 2)
            if voce.da_verificare:
                riga["da_verificare"] = True
            if voce.avvisi:
                riga["avvisi"] = list(voce.avvisi)
        righe.append(riga)

    sospese = []
    for nome, stato, motivo in senza_decorrenza(r):
        voce = {"prestazione": nome, "esito": stato}
        if motivo:
            voce["motivo_senza_importo"] = motivo
        sospese.append(voce)
    dati = {
        "programma": f"mariaPensioni {__version__}",
        "anonimo": r.anonimo,
        "data_elaborazione": r.ipotesi.data_elaborazione.isoformat(),
        "opzioni": righe,
        "senza_decorrenza": sospese,
        "ipotesi": {
            "tasso_capitalizzazione_futuro": r.ipotesi.tasso_capitalizzazione_futuro,
            "inflazione_futura": r.ipotesi.inflazione_futura,
        },
        "netto": r.ipotesi.spiega_netto(completo=True),
        "avvisi": r.avvisi,
        "avvertenza": avvertenza_opzioni(voci, r) + " " + r.avvertenza,
        "aggiornamenti_tabelle": {n: d.isoformat() for n, d in r.aggiornamenti_tabelle.items()},
    }
    if r.anni_fpld_da_verificare:
        dati["anni_fpld_da_verificare"] = r.anni_fpld_da_verificare
    return dati


def opzioni_json(r: Risultato) -> str:
    return json.dumps(confronto(r), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
