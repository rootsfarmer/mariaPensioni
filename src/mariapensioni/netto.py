"""Netto stimato della pensione: dal lordo annuo si tolgono IRPEF e addizionali.

Vale per un anno intero, per chi ha solo la pensione. Non conosce familiari a carico,
disabilità, altri redditi, cessioni del quinto e altre trattenute: per questo è una stima.
Le regole sono in dati/fisco.toml e dati/addizionali_comunali.csv.
"""
from __future__ import annotations

import csv
import tomllib
import unicodedata
from dataclasses import dataclass, replace
from functools import cache
from importlib import resources
from math import floor

from .errori import ErroreConDettagli

INFINITO = float("inf")
MENSILITA = 13
Scaglioni = tuple[tuple[float, float], ...]  # (limite superiore, aliquota in percentuale)


@dataclass(frozen=True)
class Comune:
    nome: str
    provincia: str
    aliquote: Scaglioni  # vuoto: il Comune non ha l'addizionale
    esente_fino_a: float
    nota: str

    @property
    def etichetta(self) -> str:
        return f"{self.nome} ({self.provincia})" if self.provincia else self.nome

    @property
    def aliquota_ignota(self) -> bool:
        return self.nota == "aliquota da verificare"


@dataclass(frozen=True)
class Residenza:
    """Regione e Comune del pensionato. Il Comune può mancare."""

    regione: str
    comune: Comune | None = None

    def senza_nome(self) -> "Residenza":
        """Per i risultati anonimi: restano le aliquote, non il nome del Comune."""
        if self.comune is None:
            return self
        return replace(self, comune=replace(self.comune, nome="Comune indicato", provincia=""))


@dataclass(frozen=True)
class Netto:
    lordo_annuo: float
    irpef: float
    regionale: float
    comunale: float

    @property
    def annuo(self) -> float:
        return self.lordo_annuo - self.irpef - self.regionale - self.comunale

    @property
    def mensile(self) -> float:
        return self.annuo / MENSILITA


# --- Tabelle ----------------------------------------------------------------------


@cache
def fisco() -> dict:
    testo = (resources.files("mariapensioni") / "dati" / "fisco.toml").read_text(encoding="utf-8")
    return tomllib.loads(testo)


def _nome_leggibile(maiuscolo: str) -> str:
    """MONTERONI DI LECCE -> Monteroni di Lecce."""
    piccole = {"di", "del", "della", "delle", "dei", "degli", "dello", "d", "da", "in", "a", "al", "alla", "ai",
               "e", "ed", "con", "sul", "sulla", "su", "la", "il", "lo", "nel", "nell", "dell", "sull", "all", "per"}
    parole, corrente = [], ""
    for lettera in maiuscolo.lower() + " ":
        if lettera.isalpha():
            corrente += lettera
            continue
        if corrente:
            parole.append(corrente if corrente in piccole and parole else corrente.capitalize())
        parole.append(lettera)
        corrente = ""
    return "".join(parole).strip()


@cache
def comuni() -> tuple[Comune, ...]:
    """Tutti i Comuni dell'elenco del Ministero, in ordine alfabetico."""
    testo = (resources.files("mariapensioni") / "dati" / "addizionali_comunali.csv").read_text(encoding="utf-8")
    elenco = []
    for riga in csv.DictReader(testo.splitlines(), delimiter=";"):
        aliquote = []
        for fascia in filter(None, riga["aliquote"].split("|")):  # es. "15000:0.8|:1.2"
            limite, aliquota = fascia.split(":")
            aliquote.append((float(limite) if limite else INFINITO, float(aliquota)))
        elenco.append(Comune(_nome_leggibile(riga["comune"]), riga["provincia"], tuple(aliquote),
                             float(riga["esente_fino_a"] or 0), riga["nota"]))
    return tuple(elenco)


@cache
def regioni() -> dict[str, str]:
    """Sigla della provincia -> Regione."""
    return {sigla: nome for nome, dati in fisco()["regionale"]["regioni"].items() for sigla in dati["province"]}


def comuni_della_regione(regione: str) -> list[Comune]:
    return [c for c in comuni() if regioni()[c.provincia] == regione]


def _semplice(testo: str) -> str:
    """Per i confronti: senza accenti, apostrofi, trattini e maiuscole."""
    senza_accenti = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode()
    return "".join(x for x in senza_accenti.lower() if x.isalnum())


def trova_residenza(regione: str | None = None, comune: str | None = None) -> Residenza | None:
    """Legge ciò che scrive l'utente: "Puglia", "Lecce", "Castro (LE)". Il Comune basta da solo."""
    nome_regione = None
    if regione and regione.strip():
        nome_regione = next((n for n in fisco()["regionale"]["regioni"] if _semplice(n) == _semplice(regione)), None)
        if nome_regione is None:
            elenco = ", ".join(fisco()["regionale"]["regioni"])
            raise ErroreConDettagli(f"Regione non riconosciuta: {regione!r}. Valori ammessi: {elenco}.",
                                    f"Regione non riconosciuta. Valori ammessi: {elenco}.")
    if not comune or not comune.strip():
        return Residenza(nome_regione) if nome_regione else None
    cercato = _semplice(comune)
    trovati = [c for c in comuni() if cercato in (_semplice(c.nome), _semplice(c.etichetta))
               and (nome_regione is None or regioni()[c.provincia] == nome_regione)]
    if not trovati:
        raise ErroreConDettagli(f"Comune non trovato: {comune!r}. Controllare il nome e la Regione.",
                                "Comune non trovato. Controllare il nome e la Regione.")
    if len(trovati) > 1:
        raise ErroreConDettagli("Ci sono più Comuni con questo nome. Scrivere anche la provincia: "
                                + ", ".join(c.etichetta for c in trovati) + ".",
                                "Ci sono più Comuni con questo nome. Scrivere anche la provincia, per esempio Nome (LE).")
    return Residenza(regioni()[trovati[0].provincia], trovati[0])


# --- Calcolo ----------------------------------------------------------------------


def imposta_a_scaglioni(reddito: float, scaglioni) -> float:
    """Ogni aliquota si applica solo alla parte di reddito della sua fascia."""
    totale = precedente = 0.0
    for limite, aliquota in scaglioni:
        totale += max(0.0, min(reddito, limite) - precedente) * aliquota / 100
        precedente = limite
    return totale


def _rapporto(numeratore: float, denominatore: float) -> float:
    """Prime quattro cifre decimali, senza arrotondare (TUIR, art. 13, c. 6)."""
    return floor(round(numeratore / denominatore * 10_000, 6)) / 10_000


def detrazione_pensione(reddito: float) -> float:
    d = fisco()["detrazione_pensione"]
    if reddito <= d["piena_fino_a"]:
        return d["piena"]
    if reddito <= d["media_fino_a"]:
        detrazione = d["base"] + d["aggiunta"] * _rapporto(d["media_fino_a"] - reddito,
                                                         d["media_fino_a"] - d["piena_fino_a"])
    elif reddito < d["zero_da"]:
        detrazione = d["base"] * _rapporto(d["zero_da"] - reddito, d["zero_da"] - d["media_fino_a"])
    else:
        return 0.0
    if d["aumento_oltre"] < reddito <= d["aumento_fino_a"]:
        detrazione += d["aumento"]
    return detrazione


def addizionale_regionale(reddito: float, regione: str) -> float:
    regole = fisco()["regionale"]["regioni"][regione]
    agevolata = regole.get("agevolata")
    if agevolata and reddito <= agevolata["fino_a"]:
        return reddito * agevolata["aliquota"] / 100
    imposta = imposta_a_scaglioni(reddito, regole["scaglioni"])
    for d in regole.get("detrazioni", []):
        if d["oltre"] < reddito <= d["fino_a"]:
            parte = min(1.0, (reddito - d["oltre"]) / d["cresce_in"]) if "cresce_in" in d else 1.0
            imposta -= d["importo"] * parte
    return max(0.0, imposta)


def addizionale_comunale(reddito: float, comune: Comune) -> float:
    # Superata la soglia di esenzione si paga su tutto il reddito, non solo sull'eccedenza.
    if reddito <= comune.esente_fino_a:
        return 0.0
    return imposta_a_scaglioni(reddito, comune.aliquote)


def calcola_netto(lordo_annuo: float, residenza: Residenza | None = None) -> Netto:
    """Esempio: 18.000 euro lordi, Puglia, Comune allo 0,8% -> 14.796,16 netti."""
    irpef = max(0.0, imposta_a_scaglioni(lordo_annuo, fisco()["irpef"]["scaglioni"]) - detrazione_pensione(lordo_annuo))
    if irpef == 0 or residenza is None:
        # Chi non deve IRPEF non deve nemmeno le addizionali (D.Lgs. 446/1997, art. 50; D.Lgs. 360/1998, art. 1).
        return Netto(lordo_annuo, irpef, 0.0, 0.0)
    return Netto(lordo_annuo, irpef, addizionale_regionale(lordo_annuo, residenza.regione),
                 addizionale_comunale(lordo_annuo, residenza.comune) if residenza.comune else 0.0)


def spiega_netto(residenza: Residenza | None) -> str:
    """Che cosa comprende la stima, da scrivere vicino agli importi."""
    inizio = f"Netto stimato per chi ha solo la pensione, senza familiari a carico, con IRPEF {fisco()['anno']}"
    if residenza is None:
        return inizio + ". Mancano le addizionali: indicare Regione e Comune."
    comune, inizio = residenza.comune, inizio + f", addizionale regionale ({residenza.regione})"
    if comune is None:
        return inizio + ". Manca l'addizionale comunale: indicare il Comune."
    if comune.aliquota_ignota:
        return inizio + ". Manca l'addizionale comunale: l'aliquota va verificata con il Comune."
    # Nei risultati anonimi il nome è già "Comune indicato", senza provincia.
    dove = f"di {comune.etichetta}" if comune.provincia else "del Comune indicato"
    return (inizio + f" e comunale {dove}."
            + (" Il Comune prevede altre esenzioni non considerate." if comune.nota else ""))


def limiti_netto() -> str:
    """Condizioni meno urgenti: stanno nel dettaglio."""
    return (f"Il netto vale per un anno intero e non considera disabilità, altri redditi e altre trattenute. "
            f"Le regole {fisco()['anno']} sono usate anche per gli anni successivi.")
