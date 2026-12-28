"""Resoconto senza dati anagrafici: da dare a un'IA o a chi non deve sapere chi è l'assistito.

Si tolgono:
- nome e data di nascita dell'assistito (resta l'età, che serve a capire il caso);
- le date di nascita dei figli (resta quanti sono);
- il GIORNO delle date di maturazione e delle date scritte nelle note. Per la vecchiaia la
  maturazione cade proprio nel giorno del compleanno (es. nata il 20/04/1962, matura il
  20/07/2029 a 67 anni e 3 mesi): dal giorno si risalirebbe alla data di nascita.
  Restano mese e anno; le decorrenze sono comunque sempre il primo del mese.
  Le date di legge (es. 31/12/1995) restano intere: si toglie solo il giorno del compleanno.

Restano importi, retribuzioni e contributi. Anche il risultato anonimo è riservato.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import replace
from datetime import date

from .cumulo import _normalizza_gestione
from .import_estratto import NOMI_FONDI
from .simulazione import Risultato

# Una data completa nel testo, come "20/07/2029" (giorno/mese/anno).
DATA_COMPLETA = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")


def senza_giorno(testo: str, giorno_nascita: int) -> str:
    """Toglie il giorno solo dalle date che possono rivelare il compleanno.

    Nata il 20/04/1962: 'matura il 20/07/2029' -> 'matura il 07/2029'.
    Le date di legge restano intere: 'contributo dopo il 31/12/1995' non cambia.
    Chi è nato il 29, 30 o 31 compie gli anni a fine mese nei mesi più corti
    (es. 30/06): anche quei giorni si tolgono.
    """

    def sostituisci(m: re.Match) -> str:
        giorno, mese, anno = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            date(anno, mese, giorno)
        except ValueError:
            return m.group(0)
        fine_mese = calendar.monthrange(anno, mese)[1]
        if giorno == giorno_nascita or (giorno == fine_mese and giorno_nascita > giorno):
            return f"{m.group(2)}/{m.group(3)}"
        return m.group(0)

    return DATA_COMPLETA.sub(sostituisci, testo)


def _gestione_anonima(valore: str, fondi: dict[str, str]) -> str:
    """Conserva i nomi noti e i riepiloghi standard, mai gli appunti liberi."""
    if valore in NOMI_FONDI or valore in NOMI_FONDI.values():
        return valore
    if valore in fondi:
        return fondi[valore]
    codice = _normalizza_gestione(valore)
    if codice in {"FPLD", "GS", "ART", "COM"}:
        return valore
    return codice


def _riepilogo_anonimo(valore: str, fondi: dict[str, str]) -> str:
    # Solo l'ultimo separatore precede i dati numerici dell'estratto.
    fondo, _, nota = valore.rpartition(": ")
    if fondo and re.fullmatch(r"[0-9]{1,6} settimane \([0-9]{4}-[0-9]{4}\)", nota):
        return f"{_gestione_anonima(fondo, fondi)}: {nota}"
    return _gestione_anonima(valore, fondi)


def anonimizza(r: Risultato) -> Risultato:
    """Copia del risultato senza dati anagrafici; il risultato originale non cambia."""
    if r.anonimo:
        return r
    c = r.caso
    g = c.data_nascita.day
    # Numerazione locale al caso. Un'unica etichetta sommerebbe nel grafico
    # i contributi di fondi diversi. Lo stesso fondo mantiene il numero negli anni.
    fondi = {}
    for riga in c.contributi_per_anno:
        fondo = riga.gestione
        if _gestione_anonima(fondo, fondi) == "GESTIONE NON RICONOSCIUTA":
            fondi.setdefault(fondo, f"Fondo ignoto {len(fondi) + 1}")
    altre = None if c.altre_gestioni is None else [_riepilogo_anonimo(x, fondi) for x in c.altre_gestioni]
    sostituzioni = {x: y for x, y in zip(c.altre_gestioni or [], altre or []) if x.strip() and x != y}
    # Una singola nota può citare solo parte dell'elenco. Prima le etichette più lunghe.
    alternative = "|".join(re.escape(x) for x in sorted(sostituzioni, key=len, reverse=True))
    etichette = re.compile(r"(?<!\w)(?:" + alternative + r")(?=[,;.]|$)") if alternative else None
    nome = re.compile(r"(?<!\w)" + re.escape(c.nome) + r"(?!\w)", re.I) if c.nome else None

    def pulisci(testo: str) -> str:
        if etichette:
            testo = etichette.sub(lambda m: sostituzioni[m.group()], testo)
        if nome:
            testo = nome.sub("[nome omesso]", testo)
        for d in [c.data_nascita, *c.date_nascita_figli]:
            testo = testo.replace(d.isoformat(), d.strftime("%Y-%m"))
            testo = testo.replace(d.strftime("%d/%m/%Y"), d.strftime("%m/%Y"))
        return senza_giorno(testo, g)

    def righe_anonime(righe):
        return [replace(x, gestione=_gestione_anonima(x.gestione, fondi)) if x.gestione else x for x in righe]

    caso = replace(
        c, nome=None, data_nascita=None, date_nascita_figli=[], altre_gestioni=altre,
        periodi=righe_anonime(c.periodi), retribuzioni=righe_anonime(c.retribuzioni),
        contributi_per_anno=righe_anonime(c.contributi_per_anno),
        note_importazione=[pulisci(n) for n in c.note_importazione],
    )

    def senza_compleanno(esiti):
        return [
            replace(
                e,
                # si tiene solo il mese: il report e il JSON lo mostrano come "07/2029" e "2029-07"
                data_maturazione=e.data_maturazione.replace(day=1) if e.data_maturazione else None,
                note=[pulisci(n) for n in e.note],
            )
            for e in esiti
        ]

    def senza_giorno_cumulo(esiti):
        return [
            replace(
                e,
                data_maturazione=e.data_maturazione.replace(day=1) if e.data_maturazione else None,
                note=tuple(pulisci(n) for n in e.note),
                motivo_senza_importo=(pulisci(e.motivo_senza_importo)
                                      if e.motivo_senza_importo is not None else None),
            )
            for e in esiti
        ]

    verifiche = [replace(v, testo=pulisci(v.testo)) for v in r.verifiche]
    return replace(
        r,
        caso=caso,
        ipotesi=replace(r.ipotesi, residenza=r.ipotesi.residenza and r.ipotesi.residenza.senza_nome()),
        avvisi=[pulisci(n) for n in r.avvisi],
        esiti=senza_compleanno(r.esiti),
        esiti_computo=senza_compleanno(r.esiti_computo),
        esiti_cumulo=senza_giorno_cumulo(r.esiti_cumulo),
        verifiche=verifiche,
        anonimo=True,
    )
