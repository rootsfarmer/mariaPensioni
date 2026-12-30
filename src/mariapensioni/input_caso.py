"""Lettura di un caso da file TOML (vedi la cartella `esempi`)."""

from __future__ import annotations

import tomllib
from datetime import date
from pathlib import Path
from sys import float_info

from .cumulo import _normalizza_gestione
from .errori import ErroreConDettagli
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
    # militari, polizia e vigili del fuoco (CTPS)
    "comparto_sicurezza", "limite_eta",
    # Gestione Separata e computo (versione 0.3)
    "aliquota_futura", "settimane_gestione_separata", "computo_gs",
    # Cumulo, totalizzazione e ricongiunzione (versione 0.5)
    "pensione_diretta", "ricongiunzione_accettata", "data_domanda_ricongiunzione", "anni_incompleti_cumulo",
    "anni_disoccupazione_fpld", "anni_incompleti_gs", "anni_incompleti_autonomi",
}

# Dove si segnano gli anni con dati mancanti, secondo la gestione.
CAMPI_INCOMPLETI = {"GS": "anni_incompleti_gs", "ART": "anni_incompleti_autonomi", "COM": "anni_incompleti_autonomi"}

_CAMPI_PERIODO = {"gestione", "dal", "al", "tipo"}
_CAMPI_RETRIBUZIONE = {"anno", "gestione", "imponibile", "settimane", "aliquota"}
_CAMPI_CONTRIBUTO = {"anno", "gestione", "effettive", "figurative", "aumento", "servizio_senza_aumento"}


def _numero(valore, campo: str) -> float:
    # In Python anche true e false si convertono in numeri. Nel caso non sono importi.
    if type(valore) not in (int, float) or not 0 <= valore <= float_info.max:
        raise ValueError(f"{campo} deve essere un numero finito non negativo.")
    return float(valore)


def _controlla_assistito(a: dict) -> None:
    for campo in ("sesso", "data_nascita", "data_riferimento", "primo_contributo", "settimane_totali"):
        if a.get(campo) is None:
            raise ValueError(f"Manca {campo}. Completare il caso TOML prima del calcolo.")
    for campo, valore in a.items():
        if campo in {"nome", "gestione", "sesso"}:
            if not isinstance(valore, str) or (campo != "nome" and not valore.strip()):
                raise ValueError(f"{campo} deve essere un testo.")
        elif campo.startswith("data_") or campo == "primo_contributo":
            if type(valore) is not date:
                raise ValueError(f"{campo} deve essere una data TOML AAAA-MM-GG senza virgolette.")
        elif campo in {"numero_figli", "mesi_posticipo_sanitario", "limite_eta"}:
            if type(valore) is not int or valore < 0:
                raise ValueError(f"{campo} deve essere un intero non negativo.")
        elif campo in {"sanitario", "servizio_militare", "opzione_contributiva", "computo_gs",
                       "pensione_diretta", "ricongiunzione_accettata", "comparto_sicurezza"}:
            if not isinstance(valore, bool):
                raise ValueError(f"{campo} deve essere true o false.")
        elif campo == "date_nascita_figli":
            if not isinstance(valore, list) or any(type(d) is not date for d in valore):
                raise ValueError("date_nascita_figli deve essere un elenco di date TOML AAAA-MM-GG.")
        elif campo == "altre_gestioni":
            if not isinstance(valore, list) or any(not isinstance(g, str) or not g.strip() for g in valore):
                raise ValueError("altre_gestioni deve essere un elenco di testi non vuoti.")
        elif campo.startswith("settimane_") or campo in {"retribuzione_annua_futura", "aliquota_futura",
                                                         "ultima_retribuzione_annua"}:
            if campo == "ultima_retribuzione_annua" and valore is None:
                continue  # gli XML pubblici possono richiedere il completamento manuale
            _numero(valore, campo)


def _righe(dati: dict, sezione: str, ammessi: set[str]):
    righe = dati.get(sezione, [])
    if not isinstance(righe, list):
        raise ValueError(f"La sezione {sezione} deve usare tabelle [[{sezione}]].")
    for i, riga in enumerate(righe, 1):
        contesto = f"[[{sezione}]] riga {i}"
        if not isinstance(riga, dict):
            raise ValueError(f"{contesto} deve essere una tabella TOML.")
        sconosciuti = set(riga) - ammessi
        if sconosciuti:
            raise ErroreConDettagli(f"{contesto}, campi sconosciuti: {', '.join(sorted(sconosciuti))}.",
                                   f"{contesto}, controllare i nomi dei campi.")
        if "anno" in ammessi:
            anno = riga.get("anno")
            if type(anno) is not int or not 1 <= anno <= 9999:
                raise ValueError(f"{contesto}, anno mancante o non valido.")
        if "gestione" in riga and (not isinstance(riga["gestione"], str) or not riga["gestione"].strip()):
            raise ValueError(f"{contesto}, gestione deve essere un testo non vuoto.")
        yield i, riga


def leggi_caso(percorso: str | Path, tipo: str | None = None) -> Caso:
    """Legge un caso da file TOML oppure direttamente dall'estratto conto INPS in XML.

    tipo: "privato", "pubblico" o "sicurezza", solo per gli XML. Senza, si riconosce dall'estratto.
    """
    if Path(percorso).suffix.lower() == ".xml":
        from .import_estratto import caso_da_estratto

        dati, note = caso_da_estratto(percorso, tipo)
        caso = caso_da_dizionario(dati)
        caso.note_importazione = note
        return caso
    if tipo is not None:
        raise ValueError("Il tipo di simulazione si sceglie solo con un estratto XML: nel TOML è già scritto.")
    # "utf-8-sig" accetta anche i file salvati "UTF-8 con BOM" (Blocco note, PowerShell).
    testo = Path(percorso).read_text(encoding="utf-8-sig")
    return caso_da_dizionario(tomllib.loads(testo))


def caso_da_dizionario(dati: dict) -> Caso:
    sezioni = set(dati) - {"assistito", "retribuzioni", "contributi", "periodi"}
    if sezioni:
        raise ErroreConDettagli(f"Sezioni o campi fuori tabella non riconosciuti: {', '.join(sorted(sezioni))}.",
                               "Sezioni o campi fuori tabella non riconosciuti.")
    if not isinstance(dati.get("assistito"), dict):
        raise ValueError("Indicare la sezione [assistito].")
    assistito = dati["assistito"].copy()
    sconosciuti = set(assistito) - _CAMPI_CASO
    if sconosciuti:
        raise ErroreConDettagli(f"Campi non riconosciuti nella sezione [assistito]: {', '.join(sorted(sconosciuti))}",
                               "Campi non riconosciuti nella sezione [assistito].")
    _controlla_assistito(assistito)
    retribuzioni = []
    for campo in ("anni_incompleti_cumulo", "anni_disoccupazione_fpld", "anni_incompleti_gs", "anni_incompleti_autonomi"):
        if campo not in assistito:
            continue
        anni = assistito[campo]
        if not isinstance(anni, list) or any(type(a) is not int or not 1 <= a <= 9999 for a in anni):
            raise ValueError(f"{campo} deve contenere solo anni.")
        assistito[campo] = anni.copy()
    for i, r in _righe(dati, "retribuzioni", _CAMPI_RETRIBUZIONE):
        anno = r["anno"]
        gestione = r.get("gestione") or assistito.get("gestione")
        campo = CAMPI_INCOMPLETI.get(_normalizza_gestione(gestione), "anni_incompleti_cumulo")
        try:
            imponibile = _numero(r.get("imponibile"), "imponibile")
            settimane = _numero(r.get("settimane", 52), "settimane")
            if "aliquota" in r:
                _numero(r["aliquota"], "aliquota")
        except ValueError as errore:
            if not dati.get("periodi"):
                raise ValueError(f"[[retribuzioni]] riga {i} ({anno}), {errore}") from errore
            assistito.setdefault(campo, []).append(anno)
            continue
        if dati.get("periodi") and "settimane" not in r:
            assistito.setdefault(campo, []).append(anno)
        retribuzioni.append(AnnoRetributivo(anno=anno, imponibile=imponibile, settimane=settimane,
                                            aliquota=r.get("aliquota"), gestione=r.get("gestione")))
    contributi = [
        ContributiAnno(
            anno=c["anno"],
            gestione=c.get("gestione", "FPLD"),
            **{campo: _numero(c.get(campo, 0), f"[[contributi]] riga {i}, {campo}")
               for campo in ("effettive", "figurative", "aumento", "servizio_senza_aumento")},
        )
        for i, c in _righe(dati, "contributi", _CAMPI_CONTRIBUTO)
    ]
    periodi = []
    for numero, periodo in _righe(dati, "periodi", _CAMPI_PERIODO):
        mancanti = {"gestione", "dal", "al"} - set(periodo)
        if mancanti:
            raise ValueError(
                f"Nel periodo {numero} mancano: {', '.join(sorted(mancanti))}."
            )
        periodi.append(PeriodoAssicurativo(
            gestione=periodo["gestione"],
            dal=periodo["dal"],
            al=periodo["al"],
            tipo=periodo.get("tipo", "lavoro"),
        ))
    return Caso(
        retribuzioni=retribuzioni,
        contributi_per_anno=contributi,
        periodi=periodi,
        **assistito,
    )
