"""Sintesi compatta del risultato, pensata per un'IA: poche parole, solo l'essenziale.

Il JSON completo (--json) riporta tutto, anche il montante anno per anno: per un caso
misto sono circa 30.000 caratteri. La sintesi ne usa una piccola parte, così un'IA che
usa il programma spende pochi token. Per i dettagli resta il JSON completo.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from . import __version__
from .date_utils import servizio_equivalente
from .import_estratto import CASSE_PUBBLICHE
from .opzioni import motivo_senza_importo
from .simulazione import Risultato


def _data(d) -> str | None:
    return d.isoformat() if d else None


def _esiti(r: Risultato, esiti_risultato) -> list[dict]:
    esiti = []
    for e in esiti_risultato:
        voce = {"pensione": e.nome, "esito": e.esito}
        if e.applicabile and e.esito != "non applicabile":
            voce["requisiti"] = f"età {e.requisito_eta}; contributi {e.requisito_contributi}"
        if e.data_maturazione:
            # nel risultato anonimo la maturazione è già ridotta a mese e anno
            voce["maturazione"] = e.data_maturazione.strftime("%Y-%m") if r.anonimo else _data(e.data_maturazione)
            voce["decorrenza"] = _data(e.decorrenza)
        if e.importo_mensile is not None:
            voce["lordo_mensile_13"] = round(e.importo_mensile, 2)
            if netto := r.ipotesi.netto(e.importo_mensile * 13):
                voce["netto_mensile_13_stimato"] = round(netto.mensile, 2)
        elif motivo := motivo_senza_importo(r, e):
            voce["motivo_senza_importo"] = motivo
        if e.importo_opzione is not None:
            voce["con_opzione_contributiva"] = round(e.importo_opzione, 2)
        if e.importo_integrato is not None and r.ipotesi.redditi:
            voce["con_integrazione_al_minimo"] = round(e.importo_integrato, 2)
        if e.note:
            voce["note"] = e.note
        esiti.append(voce)
    return esiti


def _esiti_cumulo(r: Risultato) -> list[dict]:
    esiti = []
    for e in r.esiti_cumulo:
        voce = {"prestazione": e.nome, "esito": e.stato}
        if e.codice == "ricongiunzione":
            voce["nota"] = "Chiedere il costo all'ente competente."
        else:
            voce["mesi_utili"] = e.mesi_utili
            voce["mesi_richiesti"] = e.mesi_richiesti
            voce["mesi_sovrapposti"] = e.mesi_sovrapposti
            if e.data_maturazione:
                voce["maturazione"] = (
                    e.data_maturazione.strftime("%Y-%m") if r.anonimo else _data(e.data_maturazione)
                )
                voce["decorrenza"] = _data(e.decorrenza)
            if e.note:
                voce["note"] = list(e.note)
            voce["norma"] = e.norma
            voce["fonti"] = list(e.fonti)
            if e.importo:
                voce["importo"] = {k: round(v, 2) if isinstance(v, float) else v
                                   for k, v in asdict(e.importo).items() if k not in ("dettaglio_contributivo", "quote", "integrato")}
                if e.importo.integrato is not None and r.ipotesi.redditi:
                    voce["importo"]["con_integrazione_al_minimo"] = round(e.importo.integrato, 2)
                if netto := r.ipotesi.netto(e.importo.lordo_annuo):
                    voce["importo"]["netto_mensile_13_stimato"] = round(netto.mensile, 2)
                voce["importo"]["quote"] = [{"gestione": q.gestione, "sistema": q.sistema, "annua": round(q.annua, 2)}
                                            for q in e.importo.quote]
            elif e.motivo_senza_importo:
                voce["motivo_senza_importo"] = e.motivo_senza_importo
        esiti.append(voce)
    return esiti


def sintesi(r: Risultato) -> dict:
    c = r.caso
    dati = {
        "programma": f"mariaPensioni {__version__}",
        "anonimo": r.anonimo,
        "data_elaborazione": _data(r.ipotesi.data_elaborazione),
        "aggiornamenti_tabelle": {nome: _data(data) for nome, data in r.aggiornamenti_tabelle.items()},
        "ipotesi": {
            "tasso_capitalizzazione_futuro": r.ipotesi.tasso_capitalizzazione_futuro,
            "inflazione_futura": r.ipotesi.inflazione_futura,
        },
        "posizione": {
            "sesso": c.sesso,
            "eta_mesi": r.eta_alla_elaborazione_mesi,
            "gestione": c.gestione,
            "sistema": c.sistema,
            "primo_contributo": _data(c.primo_contributo),
            "settimane": c.settimane_totali,
            "di_cui_figurative": c.settimane_figurative,
            "altre_gestioni": c.altre_gestioni or [],
        },
        "esiti": _esiti(r, r.esiti),
        "verifiche": [f"{'DOMANDA: ' if v.domanda else ''}{v.titolo}: {v.testo}" for v in r.verifiche],
        "ipotesi_e_limiti": r.avvisi,
        "netto": r.ipotesi.spiega_netto(completo=True),
        "avvertenza": r.avvertenza,
    }
    if r.anni_fpld_da_verificare:
        dati["anni_fpld_da_verificare"] = r.anni_fpld_da_verificare
    if c.gestione in CASSE_PUBBLICHE.values():
        dati["posizione"]["servizio_equivalente"] = servizio_equivalente(c.settimane_totali)
    if r.esiti_computo:
        # stesse prestazioni con il computo nella Gestione Separata, per confronto
        dati["con_computo_gestione_separata"] = _esiti(r, r.esiti_computo)
    if r.esiti_cumulo:
        dati["esiti_cumulo_totalizzazione"] = _esiti_cumulo(r)
    return dati


def sintesi_json(r: Risultato) -> str:
    # compatto: niente rientri né spazi inutili
    return json.dumps(sintesi(r), ensure_ascii=False, separators=(",", ":"))
