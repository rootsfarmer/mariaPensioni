"""Dati di ingresso di una simulazione."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

INIZIO_CONTRIBUTIVO = date(1996, 1, 1)


@dataclass(kw_only=True)
class AnnoRetributivo:
    """Retribuzione imponibile di un anno, come da estratto conto."""

    anno: int
    imponibile: float
    aliquota: float | None = None  # percentuale; se assente vale quella della gestione


@dataclass(kw_only=True)
class Caso:
    """Posizione contributiva dell'assistito."""

    nome: str = "Assistito"
    sesso: str  # "M" o "F"
    data_nascita: date
    gestione: str = "FPLD"
    data_riferimento: date  # data dell'estratto conto
    primo_contributo: date
    settimane_totali: float  # settimane utili al diritto alla data di riferimento
    settimane_figurative: float = 0  # tutta la contribuzione figurativa
    settimane_figurative_disoccupazione: float = 0  # di cui NASpI e disoccupazione
    settimane_figurative_malattia: float = 0  # di cui malattia
    # Dati che, se assenti (None), generano una domanda nelle verifiche.
    numero_figli: int | None = None
    date_nascita_figli: list[date] = field(default_factory=list)
    servizio_militare: bool | None = None  # True se svolto (già in estratto o da accreditare)
    altre_gestioni: list[str] | None = None  # [] = nessuna altra gestione
    retribuzioni: list[AnnoRetributivo] = field(default_factory=list)
    retribuzione_annua_futura: float = 0.0
    settimane_annue_future: float = 52.0
    data_cessazione: date | None = None  # None: lavora fino alla pensione

    def __post_init__(self) -> None:
        self.sesso = self.sesso.upper()
        if self.sesso not in ("M", "F"):
            raise ValueError("sesso deve essere 'M' o 'F'")
        figurative_parziali = self.settimane_figurative_disoccupazione + self.settimane_figurative_malattia
        if figurative_parziali > self.settimane_figurative:
            raise ValueError("Le figurative per disoccupazione e malattia superano il totale delle figurative.")
        if self.settimane_figurative > self.settimane_totali:
            raise ValueError("Le settimane figurative superano le settimane totali.")

    @property
    def contributivo_puro(self) -> bool:
        return self.primo_contributo >= INIZIO_CONTRIBUTIVO

    def ancora_al_lavoro(self, d: date) -> bool:
        return self.data_cessazione is None or d <= self.data_cessazione


@dataclass(kw_only=True)
class Ipotesi:
    """Ipotesi del calcolo per i dati non ancora noti."""

    tasso_capitalizzazione_futuro: float = 0.03
    data_elaborazione: date = field(default_factory=date.today)
