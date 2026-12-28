"""Prepara la tabella delle addizionali comunali partendo dall'elenco ufficiale del Ministero.

Si usa una volta l'anno, dopo il 20 dicembre: da quella data l'elenco è completo e "0*" indica
i Comuni che non hanno l'addizionale.

1. Scaricare il CSV dell'anno dalla pagina del Dipartimento delle Finanze:
   https://www1.finanze.gov.it/finanze2/dipartimentopolitichefiscali/fiscalitalocale/nuova_addcomirpef/download/tabella.htm
2. python strumenti/aggiorna_addizionali.py FILE_SCARICATO.csv
3. Controllare i Comuni stampati a video e aggiornare a mano IRPEF e Regioni in dati/fisco.toml.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

USCITA = Path(__file__).resolve().parents[1] / "src" / "mariapensioni" / "dati" / "addizionali_comunali.csv"

# Condizioni che il programma non conosce: l'esenzione non si applica, ma si segnala.
CONDIZIONI = re.compile(r"famigli|nucle|figli|handicap|disab|isee|ultra|sessantacinque|proprietari|cassa|mobilit", re.I)
# Parole che indicano un altro tipo di reddito: senza la parola "pension" l'esenzione non riguarda i pensionati.
ALTRI_REDDITI = re.compile(r"lavoro|terren|abitazion|sportiv|fabbricat|altr[ie] |restanti|divers|impresa|assimilat|cud", re.I)
NON_PENSIONI = re.compile(r"diverso da quello da pensione", re.I)
IMPORTO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:[.,]\d{2})?|\d{4,}(?:[.,]\d{2})?")


def importi(testo: str) -> list[float]:
    """'da euro 15.000,01 fino a 28000.00' -> [15000.01, 28000.0]. Date e numeri di legge si saltano."""
    testo = re.sub(r"\d{1,2}[./]\d{1,2}[./]\d{4}|\d+/\d+", " ", testo)
    numeri = []
    for trovato in IMPORTO.findall(testo):
        intero, decimali = trovato, "0"
        if re.search(r"[.,]\d{2}$", trovato):
            intero, decimali = trovato[:-3], trovato[-2:]
        numeri.append(float(intero.replace(".", "") + "." + decimali))
    return numeri


def leggi_aliquote(voci: list[tuple[float, str]]) -> list[tuple[float, float]]:
    """Restituisce [(limite superiore, aliquota)], in ordine. Si ferma se le fasce non sono continue."""
    if len(voci) == 1 and "unica" in voci[0][1].lower():
        return [(float("inf"), voci[0][0])]
    fasce, precedente = [], 0.0
    for n, (aliquota, testo) in enumerate(voci, start=1):
        numeri = importi(testo)
        ultima = n == len(voci)
        if not numeri or len(numeri) > 2 or (ultima and len(numeri) != 1):
            raise ValueError(f"fascia non riconosciuta: {testo}")
        if (len(numeri) == 2 or ultima) and abs(numeri[0] - precedente) > 1:
            raise ValueError(f"fasce non continue: {testo}")
        if not ultima and len(numeri) == 1 and n > 1:
            raise ValueError(f"manca il limite della fascia: {testo}")
        precedente = numeri[-1]
        fasce.append((float("inf") if ultima else precedente, aliquota))
    return fasce


def leggi_esenzione(testi: list[str]) -> tuple[float, bool]:
    """Soglia che vale per chi ha solo la pensione, e se ci sono altre esenzioni da controllare a mano."""
    soglie, altre = [0.0], False
    for testo in testi:
        numeri = importi(testo)
        riguarda = "pension" in testo.lower() or not ALTRI_REDDITI.search(testo)
        if CONDIZIONI.search(testo) or (riguarda and not numeri):
            altre = True
        elif riguarda and not NON_PENSIONI.search(testo):
            soglie.append(numeri[0])
    # C'è un'esenzione, ma non è chiaro se vale anche per i pensionati.
    return max(soglie), altre or (bool(testi) and max(soglie) == 0)


def cifra(valore: float) -> str:
    """28000.0 -> '28000', 10329.14 -> '10329.14'."""
    return f"{valore:.4f}".rstrip("0").rstrip(".")


def main() -> None:
    with open(sys.argv[1], encoding="utf-8", errors="replace", newline="") as f:
        righe = list(csv.reader(f, delimiter=";"))[1:]
    uscita, da_controllare = [], []
    for r in righe:
        voci = [(r[i].strip(), " ".join(r[i + 1].split())) for i in range(8, 32, 2) if r[i].strip() or r[i + 1].strip()]
        esenzioni = [t for a, t in voci if t.lower().startswith("esenzione")]
        tasse = [(float(a.replace(",", ".")), t) for a, t in voci if a != "0*" and not t.lower().startswith("esenzione")]
        soglia, altre = leggi_esenzione(esenzioni)
        nota = "altre esenzioni" if altre else ""
        if altre or any(not t.startswith("Esenzione per redditi imponibili fino a euro") for t in esenzioni):
            da_controllare.append(f"{r[1]}: soglia {cifra(soglia)} {nota} <- {' / '.join(esenzioni)}")
        try:
            aliquote = leggi_aliquote(tasse) if tasse else []
        except ValueError as errore:
            aliquote, nota = [], "aliquota da verificare"
            da_controllare.append(f"{r[1]}: {errore}")
        testo = "|".join(f"{'' if limite == float('inf') else cifra(limite)}:{cifra(aliquota)}" for limite, aliquota in aliquote)
        uscita.append([r[0], r[1], r[2], testo, cifra(soglia) if soglia else "", nota])
    uscita.sort(key=lambda r: (r[1], r[2]))
    with open(USCITA, "w", encoding="utf-8", newline="") as f:
        scrivi = csv.writer(f, delimiter=";", lineterminator="\n")
        scrivi.writerow(["codice", "comune", "provincia", "aliquote", "esente_fino_a", "nota"])
        scrivi.writerows(uscita)
    print(f"{len(uscita)} Comuni scritti in {USCITA.name}. Da controllare a mano:")
    print("\n".join(da_controllare))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
