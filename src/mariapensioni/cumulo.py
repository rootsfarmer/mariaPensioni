"""Diritto e importi in cumulo e totalizzazione.

Il calcolo usa periodi mensili espliciti e copre FPLD, artigiani, commercianti e
Gestione Separata.
Le regole sono lette da ``dati/cumulo.toml``; i casi fuori perimetro si fermano
con ``da_verificare``.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date

from .avvisi import Avvisi
from .date_utils import aggiungi_mesi, formatta_data, formatta_euro, primo_del_mese_successivo
from .diritto import MESI_RICERCA_SOGLIA
from .import_estratto import SETTIMANE_ANNO
from .modelli import INIZIO_CONTRIBUTIVO, Caso, Ipotesi, PeriodoAssicurativo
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


def _periodi_requisiti(regole: dict, codice: str) -> list[dict]:
    """Requisiti anno per anno. La pensione nella gestione autonoma usa quelli del cumulo."""
    return regole[regole[codice].get("requisiti_di", codice)]["periodi"]


def _maturazione(periodi: list[dict], mesi: set[int], caso: Caso, domanda: date,
                 fine_netti: date | None = None) -> tuple[date | None, dict]:
    """Prima data in cui si hanno i requisiti in vigore a quella data, come in diritto.maturazione.

    Chi li raggiunge entro il 31/12 conserva quelli dell'anno. Gli altri passano ai successivi, più alti.
    fine_netti: quando si raggiungono i 35 anni netti, se servono: valgono anche loro per l'anno.
    Se i contributi non bastano si indica il requisito in vigore alla domanda.
    """
    for i, periodo in enumerate(periodi):
        data = _data_maturazione(mesi, _mesi_requisito(periodo["contributi"], caso.sesso))
        if data is None:
            alla_domanda = [p for p in periodi if p["dal"] <= domanda]
            return None, max([periodo, *alla_domanda], key=lambda p: p["dal"])
        if eta := _mesi_requisito(periodo["eta"]):
            data = max(data, aggiungi_mesi(caso.data_nascita, eta))
        data = max(data, fine_netti or data)
        if i + 1 == len(periodi) or data < periodi[i + 1]["dal"]:
            return data, periodo


def _nomi_gestione_autonoma(periodi: list[PeriodoAssicurativo]) -> str:
    """Ultima gestione autonoma: è quella che liquida (art. 21 L. 613/1966). Se finiscono insieme, tutte e due."""
    fine = {}
    for p in periodi:
        g = _normalizza_gestione(p.gestione)
        if g in AUTONOMI:
            fine[g] = max(p.al, fine.get(g, p.al))
    return " o ".join(NOMI_GESTIONI[g] for g in AUTONOMI if fine.get(g) == max(fine.values()))


def _esiti_da_verificare(
    regole: dict,
    periodi: list[PeriodoAssicurativo],
    nota: str,
    sesso: str,
) -> list[EsitoCumulo]:
    tutti, mesi_netti, sovrapposti = _insiemi_mesi(periodi)
    esiti = []
    for codice, regola in regole.items():
        if codice.startswith("autonoma_"):
            continue  # con dati da correggere basta la riga del cumulo, che ha gli stessi requisiti
        utili = mesi_netti if codice == "totalizzazione_anzianita" else tutti
        soglia = _mesi_requisito(_periodi_requisiti(regole, codice)[0]["contributi"], sesso)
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


def _soglia_importo(caso: Caso, codice: str, normativa: Normativa) -> float | None:
    """Quante volte l'assegno sociale deve valere la pensione. None se c'è lavoro prima del 1996 o se non è richiesto."""
    if min(caso.primo_contributo, *(p.dal for p in caso.periodi)) < INIZIO_CONTRIBUTIVO:
        return None
    return normativa.regole_cumulo["prestazioni"][codice].get("soglia_assegno_sociale_contributivi_puri")


def _con_importo_minimo(caso: Caso, esito: EsitoCumulo, volte: float, normativa: Normativa, domanda: date,
                        calcola) -> EsitoCumulo:
    """Vecchiaia di chi ha solo contributi dal 1996: se l'importo non basta si prova un mese dopo l'altro.

    È lo stesso controllo di diritto.py, ma sul totale delle quote. `calcola`: dalla decorrenza all'importo.
    """
    periodi = _periodi_requisiti(normativa.regole_cumulo["prestazioni"], esito.codice)
    partenza = max(esito.data_maturazione, domanda)
    prima = None  # importo e soglia alla prima data, per spiegare lo spostamento
    for mesi in range(MESI_RICERCA_SOGLIA + 1):
        data = aggiungi_mesi(partenza, mesi)
        # L'età richiesta può aumentare durante l'attesa. I 20 anni di contributi ci sono già.
        in_vigore = [p for p in periodi if p["dal"] <= data] or periodi[:1]
        if mesi and aggiungi_mesi(caso.data_nascita, _mesi_requisito(in_vigore[-1]["eta"])) > data:
            continue
        decorrenza = _data_decorrenza(data, domanda, 0)
        importo, avvisi = calcola(decorrenza), Avvisi()
        soglia = volte * normativa.assegno_sociale(decorrenza.year, avvisi)
        prima = prima or (importo.lordo_mensile_13, soglia)
        if importo.lordo_mensile_13 >= soglia:
            break
    inizio = (f"Dal {formatta_data(esito.decorrenza)} l'importo sarebbe {formatta_euro(prima[0])} al mese, meno dell'assegno "
              f"sociale ({formatta_euro(prima[1])}) richiesto a chi ha solo contributi dal 1996 (art. 24, c. 7, DL 201/2011)")
    if importo.lordo_mensile_13 < soglia:
        testo = f"{inizio}. Non lo raggiunge neanche nei dieci anni successivi."
        futuri = caso.settimane_annue_future > 0 or caso.retribuzione_annua_futura > 0
        if futuri:
            testo += " I versamenti futuri non sono compresi e possono cambiare il risultato."
        return replace(esito, diritto=None if futuri else False, stato="da_verificare" if futuri else "importo_minimo_mancante",
                       data_maturazione=None, decorrenza=None, note=(*esito.note, testo), motivo_senza_importo=testo)
    if not mesi:
        return replace(esito, importo=importo, note=(*esito.note, "Importo minimo richiesto: pari all'assegno sociale."))
    avvisi.aggiungi(f"{inizio}: la decorrenza si sposta al {formatta_data(decorrenza)}.")
    return replace(esito, stato="diritto_maturabile", data_maturazione=data, decorrenza=decorrenza,
                   importo=replace(importo, avvisi=(*importo.avvisi, *avvisi)))


def valuta_cumulo(caso: Caso, normativa: Normativa, domanda: date,
                  ipotesi: Ipotesi | None = None) -> list[EsitoCumulo]:
    esiti = _diritto(caso, normativa, domanda)
    ipotesi = ipotesi or Ipotesi(data_elaborazione=domanda)
    for indice, esito in enumerate(esiti):
        if not (esito.codice.startswith(("cumulo_", "autonoma_", "totalizzazione_")) and esito.diritto and esito.decorrenza):
            continue
        volte = _soglia_importo(caso, esito.codice, normativa)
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

            def calcola(decorrenza, istituto=esito.codice.split("_")[0]):
                return calcola_importo(caso, righe, {g: m[0] for g, m in mesi.items()}, decorrenza, normativa, ipotesi,
                                       istituto=istituto)

            esiti[indice] = (_con_importo_minimo(caso, esito, volte, normativa, domanda, calcola) if volte else
                             replace(esito, importo=calcola(esito.decorrenza)))
        except ValueError as errore:
            motivo = str(errore)
            if volte:
                motivo += " Senza importo non si può verificare il minimo richiesto, pari all'assegno sociale."
            esiti[indice] = replace(esito, motivo_senza_importo=motivo)
    return esiti


def _diritto(caso: Caso, normativa: Normativa, domanda: date) -> list[EsitoCumulo]:
    """Calcola il solo diritto se il caso contiene periodi espliciti.

    Per le finestre, la domanda è la data di elaborazione del caso. I requisiti sono quelli
    dell'anno in cui si maturano; dopo l'ultimo anno in tabella si usano gli ultimi, con un avviso.
    """
    periodi = caso.periodi
    if not periodi:
        return []

    regole = normativa.regole_cumulo["prestazioni"]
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

    # Solo lavoro dipendente e autonomo: al posto del cumulo c'è la pensione nella gestione autonoma.
    # Con la Gestione Separata resta il cumulo.
    solo_autonoma = "GS" not in gestioni_presenti
    esiti: list[EsitoCumulo] = []
    for codice, regola in regole.items():
        if codice.startswith("cumulo_" if solo_autonoma else "autonoma_"):
            continue
        if solo_autonoma:
            regola = {**regola, "nome": regola["nome"].format(gestione=_nomi_gestione_autonoma(periodi))}
        if "FPLD" in gestioni_presenti and "solo_con_fpld" in regola:
            regola = {**regola, "note": [*regola.get("note", []), regola["solo_con_fpld"]]}
        mesi_utili = mesi_netti if codice == "totalizzazione_anzianita" else tutti
        requisiti = _periodi_requisiti(regole, codice)
        maturazione, periodo = _maturazione(requisiti, mesi_utili, caso, domanda)
        soglia = _mesi_requisito(periodo["contributi"], caso.sesso)

        if caso.pensione_diretta and codice.startswith("autonoma"):
            esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_utili), soglia, sovrapposti,
                                "C'è già una pensione diretta: verificare con l'INPS il supplemento "
                                "(art. 7 L. 155/1981) o la pensione con i soli contributi autonomi."))
            continue
        if (caso.pensione_diretta and codice.startswith(("cumulo", "totalizzazione"))):
            esiti.append(_esito(regola, codice, None, "escluso", len(mesi_utili), soglia,
                                sovrapposti, "La pensione diretta/AOI in una gestione interessata preclude l'uso di questo istituto."))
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

        if maturazione is None:
            esiti.append(_esito(regola, codice, False, "requisito_contributivo_mancante",
                                len(mesi_utili), soglia, sovrapposti,
                                "I mesi utili distinti non raggiungono il requisito."))
            continue

        note = [f"Diritto verificato nel perimetro {_elenco_nomi(gestioni_presenti)}."]
        # Anticipata con contributi nel FPLD: servono anche 35 anni netti, in tutte le gestioni.
        # Per la gestione autonoma manca un testo espresso: se incidono, l'esito resta da confermare.
        netti_richiesti = _mesi_requisito(regola.get("contributi_netti"))
        if netti_richiesti and "FPLD" in gestioni_presenti:
            maturazione_netti = _data_maturazione(mesi_netti, netti_richiesti)
            if maturazione_netti is None and codice.startswith("autonoma"):
                esiti.append(_esito(regola, codice, None, "da_verificare", len(mesi_netti), netti_richiesti, sovrapposti,
                                    f"Al netto di malattia e disoccupazione i mesi sono {len(mesi_netti)} su "
                                    f"{netti_richiesti}: chiedere all'INPS se i 35 anni netti servono anche in questa gestione."))
                continue
            if maturazione_netti is None:
                esiti.append(_esito(regola, codice, False, "requisito_35_anni_mancante",
                                    len(mesi_netti), netti_richiesti, sovrapposti,
                                    f"Mesi totali {len(tutti)}, ma al netto di malattia e disoccupazione "
                                    f"sono {len(mesi_netti)} su {netti_richiesti}."))
                continue
            senza_netti = maturazione
            maturazione, periodo = _maturazione(requisiti, mesi_utili, caso, domanda, maturazione_netti)
            soglia = _mesi_requisito(periodo["contributi"], caso.sesso)
            if maturazione is None:
                esiti.append(_esito(regola, codice, False, "requisito_contributivo_mancante",
                                    len(mesi_utili), soglia, sovrapposti,
                                    "I 35 anni netti arrivano dopo l'aumento dei requisiti: i mesi non bastano più."))
                continue
            if maturazione > senza_netti and codice.startswith("autonoma"):
                note.append("La data dipende dai 35 anni al netto di malattia e disoccupazione: "
                            "chiedere all'INPS se servono anche in questa gestione.")

        if maturazione > normativa.requisiti_definiti_fino_al:
            note.append(f"Requisiti successivi al {normativa.requisiti_definiti_fino_al:%d/%m/%Y} non ancora stabiliti: "
                        "si usano gli ultimi disponibili, la data può spostarsi.")
        if codice.startswith("autonoma") and "FPLD" in gestioni_presenti:
            mesi_fpld, netti_fpld, _ = _insiemi_mesi([p for p in periodi if _normalizza_gestione(p.gestione) == "FPLD"])
            fine_netti = _data_maturazione(netti_fpld, netti_richiesti) if netti_richiesti else None
            solo_fpld, _ = _maturazione(requisiti, mesi_fpld, caso, domanda, fine_netti)
            if solo_fpld and solo_fpld <= max(maturazione, domanda) and (fine_netti or not netti_richiesti):
                note.append("I soli contributi da dipendente danno già diritto: di regola si liquida la pensione da "
                            "dipendente. Questa va chiesta espressamente prima della liquidazione (msg. INPS 7145/2015).")

        decorrenza = _data_decorrenza(maturazione, domanda, int(regola.get("finestra_mesi", 0)))
        # Come per le pensioni ordinarie: una data futura non è un diritto già maturato.
        stato = "diritto_maturato" if maturazione <= domanda else "diritto_maturabile"
        esito = _esito(regola, codice, True, stato, len(mesi_utili), soglia,
                       sovrapposti, "", maturazione, decorrenza)
        esiti.append(replace(esito, note=(*esito.note, *note)))

    regola_ricongiunzione = {
        "nome": "Ricongiunzione",
        "norma": "L. 29/1979; L. 45/1990",
        "fonti": (),
    }
    esiti.append(_esito(regola_ricongiunzione, "ricongiunzione", None,
                        "costo_da_chiedere_all_ente", len(tutti), None,
                        sovrapposti, "Per conoscere l'onere, chiedere il preventivo all'ente competente."))
    return esiti
