"""Contributi scritti a mano, per chi non ha l'estratto conto INPS in XML.

Le righe diventano un file con la stessa forma dell'estratto INPS e passano dalla stessa lettura
(import_estratto.py): stesse regole, stessi controlli. Il file salvato si riapre come un estratto.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

from .import_estratto import SETTIMANE_ANNO, caso_da_estratto
from .input_caso import caso_da_dizionario
from .modelli import Caso

GESTIONI = {"FPLD": "Dipendente privato", "ART": "Artigiano", "COM": "Commerciante", "GS": "Gestione Separata"}
# Le descrizioni sono quelle che la lettura dell'estratto riconosce.
TIPI = ("Lavoro", "NASpI", "Disoccupazione", "Malattia", "Maternità", "Cassa integrazione", "Servizio militare")
SEGNO = "mariaPensioni, dati scritti a mano"


@dataclass(frozen=True)
class Persona:
    sesso: str  # "M" o "F"
    nascita: date
    aggiornato_al: date  # giorno a cui arrivano i contributi scritti
    nome: str = ""


@dataclass(frozen=True)
class Riga:
    dal: date
    al: date
    gestione: str = "FPLD"
    tipo: str = "Lavoro"
    settimane: float | None = None  # None: si contano dalle date, al massimo 52 l'anno
    retribuzione: float = 0.0  # di tutto il periodo, non al mese
    contributi: float = 0.0  # versati: servono solo nella Gestione Separata


def leggi_data(testo: str, fine: bool = False) -> date:
    """"15/03/2004", oppure solo "2004": il primo giorno dell'anno o, se `fine`, l'ultimo."""
    testo = testo.strip()
    if re.fullmatch(r"\d{4}", testo) and int(testo) > 0:
        return date(int(testo), 12, 31) if fine else date(int(testo), 1, 1)
    parti = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", testo)
    if not parti:
        raise ValueError(f"data «{testo}» non valida, scrivere gg/mm/aaaa oppure solo l'anno")
    giorno, mese, anno = map(int, parti.groups())
    try:
        return date(anno, mese, giorno)
    except ValueError:
        raise ValueError(f"la data «{testo}» non esiste") from None


def leggi_numero(testo: str) -> float:
    """Scrittura italiana: "12.345,67" e "12.345" sono migliaia, "12345.67" resta con i decimali."""
    pulito = testo.replace("€", "").replace(" ", "").strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d+(,\d+)?", pulito):
        return float(pulito.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d+\.\d+", pulito):
        return float(pulito)
    raise ValueError(f"numero «{testo.strip()}» non valido")


def _pezzi_per_anno(r: Riga) -> list[tuple[date, date, float]]:
    """Ogni anno toccato dalla riga, con la sua parte di giorni."""
    giorni = (r.al - r.dal).days + 1
    pezzi = []
    for anno in range(r.dal.year, r.al.year + 1):
        dal, al = max(r.dal, date(anno, 1, 1)), min(r.al, date(anno, 12, 31))
        pezzi.append((dal, al, ((al - dal).days + 1) / giorni))
    return pezzi


def _controlla(persona: Persona, righe: list[Riga]) -> None:
    if persona.sesso not in ("M", "F"):
        raise ValueError("Scegliere il sesso: i requisiti cambiano.")
    if not persona.nascita < persona.aggiornato_al:
        raise ValueError("La data di nascita deve venire prima della data dei contributi.")
    if not righe:
        raise ValueError("Scrivere almeno una riga di contributi.")
    if all(r.gestione == "GS" for r in righe):
        raise ValueError("Con la sola Gestione Separata il calcolo da qui non è ancora possibile.")
    mesi_gs: dict[int, int] = {}
    for n, r in enumerate(righe, 1):
        if r.gestione not in GESTIONI or r.tipo not in TIPI:
            raise ValueError(f"Riga {n}: gestione o tipo non riconosciuti.")
        if r.al < r.dal:
            raise ValueError(f"Riga {n}: la fine viene prima dell'inizio.")
        if r.dal <= persona.nascita:
            raise ValueError(f"Riga {n}: i contributi iniziano prima della nascita.")
        if r.al > persona.aggiornato_al:
            raise ValueError(f"Riga {n}: finisce dopo la data dei contributi. Per il lavoro futuro usare «Prova un'ipotesi».")
        if r.settimane is not None and not 0 < r.settimane <= ((r.al - r.dal).days + 1) / 7 + 1:
            raise ValueError(f"Riga {n}: il numero di settimane non è possibile in quel periodo.")
        if r.gestione == "GS":
            if r.dal < date(1996, 4, 1):
                raise ValueError(f"Riga {n}: la Gestione Separata esiste dal 01/04/1996.")
            if r.tipo != "Lavoro" or r.settimane is not None:
                raise ValueError(f"Riga {n}: nella Gestione Separata scrivere solo lavoro, senza settimane: contano i mesi.")
            if not r.retribuzione or not 5 <= 100 * r.contributi / r.retribuzione <= 50:
                raise ValueError(f"Riga {n}: per la Gestione Separata servono il reddito e i contributi versati del periodo.")
            for dal, al, _ in _pezzi_per_anno(r):
                mesi_gs[dal.year] = mesi_gs.get(dal.year, 0) + al.month - dal.month + 1
                if mesi_gs[dal.year] > 12:
                    raise ValueError(f"Riga {n}: più di 12 mesi di Gestione Separata nel {dal.year}.")


def _aggiungi(padre: ET.Element, nome: str, valore) -> ET.Element:
    nodo = ET.SubElement(padre, nome)
    if isinstance(valore, date):
        for parte, numero in (("Giorno", valore.day), ("Mese", valore.month), ("Anno", valore.year)):
            ET.SubElement(nodo, parte).text = str(numero)
    else:
        nodo.text = str(valore)
    return nodo


def in_xml(persona: Persona, righe: list[Riga]) -> bytes:
    """I dati nella forma dell'estratto INPS. Le righe di più anni si dividono in proporzione ai giorni."""
    _controlla(persona, righe)
    radice = ET.Element("EstrattoConto", scritto_da=SEGNO)
    anagrafica = ET.SubElement(radice, "DatiAnagrafici")
    _aggiungi(anagrafica, "Cognome", persona.nome.strip())
    _aggiungi(anagrafica, "Sesso", persona.sesso)
    _aggiungi(anagrafica, "DataNascita", persona.nascita)
    _aggiungi(ET.SubElement(radice, "Aggiornamento"), "DataEmissioneEstratto", persona.aggiornato_al)
    for r in sorted(righe, key=lambda r: (r.dal, r.al)):
        for dal, al, parte in _pezzi_per_anno(r):
            if r.gestione == "GS":
                voce = ET.SubElement(radice, "RigaMontanteParasubordinati")
                _aggiungi(voce, "Anno", dal.year)
                _aggiungi(voce, "Mesi", al.month - dal.month + 1)
                _aggiungi(voce, "RedditoImponibile", float(round(r.retribuzione * parte, 2)))
                _aggiungi(voce, "Contributi", float(round(r.contributi * parte, 2)))
                continue
            settimane = (float(min(SETTIMANE_ANNO, max(1, round(((al - dal).days + 1) / 7)))) if r.settimane is None
                         else round(r.settimane * parte, 4))
            voce = ET.SubElement(radice, "RigaContributi")
            _aggiungi(voce, "Dal", dal)
            _aggiungi(voce, "Al", al)
            _aggiungi(voce, "CodiceFondo", r.gestione)
            _aggiungi(voce, "TipoContribuzione", "Lavoro dipendente" if (r.gestione, r.tipo) == ("FPLD", "Lavoro") else r.tipo)
            _aggiungi(voce, "TipoContributo", "Settimane")
            _aggiungi(voce, "ContributiUtiliDiritto", float(settimane))
            _aggiungi(voce, "ContributiUtiliCalcolo", float(settimane))
            _aggiungi(voce, "RetribuzioneEuro", float(round(r.retribuzione * parte, 2)))
            if r.tipo == "NASpI":
                # Nota "O" dell'INPS: non vale per i 35 anni effettivi.
                _aggiungi(ET.SubElement(voce, "PrimaNota"), "Codice", "O")
    ET.indent(radice)
    return ET.tostring(radice, encoding="utf-8", xml_declaration=True)


def caso_da_righe(persona: Persona, righe: list[Riga]) -> Caso:
    dati, note = caso_da_estratto(BytesIO(in_xml(persona, righe)))
    caso = caso_da_dizionario(dati)
    caso.note_importazione = ["Contributi scritti a mano: confrontarli con un documento dell'INPS.", *note]
    return caso


def rileggi(percorso: str | Path) -> tuple[Persona, list[Riga]] | None:
    """Le righe di un file salvato da qui, per correggerle. None se è un vero estratto INPS."""
    radice = ET.parse(percorso).getroot()
    if radice.get("scritto_da") != SEGNO:
        return None
    try:
        return _righe_del_file(radice)
    except (AttributeError, TypeError) as errore:
        raise ValueError("Il file dei contributi scritti a mano è incompleto.") from errore


def _righe_del_file(radice: ET.Element) -> tuple[Persona, list[Riga]]:

    def giorno(nodo):
        return date(*(int(nodo.findtext(p)) for p in ("Anno", "Mese", "Giorno")))

    persona = Persona(radice.findtext("DatiAnagrafici/Sesso"), giorno(radice.find("DatiAnagrafici/DataNascita")),
                      giorno(radice.find("Aggiornamento/DataEmissioneEstratto")),
                      radice.findtext("DatiAnagrafici/Cognome") or "")
    righe = []
    for v in radice.findall("RigaContributi"):
        tipo = v.findtext("TipoContribuzione")
        righe.append(Riga(giorno(v.find("Dal")), giorno(v.find("Al")), v.findtext("CodiceFondo"),
                          "Lavoro" if tipo == "Lavoro dipendente" else tipo, float(v.findtext("ContributiUtiliDiritto")),
                          float(v.findtext("RetribuzioneEuro"))))
    prossimo: dict[int, int] = {}
    for v in radice.findall("RigaMontanteParasubordinati"):
        # Nel file ci sono solo i mesi: si rimettono in fila dall'inizio dell'anno, come fa il calcolo.
        anno, mesi = int(v.findtext("Anno")), int(v.findtext("Mesi"))
        primo = prossimo.get(anno, 4 if anno == 1996 else 1)
        prossimo[anno] = primo + mesi
        fine = date(anno + (primo + mesi > 12), (primo + mesi - 1) % 12 + 1, 1) - timedelta(days=1)
        righe.append(Riga(date(anno, primo, 1), fine, "GS", "Lavoro", None,
                          float(v.findtext("RedditoImponibile")), float(v.findtext("Contributi"))))
    return persona, sorted(righe, key=lambda r: (r.dal, r.al))
