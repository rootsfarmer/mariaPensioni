"""Resoconto senza dati anagrafici: da dare a un'IA o a chi non deve sapere chi è l'assistito.

Si tolgono:
- nome e data di nascita dell'assistito (resta l'età, che serve a capire il caso);
- le date di nascita dei figli (resta quanti sono);
- il GIORNO delle date di maturazione e delle date scritte nelle note. Per la vecchiaia la
  maturazione cade proprio nel giorno del compleanno (es. nata il 20/04/1962, matura il
  20/07/2029 a 67 anni e 3 mesi): dal giorno si risalirebbe alla data di nascita.
  Restano mese e anno; le decorrenze sono comunque sempre il primo del mese.
  Le date di legge (es. 31/12/1995) restano intere: si toglie solo il giorno del compleanno.

Restano importi, retribuzioni e contributi: senza nome non dicono chi è la persona.
Codice fiscale e indirizzo il programma non li legge mai.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta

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
        fine_mese = (date(anno + (mese == 12), mese % 12 + 1, 1) - timedelta(days=1)).day
        if giorno == giorno_nascita or (giorno == fine_mese and giorno_nascita > giorno):
            return f"{m.group(2)}/{m.group(3)}"
        return m.group(0)

    return DATA_COMPLETA.sub(sostituisci, testo)


def anonimizza(r: Risultato) -> Risultato:
    """Copia del risultato senza dati anagrafici; il risultato originale non cambia."""
    g = r.caso.data_nascita.day
    caso = replace(r.caso, nome=None, data_nascita=None, date_nascita_figli=[])
    def senza_compleanno(esiti):
        return [
            replace(
                e,
                # si tiene solo il mese: il report e il JSON lo mostrano come "07/2029" e "2029-07"
                data_maturazione=e.data_maturazione.replace(day=1) if e.data_maturazione else None,
                note=[senza_giorno(n, g) for n in e.note],
            )
            for e in esiti
        ]

    def senza_giorno_cumulo(esiti):
        return [
            replace(
                e,
                data_maturazione=e.data_maturazione.replace(day=1) if e.data_maturazione else None,
            )
            for e in esiti
        ]

    def senza_figli(testo: str) -> str:
        # le date di nascita dei figli, se compaiono intere, restano solo come mese e anno
        for d in r.caso.date_nascita_figli:
            testo = testo.replace(d.strftime("%d/%m/%Y"), d.strftime("%m/%Y"))
        return testo

    verifiche = [replace(v, testo=senza_figli(senza_giorno(v.testo, g))) for v in r.verifiche]
    return replace(
        r,
        caso=caso,
        esiti=senza_compleanno(r.esiti),
        esiti_computo=senza_compleanno(r.esiti_computo),
        esiti_cumulo=senza_giorno_cumulo(r.esiti_cumulo),
        verifiche=verifiche,
        anonimo=True,
    )
