"""Resoconto senza dati anagrafici: da dare a un'IA o a chi non deve sapere chi è l'assistito.

Si tolgono:
- nome e data di nascita dell'assistito (resta l'età, che serve a capire il caso);
- le date di nascita dei figli (resta quanti sono);
- il GIORNO delle date di maturazione e delle date scritte nelle note. Per la vecchiaia la
  maturazione cade proprio nel giorno del compleanno (es. nata il 20/04/1962, matura il
  20/07/2029 a 67 anni e 3 mesi): dal giorno si risalirebbe alla data di nascita.
  Restano mese e anno; le decorrenze sono comunque sempre il primo del mese.

Restano importi, retribuzioni e contributi: senza nome non dicono chi è la persona.
Codice fiscale e indirizzo il programma non li legge mai.
"""

from __future__ import annotations

import re
from dataclasses import replace

from .simulazione import Risultato

# Una data completa nel testo, come "20/07/2029" (giorno/mese/anno).
DATA_COMPLETA = re.compile(r"\b\d{2}/(\d{2})/(\d{4})\b")


def senza_giorno(testo: str) -> str:
    """'matura il 20/07/2029' -> 'matura il 07/2029'."""
    return DATA_COMPLETA.sub(r"\1/\2", testo)


def anonimizza(r: Risultato) -> Risultato:
    """Copia del risultato senza dati anagrafici; il risultato originale non cambia."""
    caso = replace(r.caso, nome=None, data_nascita=None, date_nascita_figli=[])
    esiti = [
        replace(
            e,
            # si tiene solo il mese: il report e il JSON lo mostrano come "07/2029" e "2029-07"
            data_maturazione=e.data_maturazione.replace(day=1) if e.data_maturazione else None,
            note=[senza_giorno(n) for n in e.note],
        )
        for e in r.esiti
    ]
    verifiche = [replace(v, testo=senza_giorno(v.testo)) for v in r.verifiche]
    return replace(r, caso=caso, esiti=esiti, verifiche=verifiche, anonimo=True)
