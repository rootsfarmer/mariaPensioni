"""Dati di ingresso di una simulazione."""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass, field
from datetime import date

from .errori import ErroreConDettagli
from .minimo import Redditi, leggi_redditi
from .netto import Netto, Residenza, calcola_netto, limiti_netto, spiega_netto, trova_residenza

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
    # Le righe di un'altra gestione entrano nel computo e nelle quote del cumulo.
    gestione: str | None = None


@dataclass(kw_only=True)
class ContributiAnno:
    """Settimane di un anno in una gestione, per i grafici della situazione contributiva."""

    anno: int
    gestione: str  # FPLD, COM, ART, EXT...
    effettive: float = 0  # lavoro
    figurative: float = 0  # disoccupazione, malattia, maternità...
    # Solo Stato (CTPS), per militari e polizia: vedi sicurezza.py.
    aumento: float = 0  # settimane in più per il servizio operativo (un quinto, imbarco...), registrate nell'estratto
    servizio_senza_aumento: float = 0  # settimane di servizio senza alcuna maggiorazione registrata


TIPI_PERIODO = {"lavoro", "disoccupazione", "malattia", "altra_figurativa"}


@dataclass(frozen=True)
class PeriodoAssicurativo:
    """Periodo mensile dichiarato per cumulo o totalizzazione.

    Gli estremi devono coincidere con il primo e l'ultimo giorno del mese.
    """

    gestione: str
    dal: date
    al: date
    tipo: str = "lavoro"

    def __post_init__(self) -> None:
        if type(self.dal) is not date or type(self.al) is not date:
            raise ValueError("Le date dei periodi devono essere date TOML, ad esempio 2020-01-01.")
        if self.dal.day != 1:
            raise ValueError("La data 'dal' del periodo deve essere il primo giorno del mese.")
        ultimo_giorno = calendar.monthrange(self.al.year, self.al.month)[1]
        if self.al.day != ultimo_giorno:
            raise ValueError("La data 'al' del periodo deve essere l'ultimo giorno del mese.")
        if self.al < self.dal:
            raise ValueError("La fine del periodo precede l'inizio.")
        if not isinstance(self.tipo, str):
            raise ValueError("Il tipo del periodo deve essere un testo.")
        tipo = self.tipo.strip().lower()
        if tipo not in TIPI_PERIODO:
            tipi = ", ".join(sorted(TIPI_PERIODO))
            raise ErroreConDettagli(f"Tipo di periodo non valido: {self.tipo!r}. Valori ammessi: {tipi}.",
                                   f"Tipo di periodo non valido. Valori ammessi: {tipi}.")
        object.__setattr__(self, "tipo", tipo)
        if not isinstance(self.gestione, str) or not self.gestione.strip():
            raise ValueError("La gestione del periodo non può essere vuota.")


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
    # Solo casse pubbliche (CPDEL, CPS, CPI, CPUG): se mancano, niente importo retributivo e un avviso.
    settimane_al_1994: float | None = None  # settimane al 31/12/1994 -> aliquota della quota B
    ultima_retribuzione_annua: float | None = None  # base della quota A (retribuzione annua contributiva)
    sanitario: bool = False  # riduzione della L. 213/2023 che cala di 1/36 per ogni mese di posticipo
    # Militari, forze di polizia e vigili del fuoco operativi (gestione CTPS): requisiti propri, vedi sicurezza.py.
    comparto_sicurezza: bool = False
    limite_eta: int = 60  # età massima per restare in servizio: più alta per alcuni gradi
    mesi_posticipo_sanitario: int = 0  # mesi di posticipo della pensione rispetto alla prima decorrenza utile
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
    # Periodi mensili per il diritto in cumulo/totalizzazione (versione 0.5).
    periodi: list[PeriodoAssicurativo] = field(default_factory=list)
    anni_incompleti_cumulo: list[int] = field(default_factory=list)
    anni_disoccupazione_fpld: list[int] = field(default_factory=list)
    anni_incompleti_gs: list[int] = field(default_factory=list)
    anni_incompleti_autonomi: list[int] = field(default_factory=list)  # artigiani e commercianti
    pensione_diretta: bool = False  # comprende l'AOI ai fini delle verifiche di cumulo
    ricongiunzione_accettata: bool = False
    data_domanda_ricongiunzione: date | None = None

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
        if self.mesi_posticipo_sanitario < 0:
            raise ValueError("mesi_posticipo_sanitario non può essere negativo.")
        if self.settimane_figurative > self.settimane_totali:
            raise ValueError("Le settimane figurative superano le settimane totali.")
        if self.comparto_sicurezza and self.gestione != "CTPS":
            raise ValueError("comparto_sicurezza vale solo per la gestione CTPS.")
        if not 50 <= self.limite_eta <= 70:
            raise ValueError("limite_eta deve essere fra 50 e 70 anni.")
        for nome in ("pensione_diretta", "ricongiunzione_accettata", "comparto_sicurezza"):
            if not isinstance(getattr(self, nome), bool):
                raise ValueError(f"{nome} deve essere true o false.")
        if self.data_domanda_ricongiunzione is not None and type(self.data_domanda_ricongiunzione) is not date:
            raise ValueError("data_domanda_ricongiunzione deve essere una data TOML (AAAA-MM-GG).")
        if any(not isinstance(periodo, PeriodoAssicurativo) for periodo in self.periodi):
            raise ValueError("periodi deve contenere solo record PeriodoAssicurativo.")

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
    residenza: Residenza | None = None  # serve solo al netto stimato (addizionali regionale e comunale)
    redditi: Redditi | None = None  # servono solo all'integrazione al minimo

    @classmethod
    def da_percentuali(cls, tasso_futuro: float, inflazione: float, data_elaborazione: date | None = None,
                       regione: str | None = None, comune: str | None = None,
                       altri_redditi: float | None = None, redditi_coniuge: float | None = None):
        """Terminale e server MCP usano percentuali, il motore usa frazioni."""
        for campo, valore in (("tasso_futuro (--tasso-futuro)", tasso_futuro), ("inflazione", inflazione)):
            # Il fattore annuo 1 + tasso deve essere positivo.
            if type(valore) not in (int, float) or not -100 < valore < math.inf:
                raise ValueError(f"{campo} deve essere una percentuale finita superiore a -100%.")
        return cls(tasso_capitalizzazione_futuro=tasso_futuro / 100, inflazione_futura=inflazione / 100,
                   data_elaborazione=data_elaborazione or date.today(),
                   residenza=trova_residenza(regione, comune),
                   redditi=leggi_redditi(altri_redditi, redditi_coniuge))

    def netto(self, lordo_annuo: float) -> Netto | None:
        """None con altri redditi: l'IRPEF dipenderebbe dal totale, non dalla sola pensione."""
        if self.redditi and self.redditi.propri > 0:
            return None
        return calcola_netto(lordo_annuo, self.residenza)

    def spiega_netto(self, completo: bool = False) -> str:
        if self.redditi and self.redditi.propri > 0:
            return "Netto non calcolato: con altri redditi le imposte dipendono dal totale."
        return spiega_netto(self.residenza) + (" " + limiti_netto() if completo else "")

    def riepilogo(self) -> str:
        """Parametri impostati, anche se la prestazione non richiede proiezioni."""
        tasso = f"{100 * self.tasso_capitalizzazione_futuro:.12g}".replace(".", ",")
        inflazione = f"{100 * self.inflazione_futura:.12g}".replace(".", ",")
        return f"Ipotesi annue per le proiezioni, se necessarie: capitalizzazione {tasso}%, inflazione {inflazione}%."
