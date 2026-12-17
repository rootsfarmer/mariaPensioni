"""Dati di ingresso di una simulazione."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

INIZIO_CONTRIBUTIVO = date(1996, 1, 1)
SETTIMANE_18_ANNI = 936  # 18 anni x 52: soglia al 31/12/1995 tra sistema misto e retributivo


@dataclass(kw_only=True)
class AnnoRetributivo:
    """Retribuzione imponibile di un anno, come da estratto conto."""

    anno: int
    imponibile: float
    settimane: float = 52  # settimane retribuite nell'anno (servono per le medie delle quote A e B)
    aliquota: float | None = None  # percentuale; se assente vale quella della gestione
    # Gestione dell'anno (FPLD, ART, COM, GS); se assente, la gestione del caso.
    # Le righe di un'altra gestione entrano solo nel computo in Gestione Separata.
    gestione: str | None = None


@dataclass(kw_only=True)
class ContributiAnno:
    """Settimane di un anno in una gestione, per i grafici della situazione contributiva."""

    anno: int
    gestione: str  # FPLD, COM, ART, EXT...
    effettive: float = 0  # lavoro
    figurative: float = 0  # disoccupazione, malattia, maternità...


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
    # di cui NASpI, ASpI, mini-ASpI, DIS-COLL (nota "O" dell'estratto): utili per l'anticipata, non per i 35 anni effettivi
    settimane_figurative_disoccupazione: float = 0
    # di cui altra disoccupazione (agricola, ordinaria, mobilità): utile per l'anticipata,
    # ma esclusa dai 35 anni di contribuzione effettiva
    settimane_figurative_altra_disoccupazione: float = 0
    settimane_figurative_malattia: float = 0  # di cui malattia
    # Solo per chi ha contributi prima del 1996 (sistema misto o retributivo):
    settimane_al_1992: float | None = None  # settimane al 31/12/1992 -> quota A
    settimane_al_1995: float | None = None  # settimane al 31/12/1995 -> sistema e quota B
    settimane_al_2011: float | None = None  # settimane al 31/12/2011 -> quota B se 18 anni al 1995
    # Dati che, se assenti (None), generano una domanda nelle verifiche.
    numero_figli: int | None = None
    date_nascita_figli: list[date] = field(default_factory=list)
    servizio_militare: bool | None = None  # True se svolto (già in estratto o da accreditare)
    altre_gestioni: list[str] | None = None  # [] = nessuna altra gestione
    retribuzioni: list[AnnoRetributivo] = field(default_factory=list)
    # Settimane anno per anno e per gestione (dall'estratto XML): servono solo ai grafici.
    contributi_per_anno: list[ContributiAnno] = field(default_factory=list)
    retribuzione_annua_futura: float = 0.0
    settimane_annue_future: float = 52.0
    # Aliquota (%) dei contributi futuri: serve solo nella Gestione Separata, dove dipende
    # dal tipo di attività (es. 33% collaboratori, 25% professionisti senza cassa).
    aliquota_futura: float | None = None
    # Settimane nella Gestione Separata NON coincidenti con quelle della gestione del caso:
    # contano solo con il computo (DM 282/1996).
    settimane_gestione_separata: float = 0
    data_cessazione: date | None = None  # None: lavora fino alla pensione
    # Ipotesi di opzione per il calcolo contributivo (art. 1, c. 23, L. 335/1995).
    # Non si scrive nel file del caso: la imposta il programma per il confronto.
    opzione_contributiva: bool = False
    # Computo nella Gestione Separata (DM 282/1996): tutti i contributi, anche delle altre
    # gestioni, calcolati con il contributivo nella Gestione Separata. È irrevocabile:
    # nel file del caso si scrive solo se è già stato chiesto; altrimenti il programma lo
    # imposta da sé per il confronto.
    computo_gs: bool = False
    # Avvertenze nate dalla lettura dell'estratto XML (es. giornate agricole approssimate):
    # finiscono tra le ipotesi e i limiti del resoconto.
    note_importazione: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.sesso = self.sesso.upper()
        if self.sesso not in ("M", "F"):
            raise ValueError("sesso deve essere 'M' o 'F'")
        figurative_parziali = (
            self.settimane_figurative_disoccupazione
            + self.settimane_figurative_altra_disoccupazione
            + self.settimane_figurative_malattia
        )
        if figurative_parziali > self.settimane_figurative:
            raise ValueError("Le figurative per disoccupazione e malattia superano il totale delle figurative.")
        if self.settimane_figurative > self.settimane_totali:
            raise ValueError("Le settimane figurative superano le settimane totali.")

    @property
    def contributivo_puro(self) -> bool:
        """Primo contributo dopo il 1995."""
        return self.primo_contributo >= INIZIO_CONTRIBUTIVO

    @property
    def contributivo_integrale(self) -> bool:
        """Anche gli anni prima del 1996 calcolati con il contributivo: opzione o computo."""
        return self.opzione_contributiva or self.computo_gs

    @property
    def calcolo_contributivo(self) -> bool:
        """Pensione calcolata tutta con il contributivo: per data del primo contributo, opzione o computo."""
        return self.contributivo_puro or self.contributivo_integrale

    @property
    def regole_contributivi_puri(self) -> bool:
        """Requisiti e soglie di chi ha iniziato dopo il 1995 (pensioni a 64 e 71 anni, importi minimi).

        Valgono anche con il computo (msg. INPS 219/2013, punto 7), non con l'opzione (punto 6.1).
        """
        return self.contributivo_puro or self.computo_gs

    @property
    def settimane_complessive(self) -> float:
        """Settimane utili al diritto: con il computo si aggiungono quelle della Gestione Separata."""
        return self.settimane_totali + (self.settimane_gestione_separata if self.computo_gs else 0)

    @property
    def sistema(self) -> str:
        """Sistema di calcolo: "contributivo", "misto" o "retributivo".

        - contributivo: primo contributo dopo il 1995, oppure opzione;
        - misto: meno di 18 anni al 31/12/1995 (quote A e B fino al 1995, poi contributivo);
        - retributivo: almeno 18 anni al 31/12/1995 (quote A e B fino al 2011, poi contributivo).
        """
        if self.calcolo_contributivo:
            return "contributivo"
        if self.settimane_al_1995 is None:
            return "misto"  # dato mancante: il programma lo chiede nelle verifiche
        return "retributivo" if self.settimane_al_1995 >= SETTIMANE_18_ANNI else "misto"

    def ancora_al_lavoro(self, d: date) -> bool:
        return self.data_cessazione is None or d <= self.data_cessazione


@dataclass(kw_only=True)
class Ipotesi:
    """Ipotesi del calcolo per i dati non ancora noti."""

    tasso_capitalizzazione_futuro: float = 0.03
    inflazione_futura: float = 0.015  # per rivalutare le retribuzioni delle quote A e B
    data_elaborazione: date = field(default_factory=date.today)
