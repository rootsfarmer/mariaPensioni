"""Diritto e importi in cumulo e totalizzazione.

Il calcolo usa periodi mensili espliciti. Il cumulo copre FPLD, artigiani, commercianti e
Gestione Separata; la totalizzazione per ora solo FPLD e Gestione Separata.
Le regole sono lette da ``dati/cumulo.toml``; i casi fuori perimetro si fermano
con ``da_verificare``.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date

from .date_utils import aggiungi_mesi, primo_del_mese_successivo
from .import_estratto import SETTIMANE_ANNO
from .modelli import Caso, Ipotesi, PeriodoAssicurativo
from .importi_cumulo import AUTONOMI, ImportoCumulo, calcola_importo, problemi_importazione, settimane_coerenti, verifica_anni
from .normativa import Durata, Normativa

# Gestioni del cumulo, con il nome esteso per le note. L'ordine è quello di lettura.
NOMI_GESTIONI = {"FPLD": "FPLD", "ART": "artigiani", "COM": "commercianti", "GS": "Gestione Separata"}
GESTIONI_SUPPORTATE = set(NOMI_GESTIONI)


def _elenco_nomi(gestioni) -> str:
    """{"GS", "FPLD"} -> "FPLD e Gestione Separata"."""
    nomi = [nome for g, nome in NOMI_GESTIONI.items() if g in gestioni]
    return " e ".join([", ".join(nomi[:-1]), nomi[-1]]) if len(nomi) > 1 else "".join(nomi)


@dataclass(frozen=True)
class EsitoCumulo:
    """L'eventuale stima non modifica l'esito di diritto."""

    codice: str
    nome: str
    diritto: bool | None
    stato: str
    mesi_utili: int
    mesi_richiesti: int | None
    mesi_sovrapposti: int
    data_maturazione: date | None
    decorrenza: date | None
    norma: str
    fonti: tuple[str, ...]
    note: tuple[str, ...] = ()
    importo: ImportoCumulo | None = None
    motivo_senza_importo: str | None = None


def _normalizza_gestione(valore: str) -> str:
    """Riconosce i nomi usati nei casi e negli estratti conto INPS."""
    # L'estratto aggiunge dopo i due punti il numero di settimane o una nota.
    # Un codice citato altrove nella descrizione non identifica la gestione.
    etichetta, separatore, nota = str(valore).partition(":")
    nome = " ".join(etichetta.upper().split())
    alias = {
        "GESTIONE SEPARATA": "GS",
        "GESTIONE SEPARATA (GS)": "GS",
        "LAVORO DIPENDENTE (FPLD)": "FPLD",
        "LAVORO DIPENDENTE": "FPLD",
        "FONDO PENSIONI LAVORATORI DIPENDENTI": "FPLD",
        "FONDO PENSIONI LAVORATORI DIPENDENTI (FPLD)": "FPLD",
        "ARTIGIANI (ART)": "ART",
        "COMMERCIANTI (COM)": "COM",
        "GESTIONE ARTIGIANI": "ART",
        "ARTIGIANI": "ART",
        "GESTIONE COMMERCIANTI": "COM",
        "COMMERCIANTI": "COM",
    }
    codice = alias.get(nome, nome)
    if codice not in GESTIONI_SUPPORTATE:
        return "GESTIONE NON RICONOSCIUTA" if nome else "GESTIONE NON INDICATA"
    if separatore:
        # Riconosci solo i riepiloghi dell'importatore e la forma breve dei casi manuali.
        # Una nota libera può smentire l'etichetta. Non riportarla nell'esito.
        nota = " ".join(nota.lower().split())
        mesi_assenti = codice == "GS" and nota == "mesi accreditati non indicati nell'estratto"
        if mesi_assenti:
            return codice
        campi = re.fullmatch(r"([0-9]{1,6}) settimane(?: \(([0-9]{4})-([0-9]{4})\))?", nota)
        if not campi or not int(campi[1]):
            return "ETICHETTA AMBIGUA"
        if campi[2]:
            primo, ultimo = int(campi[2]), int(campi[3])
            # Stesso limite usato da _settimane_per_anno nell'estratto, estremi inclusi.
            if not 1 <= primo <= ultimo or int(campi[1]) > (ultimo - primo + 1) * SETTIMANE_ANNO:
                return "RIEPILOGO INCOERENTE"
    return codice


def _indice_mese(giorno: date) -> int:
    return giorno.year * 12 + giorno.month - 1


def _mesi_periodo(periodo: PeriodoAssicurativo) -> set[int]:
    return set(range(_indice_mese(periodo.dal), _indice_mese(periodo.al) + 1))


def controlla_anni_fpld(caso: Caso) -> tuple[set[int], set[int]]:
    """Anni mancanti e anni incoerenti per la stima ordinaria con periodi espliciti."""
    if caso.gestione != "FPLD" or not caso.periodi or caso.computo_gs:
        return set(), set()
    incompleti = set(caso.anni_incompleti_cumulo) | set(caso.anni_disoccupazione_fpld)
    presenze = Counter(m for p in caso.periodi if _normalizza_gestione(p.gestione) == "FPLD"
                       for m in _mesi_periodo(p))
    mesi = Counter(m // 12 for m in presenze)
    incoerenti = {m // 12 for m, n in presenze.items() if n > 1}
    settimane = Counter()
    for r in caso.retribuzioni:
        if r.gestione not in (None, "FPLD"):
            continue
        if r.imponibile <= 0 or r.settimane <= 0:
            incompleti.add(r.anno)
        settimane[r.anno] += r.settimane
    for anno, n in mesi.items():
        if anno not in settimane:
            incompleti.add(anno)
        elif not settimane_coerenti(n, settimane[anno]):
            incoerenti.add(anno)
    return incompleti, incoerenti - incompleti


def problema_dati_gs(caso: Caso) -> str:
    """Il computo usa anche le retribuzioni delle altre gestioni, il calcolo della sola GS no."""
    presenti = {_normalizza_gestione(p.gestione) for p in caso.periodi} | {caso.gestione}
    altre = [g for g in NOMI_GESTIONI if g in presenti and g != "GS"]
    if caso.gestione == "GS" and not caso.computo_gs:
        altre = []
    problema = problemi_importazione(caso, includi_altre=bool(altre))
    if problema:
        return problema
    for gestione in ("GS", *altre):
        periodi = [p for p in caso.periodi if _normalizza_gestione(p.gestione) == gestione]
        mesi, _, doppi = _insiemi_mesi(periodi)
        if not mesi:
            return f"Mancano i periodi della gestione {gestione}."
        if doppi:
            return f"{gestione}: verificare i periodi sovrapposti nella stessa gestione."
        righe = [r for r in caso.retribuzioni if _normalizza_gestione(r.gestione or caso.gestione) == gestione]
        try:
            verifica_anni(gestione, mesi, righe)
        except ValueError as errore:
            return str(errore)
    return ""


def _insiemi_mesi(periodi: list[PeriodoAssicurativo]) -> tuple[set[int], set[int], int]:
    """Mesi distinti totali, mesi al netto di disoccupazione e malattia, sovrapposizioni."""
    tutti: set[int] = set()
    mesi_netti: set[int] = set()
    conteggio_righe = 0
    for periodo in periodi:
        mesi = _mesi_periodo(periodo)
        conteggio_righe += len(mesi)
        tutti.update(mesi)
        if periodo.tipo not in {"disoccupazione", "malattia"}:
            mesi_netti.update(mesi)
    return tutti, mesi_netti, conteggio_righe - len(tutti)


def _ultimo_giorno(indice_mese: int) -> date:
    anno, mese_zero = divmod(indice_mese, 12)
    mese = mese_zero + 1
    return date(anno, mese, calendar.monthrange(anno, mese)[1])


def _data_maturazione(mesi: set[int], richiesti: int) -> date | None:
    ordinati = sorted(mesi)
    if len(ordinati) < richiesti:
        return None
    return _ultimo_giorno(ordinati[richiesti - 1])


def _data_decorrenza(maturazione: date, domanda: date, finestra_mesi: int) -> date:
    fine_finestra = aggiungi_mesi(maturazione, finestra_mesi)
    decorrenza_finestra = primo_del_mese_successivo(fine_finestra)
    decorrenza_domanda = primo_del_mese_successivo(domanda)
    return max(decorrenza_finestra, decorrenza_domanda)


def _mesi_requisito(valore, sesso: str | None = None) -> int | None:
    if isinstance(valore, dict):
        if sesso not in valore:
            return None
        valore = valore[sesso]
    if not valore:
        return None
    return Durata.da_testo(str(valore)).in_mesi


def _esito(
    regola: dict,
    codice: str,
    diritto: bool | None,
    stato: str,
    mesi_utili: int,
    mesi_richiesti: int | None,
    mesi_sovrapposti: int,
    nota: str,
    maturazione: date | None = None,
    decorrenza: date | None = None,
) -> EsitoCumulo:
    note = tuple(regola.get("note", [])) + ((nota,) if nota else ())
    return EsitoCumulo(
        codice=codice,
        nome=regola["nome"],
        diritto=diritto,
        stato=stato,
        mesi_utili=mesi_utili,
        mesi_richiesti=mesi_richiesti,
        mesi_sovrapposti=mesi_sovrapposti,
        data_maturazione=maturazione,
        decorrenza=decorrenza,
        norma=regola["norma"],
        fonti=tuple(regola.get("fonti", [])),
        note=note,
    )


def _esiti_da_verificare(
    regole: dict,
    periodi: list[PeriodoAssicurativo],
    nota: str,
    sesso: str,
) -> list[EsitoCumulo]:
    tutti, mesi_netti, sovrapposti = _insiemi_mesi(periodi)
    esiti = []
    for codice, regola in regole.items():
        utili = mesi_netti if codice == "totalizzazione_anzianita" else tutti
        soglia = _mesi_requisito(regola.get("contributi"), sesso)
        esiti.append(_esito(regola, codice, None, "da_verificare", len(utili), soglia,
                            sovrapposti, nota))
    regola_ricongiunzione = {
        "nome": "Ricongiunzione",
        "norma": "L. 29/1979; L. 45/1990",
        "fonti": (),
    }
    esiti.append(_esito(regola_ricongiunzione, "ricongiunzione", None,
                        "costo_da_chiedere_all_ente", len(tutti), None,
                        sovrapposti, "Per conoscere l'onere, chiedere il preventivo all'ente competente."))
    return esiti


def valuta_cumulo(caso: Caso, normativa: Normativa, domanda: date,
                  ipotesi: Ipotesi | None = None) -> list[EsitoCumulo]:
    esiti = _diritto(caso, normativa, domanda)
    ipotesi = ipotesi or Ipotesi(data_elaborazione=domanda)
    for indice, esito in enumerate(esiti):
        if not (esito.codice.startswith(("cumulo_", "totalizzazione_")) and esito.diritto and esito.decorrenza):
            continue
        try:
            periodi = {g: [p for p in caso.periodi if _normalizza_gestione(p.gestione) == g]
                       for g in {_normalizza_gestione(p.gestione) for p in caso.periodi}}
            mesi = {g: _insiemi_mesi(elenco) for g, elenco in periodi.items()}
            if any(doppi for _, _, doppi in mesi.values()):
                raise ValueError("Verificare i periodi sovrapposti nella stessa gestione.")
            if _normalizza_gestione(caso.gestione) not in GESTIONI_SUPPORTATE or any(
                _normalizza_gestione(c.gestione) not in GESTIONI_SUPPORTATE for c in caso.contributi_per_anno
            ):
                raise ValueError("Sono presenti gestioni non calcolate dal programma.")
            righe = [replace(r, gestione=_normalizza_gestione(r.gestione or caso.gestione))
                     for r in caso.retribuzioni]
            if any(r.gestione not in GESTIONI_SUPPORTATE for r in righe):
                raise ValueError("Retribuzioni di una gestione non calcolata dal programma.")
            importo = calcola_importo(caso, righe, {g: m[0] for g, m in mesi.items()},
                                      esito.decorrenza, normativa, ipotesi,
                                      totalizzazione=esito.codice.startswith("totalizzazione_"))
        except ValueError as errore:
            esiti[indice] = replace(esito, motivo_senza_importo=str(errore))
        else:
            esiti[indice] = replace(esito, importo=importo)
    return esiti


def _diritto(caso: Caso, normativa: Normativa, domanda: date) -> list[EsitoCumulo]:
    """Calcola il solo diritto 2026 se il caso contiene periodi espliciti.

    Per le finestre, la domanda è la data di elaborazione del caso. La maturazione
    dopo il 2026 è sospesa perché i requisiti successivi non sono in questa tabella.
    """
    periodi = caso.periodi
    if not periodi:
        return []

    regole = normativa.regole_cumulo["prestazioni"]
    anno_regole = int(normativa.regole_cumulo["anno_regole"])
    taglio_ricongiunzione = normativa.regole_cumulo["ricongiunzione_taglio"]
    if any(periodo.al > caso.data_riferimento for periodo in periodi):
        return _esiti_da_verificare(
            regole, periodi,
            "Un periodo termina dopo la data dell'estratto: correggere l'intervallo o aggiornare la data di riferimento.",
            caso.sesso,
        )
    tutti, mesi_netti, sovrapposti = _insiemi_mesi(periodi)
    gestioni_presenti = {_normalizza_gestione(p.gestione) for p in periodi}

    dichiarate = {_normalizza_gestione(caso.gestione)}
    gestioni_sconosciute: set[str] = set()
    if caso.altre_gestioni is not None:
        for gestione in caso.altre_gestioni:
            normalizzata = _normalizza_gestione(gestione)
            if normalizzata:
                dichiarate.add(normalizzata)
                if normalizzata not in GESTIONI_SUPPORTATE:
                    gestioni_sconosciute.add(normalizzata)

    if gestioni_presenti - GESTIONI_SUPPORTATE or gestioni_sconosciute:
        return _esiti_da_verificare(
            regole, periodi,
            "Controllare le gestioni indicate, il numero di settimane e gli anni del riepilogo.",
            caso.sesso,
        )
    dichiarate_mancanti = dichiarate - gestioni_presenti
    if dichiarate_mancanti:
        return _esiti_da_verificare(
            regole, periodi,
            "Aggiungere i periodi delle altre gestioni indicate: " + ", ".join(sorted(dichiarate_mancanti)) + ".",
            caso.sesso,
        )
    if len(gestioni_presenti) < 2:
        return _esiti_da_verificare(
            regole, periodi,
            "Sono indicati periodi di una sola gestione: il cumulo e la totalizzazione richiedono almeno due gestioni.",
            caso.sesso,
        )

    esiti: list[EsitoCumulo] = []
    for codice, regola in regole.items():
        mesi_utili = mesi_netti if codice == "totalizzazione_anzianita" else tutti
        soglia = _mesi_requisito(regola.get("contributi"), caso.sesso)
        eta_mesi = _mesi_requisito(regola.get("eta"))

        if (caso.pensione_diretta and codice.startswith(("cumulo", "totalizzazione"))):
            esiti.append(_esito(regola, codice, None, "escluso", len(mesi_utili), soglia,
                                sovrapposti, "La pensione diretta/AOI in una gestione interessata preclude l'uso di questo istituto."))
            continue

        if codice.startswith("totalizzazione") and gestioni_presenti & set(AUTONOMI):
            esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_utili), soglia, sovrapposti,
                                "Totalizzazione con artigiani o commercianti non ancora calcolata dal programma."))
            continue

        if codice.startswith("totalizzazione") and caso.ricongiunzione_accettata:
            data_domanda_ricongiunzione = caso.data_domanda_ricongiunzione
            if data_domanda_ricongiunzione is None:
                esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_utili), soglia,
                                    sovrapposti, "Manca la data della domanda di ricongiunzione: verificare con l'ente."))
                continue
            if data_domanda_ricongiunzione >= taglio_ricongiunzione:
                esiti.append(_esito(regola, codice, None, "escluso", len(mesi_utili), soglia,
                                    sovrapposti, "Domanda di ricongiunzione dal 03/03/2006 compreso: totalizzazione preclusa."))
                continue
            esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_utili), soglia,
                                sovrapposti, "Domanda anteriore al 03/03/2006: verificare la disciplina applicabile con l'ente."))
            continue

        maturazione_contributi = _data_maturazione(mesi_utili, soglia)
        if maturazione_contributi is None:
            esiti.append(_esito(regola, codice, False, "requisito_contributivo_mancante",
                                len(mesi_utili), soglia, sovrapposti,
                                "I mesi utili distinti non raggiungono il requisito."))
            continue

        # Anticipata in cumulo con contributi nel FPLD: servono anche 35 anni netti, in tutte le gestioni.
        netti_richiesti = _mesi_requisito(regola.get("contributi_netti"))
        if netti_richiesti and "FPLD" in gestioni_presenti:
            maturazione_netti = _data_maturazione(mesi_netti, netti_richiesti)
            if maturazione_netti is None:
                esiti.append(_esito(regola, codice, False, "requisito_35_anni_mancante",
                                    len(mesi_netti), netti_richiesti, sovrapposti,
                                    f"Mesi totali {len(tutti)}, ma al netto di malattia e disoccupazione "
                                    f"sono {len(mesi_netti)} su {netti_richiesti}."))
                continue
            maturazione_contributi = max(maturazione_contributi, maturazione_netti)

        maturazione_eta = None
        if eta_mesi is not None:
            maturazione_eta = aggiungi_mesi(caso.data_nascita, eta_mesi)
        maturazione = max(maturazione_contributi, maturazione_eta) if maturazione_eta else maturazione_contributi
        if maturazione > date(anno_regole, 12, 31):
            esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_utili), soglia,
                                sovrapposti,
                                f"La maturazione cade dopo il 31/12/{anno_regole}: i requisiti successivi non sono disponibili."))
            continue

        decorrenza = _data_decorrenza(maturazione, domanda, int(regola.get("finestra_mesi", 0)))
        esiti.append(_esito(regola, codice, True, "diritto_maturato", len(mesi_utili), soglia,
                            sovrapposti, f"Diritto verificato nel perimetro {_elenco_nomi(gestioni_presenti)}.",
                            maturazione, decorrenza))

    regola_ricongiunzione = {
        "nome": "Ricongiunzione",
        "norma": "L. 29/1979; L. 45/1990",
        "fonti": (),
    }
    esiti.append(_esito(regola_ricongiunzione, "ricongiunzione", None,
                        "costo_da_chiedere_all_ente", len(tutti), None,
                        sovrapposti, "Per conoscere l'onere, chiedere il preventivo all'ente competente."))
    return esiti
