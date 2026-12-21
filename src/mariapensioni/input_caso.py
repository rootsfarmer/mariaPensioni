"""Lettura di un caso da file TOML (vedi la cartella `esempi`)."""

from __future__ import annotations

import tomllib
from pathlib import Path

from .modelli import AnnoRetributivo, Caso, ContributiAnno, PeriodoAssicurativo

_CAMPI_CASO = {
    "nome", "sesso", "data_nascita", "gestione", "data_riferimento", "primo_contributo",
    "settimane_totali", "settimane_figurative", "settimane_figurative_disoccupazione",
    "settimane_figurative_malattia", "settimane_figurative_altra_disoccupazione", "numero_figli", "date_nascita_figli", "servizio_militare",
    "altre_gestioni", "retribuzione_annua_futura", "settimane_al_1992", "settimane_al_1995",
    "settimane_al_2011",
    # casse pubbliche (CPDEL, CPS, CPI, CPUG)
    "settimane_al_1994", "ultima_retribuzione_annua", "sanitario", "mesi_posticipo_sanitario",
    "settimane_annue_future", "data_cessazione",
    # Gestione Separata e computo (versione 0.3)
    "aliquota_futura", "settimane_gestione_separata", "computo_gs",
    # Cumulo, totalizzazione e ricongiunzione (versione 0.5)
    "pensione_diretta", "ricongiunzione_accettata", "data_domanda_ricongiunzione", "anni_incompleti_cumulo",
    "anni_disoccupazione_fpld", "anni_incompleti_gs",
}

_CAMPI_PERIODO = {"gestione", "dal", "al", "tipo"}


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
    for campo in ("sesso", "data_nascita", "data_riferimento"):
        if not assistito.get(campo):
            raise ValueError(f"Manca {campo}. Completare il caso TOML prima del calcolo.")
    sconosciuti = set(assistito) - _CAMPI_CASO
    if sconosciuti:
        raise ValueError(f"Campi non riconosciuti nella sezione [assistito]: {', '.join(sorted(sconosciuti))}")
    retribuzioni = []
    for campo in ("anni_incompleti_cumulo", "anni_disoccupazione_fpld", "anni_incompleti_gs"):
        if campo not in assistito:
            continue
        anni = assistito[campo]
        if not isinstance(anni, list) or any(type(a) is not int or not 1 <= a <= 9999 for a in anni):
            raise ValueError(f"{campo} deve contenere solo anni.")
        assistito[campo] = anni.copy()
    for r in dati.get("retribuzioni", []):
        anno = int(r["anno"])
        gestione = r.get("gestione") or assistito.get("gestione")
        campo = "anni_incompleti_gs" if gestione in ("GS", "Gestione Separata") else "anni_incompleti_cumulo"
        try:
            imponibile = float(r["imponibile"])
            settimane = float(r.get("settimane", 52))
        except (KeyError, ValueError, TypeError) as errore:
            if not dati.get("periodi"):
                raise ValueError(f"Retribuzione o settimane mancanti o non valide per il {anno}.") from errore
            assistito.setdefault(campo, []).append(anno)
            continue
        if dati.get("periodi") and "settimane" not in r:
            assistito.setdefault(campo, []).append(anno)
        retribuzioni.append(AnnoRetributivo(anno=anno, imponibile=imponibile, settimane=settimane,
                                            aliquota=r.get("aliquota"), gestione=r.get("gestione")))
    contributi = [
        ContributiAnno(
            anno=int(c["anno"]),
            gestione=str(c.get("gestione", "FPLD")),
            effettive=float(c.get("effettive", 0)),
            figurative=float(c.get("figurative", 0)),
        )
        for c in dati.get("contributi", [])
    ]
    periodi = []
    righe_periodi = dati.get("periodi", [])
    if not isinstance(righe_periodi, list):
        raise ValueError("La sezione periodi deve usare una o più tabelle [[periodi]].")
    for numero, periodo in enumerate(righe_periodi, start=1):
        if not isinstance(periodo, dict):
            raise ValueError(f"Il periodo {numero} deve essere una tabella TOML.")
        sconosciuti_periodo = set(periodo) - _CAMPI_PERIODO
        mancanti = {"gestione", "dal", "al"} - set(periodo)
        if sconosciuti_periodo:
            raise ValueError(
                f"Campi non riconosciuti nel periodo {numero}: {', '.join(sorted(sconosciuti_periodo))}"
            )
        if mancanti:
            raise ValueError(
                f"Nel periodo {numero} mancano: {', '.join(sorted(mancanti))}."
            )
        periodi.append(PeriodoAssicurativo(
            gestione=str(periodo["gestione"]),
            dal=periodo["dal"],
            al=periodo["al"],
            tipo=str(periodo.get("tipo", "lavoro")),
        ))
    return Caso(
        retribuzioni=retribuzioni,
        contributi_per_anno=contributi,
        periodi=periodi,
        **assistito,
    )
