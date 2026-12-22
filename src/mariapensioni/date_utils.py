"""Funzioni sulle date usate nei calcoli previdenziali."""

from __future__ import annotations

import calendar
from datetime import date


def aggiungi_mesi(d: date, mesi: int) -> date:
    """Somma (o sottrae) mesi a una data; il giorno si ferma all'ultimo del mese."""
    indice = d.month - 1 + mesi
    anno = d.year + indice // 12
    mese = indice % 12 + 1
    giorno = min(d.day, calendar.monthrange(anno, mese)[1])
    return date(anno, mese, giorno)


def primo_del_mese_successivo(d: date) -> date:
    return aggiungi_mesi(date(d.year, d.month, 1), 1)


def eta_in_mesi(nascita: date, d: date) -> int:
    """Età in mesi compiuti alla data d."""
    mesi = (d.year - nascita.year) * 12 + d.month - nascita.month
    if aggiungi_mesi(nascita, mesi) > d:
        mesi -= 1
    return mesi


def formatta_data(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "-"


def formatta_mese(d: date | None) -> str:
    """Solo mese e anno, senza il giorno: '07/2029' (resoconto anonimo)."""
    return d.strftime("%m/%Y") if d else "-"


def formatta_mesi(mesi: int) -> str:
    anni, resto = divmod(mesi, 12)
    parti = []
    if anni:
        parti.append(f"{anni} ann{'o' if anni == 1 else 'i'}")
    if resto:
        parti.append(f"{resto} mes{'e' if resto == 1 else 'i'}")
    return " e ".join(parti) or "0 mesi"


def formatta_euro(valore: float | None) -> str:
    if valore is None:
        return "-"
    testo = f"{valore:,.2f}"
    return testo.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def settimane_in_anni_mesi(settimane: float) -> str:
    """52 settimane = 1 anno; 52/12 settimane = 1 mese."""
    mesi = int(settimane * 12 // 52)
    return formatta_mesi(mesi)


def formatta_settimane(valore: float) -> str:
    """Solo per la lettura. Una frazione positiva non deve apparire come zero."""
    if 0 < valore < 0.0001:
        return "<0,0001"
    testo = f"{valore:,.4f}".rstrip("0").rstrip(".")
    return testo.translate(str.maketrans(",.", ".,"))


def servizio_equivalente(settimane: float) -> str:
    """Inversa della conversione del servizio pubblico usata dall'importatore.

    È una durata equivalente del totale utile, non un intervallo di calendario.
    """
    giorni_totali = round(settimane * 360 / 52, 8)
    if settimane > 0 and not giorni_totali:
        return "meno di un giorno"
    anni, resto = divmod(giorni_totali, 360)
    mesi, giorni = divmod(resto, 30)
    parti = []
    if anni:
        parti.append(f"{int(anni)} {'anno' if anni == 1 else 'anni'}")
    if mesi:
        parti.append(f"{int(mesi)} {'mese' if mesi == 1 else 'mesi'}")
    if giorni:
        numero = f"{giorni:.8f}".rstrip("0").rstrip(".").replace(".", ",")
        parti.append(f"{numero} {'giorno' if giorni == 1 else 'giorni'}")
    if len(parti) > 1:
        return ", ".join(parti[:-1]) + " e " + parti[-1]
    return parti[0] if parti else "0 giorni"
