"""Lettura di un caso da file TOML (vedi la cartella `esempi`)."""

from __future__ import annotations

import tomllib
from pathlib import Path

from .modelli import AnnoRetributivo, Caso, ContributiAnno

_CAMPI_CASO = {
    "nome", "sesso", "data_nascita", "gestione", "data_riferimento", "primo_contributo",
    "settimane_totali", "settimane_figurative", "settimane_figurative_disoccupazione",
    "settimane_figurative_malattia", "settimane_figurative_altra_disoccupazione", "numero_figli", "date_nascita_figli", "servizio_militare",
    "altre_gestioni", "retribuzione_annua_futura", "settimane_al_1992", "settimane_al_1995",
    "settimane_al_2011",
    "settimane_annue_future", "data_cessazione",
    # Gestione Separata e computo (versione 0.3)
    "aliquota_futura", "settimane_gestione_separata", "computo_gs",
}


def leggi_caso(percorso: str | Path) -> Caso:
    """Legge un caso da file TOML oppure direttamente dall'estratto conto INPS in XML."""
    if Path(percorso).suffix.lower() == ".xml":
        from .import_estratto import caso_da_estratto

        dati, note = caso_da_estratto(percorso)
        caso = caso_da_dizionario(dati)
        caso.note_importazione = note
        return caso
    # "utf-8-sig" accetta anche i file salvati "UTF-8 con BOM" (Blocco note, PowerShell).
    testo = Path(percorso).read_text(encoding="utf-8-sig")
    return caso_da_dizionario(tomllib.loads(testo))


def caso_da_dizionario(dati: dict) -> Caso:
    assistito = dict(dati.get("assistito", {}))
    sconosciuti = set(assistito) - _CAMPI_CASO
    if sconosciuti:
        raise ValueError(f"Campi non riconosciuti nella sezione [assistito]: {', '.join(sorted(sconosciuti))}")
    retribuzioni = [
        AnnoRetributivo(
            anno=int(r["anno"]),
            imponibile=float(r["imponibile"]),
            settimane=float(r.get("settimane", 52)),
            aliquota=r.get("aliquota"),
            gestione=r.get("gestione"),
        )
        for r in dati.get("retribuzioni", [])
    ]
    contributi = [
        ContributiAnno(
            anno=int(c["anno"]),
            gestione=str(c.get("gestione", "FPLD")),
            effettive=float(c.get("effettive", 0)),
            figurative=float(c.get("figurative", 0)),
        )
        for c in dati.get("contributi", [])
    ]
    return Caso(retribuzioni=retribuzioni, contributi_per_anno=contributi, **assistito)
