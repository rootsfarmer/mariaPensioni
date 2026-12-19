"""Dall'estratto INPS ai periodi mensili che servono per cumulo e totalizzazione.

L'estratto dà settimane; il cumulo conta mesi interi. Come si passa dalle une agli altri:
- per ogni anno si contano le settimane (massimo 52) e si trasformano in mesi: 52 settimane = 12 mesi;
- i mesi si mettono dove c'è stato davvero lavoro, scegliendo quelli con più giorni coperti;
- l'avanzo (meno di un mese) passa all'anno dopo, così in tutto si perde meno di un mese per ogni tipo;
- non si contano mai più mesi di quelli che risultano dalle settimane.
Esempio: 26 settimane tra il 10 marzo e il 20 settembre -> 6 mesi, da aprile a settembre.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date

SETTIMANE_ANNO = 52

# Tipo della riga dell'estratto -> tipo del periodo nel caso. L'ordine conta: se in un anno
# ci sono più di 52 settimane, si tengono prima quelle di lavoro.
TIPI = {
    None: "lavoro",
    "disoccupazione": "disoccupazione",
    "altra_disoccupazione": "disoccupazione",
    "malattia": "malattia",
    "altra": "altra_figurativa",
}


def _giorni_coperti(righe: list) -> dict[int, int]:
    """Giorni coperti in ogni mese (1-12) dalle righe di uno stesso anno."""
    giorni: dict[int, int] = defaultdict(int)
    for r in righe:
        for mese in range(r.dal.month, r.al.month + 1):
            primo = r.dal.day if mese == r.dal.month else 1
            ultimo = r.al.day if mese == r.al.month else calendar.monthrange(r.al.year, mese)[1]
            giorni[mese] += ultimo - primo + 1
    return giorni


def _mesi_di_una_gestione(righe: list, limite: date) -> dict[tuple[int, int], str]:
    """Mesi utili {(anno, mese): tipo} di una gestione. Si fermano al mese concluso entro `limite`."""
    per_anno: dict[int, list] = defaultdict(list)
    for r in righe:
        per_anno[r.dal.year].append(r)
    mesi: dict[tuple[int, int], str] = {}
    avanzo: dict[str | None, float] = defaultdict(float)
    for anno in sorted(per_anno):
        spazio = float(SETTIMANE_ANNO)
        for tipo in TIPI:
            del_tipo = [r for r in per_anno[anno] if r.tipo_figurativa == tipo and r.settimane_diritto > 0]
            settimane = min(sum(r.settimane_diritto for r in del_tipo), spazio)
            if settimane <= 0:
                continue
            spazio -= settimane
            coperti = _giorni_coperti(del_tipo)
            liberi = [
                m for m in coperti
                if (anno, m) not in mesi and date(anno, m, calendar.monthrange(anno, m)[1]) <= limite
            ]
            da_contare = avanzo[tipo] + settimane * 12 / SETTIMANE_ANNO
            # la piccola aggiunta evita che 25,999999 diventi 25
            scelti = sorted(liberi, key=lambda m: (-coperti[m], m))[: int(da_contare + 1e-6)]
            avanzo[tipo] = min(da_contare - len(scelti), 1.0)
            for m in scelti:
                mesi[(anno, m)] = TIPI[tipo]
    return mesi


def periodi_da_righe(righe: list, limite: date) -> list[dict]:
    """Periodi [[periodi]] del caso: mesi consecutivi della stessa gestione e dello stesso tipo, uniti."""
    per_fondo: dict[str, list] = defaultdict(list)
    for r in righe:
        per_fondo[r.fondo].append(r)
    periodi: list[dict] = []
    for fondo, righe_fondo in per_fondo.items():
        precedente = None
        for (anno, mese), tipo in sorted(_mesi_di_una_gestione(righe_fondo, limite).items()):
            fine = date(anno, mese, calendar.monthrange(anno, mese)[1])
            if precedente == (anno * 12 + mese - 1, tipo):
                periodi[-1]["al"] = fine
            else:
                periodi.append({"gestione": fondo, "dal": date(anno, mese, 1), "al": fine, "tipo": tipo})
            precedente = (anno * 12 + mese, tipo)
    return periodi
