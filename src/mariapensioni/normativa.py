"""Lettura delle tabelle normative (cartella `dati`).

I valori normativi stanno in file TOML separati dal codice, ognuno con la sua
fonte, così chi conosce la materia può aggiornarli senza toccare il programma.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path

from .avvisi import Avvisi
from .errori import ErroreConDettagli
from .pubblici import finestra_anticipata

LIRE_PER_EURO = 1936.27

_DURATA_RE = re.compile(r"^\s*(?:(\d+)\s*a)?\s*(?:(\d+)\s*m)?\s*$")


@dataclass(frozen=True)
class Durata:
    anni: int = 0
    mesi: int = 0

    @classmethod
    def da_testo(cls, testo: str) -> "Durata":
        m = _DURATA_RE.match(testo)
        if not m or not (m.group(1) or m.group(2)):
            raise ValueError(f"Durata non valida: {testo!r} (formato atteso, ad esempio, '42a10m')")
        anni, mesi = int(m.group(1) or 0), int(m.group(2) or 0)
        return cls(anni + mesi // 12, mesi % 12)

    @property
    def in_mesi(self) -> int:
        return self.anni * 12 + self.mesi

    @property
    def in_settimane(self) -> int:
        """Conversione INPS: 52 settimane l'anno, mesi arrotondati per difetto (42a10m = 2.227)."""
        return self.anni * 52 + (self.mesi * 52) // 12

    def __str__(self) -> str:
        parti = []
        if self.anni:
            parti.append(f"{self.anni} ann{'o' if self.anni == 1 else 'i'}")
        if self.mesi:
            parti.append(f"{self.mesi} mes{'e' if self.mesi == 1 else 'i'}")
        return " e ".join(parti) or "0 mesi"


def _durate_per_sesso(valore) -> dict[str, Durata] | None:
    if valore is None:
        return None
    if isinstance(valore, str):
        d = Durata.da_testo(valore)
        return {"M": d, "F": d}
    return {"M": Durata.da_testo(valore["M"]), "F": Durata.da_testo(valore["F"])}


@dataclass(frozen=True)
class Periodo:
    dal: date
    fonte: str
    eta: dict[str, Durata] | None
    contributi: dict[str, Durata]
    soglia_assegno_sociale: float | None = None
    soglia_assegno_sociale_contributivi_puri: float | None = None
    soglia_madri_1_figlio: float | None = None
    soglia_madri_2_figli: float | None = None


@dataclass(frozen=True)
class Prestazione:
    codice: str
    nome: str
    norma: str
    finestra_mesi: int
    contributi_considerati: str
    solo_contributivi_puri: bool
    contributi_effettivi_minimi: Durata | None
    note: tuple[str, ...]
    periodi: tuple[Periodo, ...]
    note_dipendenti: tuple[str, ...] = ()  # solo per FPLD
    note_autonomi: tuple[str, ...] = ()  # solo per artigiani e commercianti


class Normativa:
    """Accesso alle tabelle normative."""

    def __init__(self, cartella: Path | None = None):
        if cartella is None:
            base = resources.files("mariapensioni") / "dati"
            leggi = lambda nome: tomllib.loads(base.joinpath(nome).read_text(encoding="utf-8"))  # noqa: E731
        else:
            leggi = lambda nome: tomllib.loads((Path(cartella) / nome).read_text(encoding="utf-8"))  # noqa: E731

        req = leggi("requisiti.toml")
        self.requisiti_definiti_fino_al: date = req["requisiti_definiti_fino_al"]
        self.prestazioni: dict[str, Prestazione] = {
            codice: self._leggi_prestazione(codice, dati) for codice, dati in req["prestazioni"].items()
        }
        regole_cumulo = leggi("cumulo.toml")
        self.regole_cumulo: dict = regole_cumulo

        coeff = leggi("coefficienti_trasformazione.toml")
        self._bienni = sorted(
            (
                (b["dal"], b["al"], b["fonte"], {int(k): float(v) for k, v in b["coefficienti"].items()})
                for b in coeff["bienni"]
            ),
            key=lambda b: b[0],
        )

        cap = leggi("capitalizzazione.toml")
        self._tassi = {int(k): float(v) for k, v in cap["tassi"].items()}
        self._tassi_da_verificare = set(cap.get("da_verificare", []))

        imp = leggi("importi.toml")
        self._assegno_sociale = {int(k): v for k, v in imp["assegno_sociale"].items()}
        self._trattamento_minimo = {int(k): v for k, v in imp["trattamento_minimo"].items()}
        self._massimale = {int(k): float(v["annuo"]) for k, v in imp["massimale_contributivo"].items()}

        riv = leggi("rivalutazione_retribuzioni.toml")
        self._rivalutazione_anno: int = riv["decorrenza"]
        self._rivalutazione = {
            "A": {int(k): float(v) for k, v in riv["quota_a"].items()},
            "B": {int(k): float(v) for k, v in riv["quota_b"].items()},
        }
        self._maggiorazione_quota_b = riv["maggiorazione_quota_b"] / 100

        opz = leggi("opzione.toml")
        self._aliquote_opzione = {"FPLD": {int(k): float(v) for k, v in opz["aliquote"].items()}}
        # Artigiani e commercianti: un'aliquota unica fino al 1990, poi una per anno.
        autonomi = opz["aliquote_autonomi"]
        for gestione in ("ART", "COM"):
            self._aliquote_opzione[gestione] = {a: float(autonomi["fino_al_1990"]) for a in range(1900, 1991)} | {
                int(k): float(v) for k, v in autonomi[gestione].items()}
        self._anni_aliquota_media_autonomi = set(autonomi["anni_con_aliquota_media"])
        self._anni_aliquota_media = set(opz["anni_con_aliquota_media"])
        self._massimali_lire = {int(k): float(v) for k, v in opz["massimali_lire"].items()}
        self._prima_fascia_lire = {int(k): float(v) for k, v in opz["prima_fascia_lire"].items()}

        ren = leggi("rendimenti.toml")
        self._tetto = {int(k): float(v) for k, v in ren["tetto"].items()}
        self._fasce = {"A": ren["quota_a"], "B": ren["quota_b"]}
        self._fonte_tetto = ren["fonte_tetto"]

        aliq = leggi("aliquote.toml")
        self._aliquote = {
            nome: sorted(g["periodi"], key=lambda p: p["dal"]) for nome, g in aliq["gestioni"].items()
        }
        self._gestioni = aliq["gestioni"]

        pub = leggi("pubblici.toml")
        self._tabelle_pubbliche = {
            nome: {int(k): float(v) for k, v in t["aliquote"].items()} for nome, t in pub["tabelle"].items()
        }
        self._tabelle_lineari = {nome for nome, t in pub["tabelle"].items() if t.get("lineare")}
        self._finestre_anticipata = {int(k): int(v) for k, v in pub["finestre_anticipata"]["mesi"].items()}

        # Militari, polizia e vigili del fuoco: stesso formato delle altre prestazioni.
        sic = leggi("sicurezza.toml")
        self.prestazioni_sicurezza: dict[str, Prestazione] = {
            codice: self._leggi_prestazione(codice, dati) for codice, dati in sic["prestazioni"].items()
        }
        self.aumento_massimo_sicurezza = Durata.da_testo(sic["aumento_massimo"])
        self.incremento_sicurezza_in_attesa: date = sic["incremento_in_attesa_dal"]
        self.aggiornato_sicurezza: date = sic["aggiornato"]
        self.aggiornato_pubblici: date = pub["aggiornato"]  # non in "aggiornamenti": compare solo per le casse pubbliche

        self.aggiornamenti = {
            "requisiti": req["aggiornato"],
            "coefficienti di trasformazione": coeff["aggiornato"],
            "tassi di capitalizzazione": cap["aggiornato"],
            "importi": imp["aggiornato"],
            "rivalutazione delle retribuzioni": riv["aggiornato"],
            "aliquote": aliq["aggiornato"],
            "opzione contributiva (anni fino al 1995)": opz["aggiornato"],
            "rendimenti e tetto pensionabile": ren["aggiornato"],
            "cumulo e totalizzazione": regole_cumulo["aggiornato"],
        }

    @staticmethod
    def _leggi_prestazione(codice: str, dati: dict) -> Prestazione:
        periodi = []
        for p in dati["periodi"]:
            periodi.append(
                Periodo(
                    dal=p["dal"],
                    fonte=p["fonte"],
                    eta=_durate_per_sesso(p.get("eta")),
                    contributi=_durate_per_sesso(p["contributi"]),
                    soglia_assegno_sociale=p.get("soglia_assegno_sociale"),
                    soglia_assegno_sociale_contributivi_puri=p.get("soglia_assegno_sociale_contributivi_puri"),
                    soglia_madri_1_figlio=p.get("soglia_madri_1_figlio"),
                    soglia_madri_2_figli=p.get("soglia_madri_2_figli"),
                )
            )
        minimi = dati.get("contributi_effettivi_minimi")
        return Prestazione(
            codice=codice,
            nome=dati["nome"],
            norma=dati["norma"],
            finestra_mesi=dati.get("finestra_mesi", 0),
            contributi_considerati=dati.get("contributi_considerati", "totali"),
            solo_contributivi_puri=dati.get("solo_contributivi_puri", False),
            contributi_effettivi_minimi=Durata.da_testo(minimi) if minimi else None,
            note=tuple(dati.get("note", [])),
            periodi=tuple(sorted(periodi, key=lambda p: p.dal)),
            note_dipendenti=tuple(dati.get("note_dipendenti", [])),
            note_autonomi=tuple(dati.get("note_autonomi", [])),
        )

    # --- coefficienti di trasformazione -------------------------------------------------

    def coefficiente_trasformazione(self, eta_mesi: int, anno_decorrenza: int, avvisi: Avvisi) -> float:
        """Coefficiente (in %) per l'età in mesi alla decorrenza, interpolato per mesi."""
        biennio = None
        for b in self._bienni:
            if b[0] <= anno_decorrenza <= b[1]:
                biennio = b
        if biennio is None:
            if anno_decorrenza > self._bienni[-1][1]:
                biennio = self._bienni[-1]
                stato = "non ancora pubblicati"
            else:
                biennio = self._bienni[0]
                stato = "non presenti nelle tabelle"
            avvisi.aggiungi_anno(
                f"coefficienti_{stato}", anno_decorrenza,
                f"Coefficienti di trasformazione per le decorrenze del {{anni}} {stato}: "
                f"usati quelli del biennio {biennio[0]}-{biennio[1]}.",
                f"Coefficienti di trasformazione per le decorrenze degli anni {{anni}} {stato}: "
                f"usati quelli del biennio {biennio[0]}-{biennio[1]}.",
            )
        coefficienti = biennio[3]
        eta_min, eta_max = min(coefficienti), max(coefficienti)
        anni, mesi = divmod(eta_mesi, 12)
        if anni < eta_min:
            return coefficienti[eta_min]
        if anni >= eta_max:
            return coefficienti[eta_max]
        basso, alto = coefficienti[anni], coefficienti[anni + 1]
        return basso + (alto - basso) * mesi / 12

    # --- rivalutazione delle retribuzioni (quote A e B) -----------------------------------

    def coefficiente_rivalutazione(
        self, quota: str, anno: int, anno_decorrenza: int, inflazione: float, avvisi: Avvisi
    ) -> float | None:
        """Coefficiente che rivaluta la retribuzione di `anno` per una pensione che decorre
        in `anno_decorrenza`. `quota` è "A" o "B". None se l'anno non è in tabella.

        La tabella pubblicata vale per un solo anno di decorrenza (oggi il 2026).
        Per decorrenze successive si prolunga con l'inflazione ipotizzata:
        - anni già in tabella: coefficiente x (1 + inflazione) per ogni anno di distanza;
          esempio, decorrenza 2028: coefficiente 2026 del 2020 x 1,015 x 1,015;
        - anni successivi: (1 + inflazione) per ogni anno fino a quello prima della decorrenza;
          l'anno prima della decorrenza e l'anno stesso non si rivalutano (coefficiente 1).
        Per la quota B si aggiunge 1 punto l'anno (art. 7 D.Lgs. 503/1992).
        """
        tabella = self._rivalutazione[quota]
        anno_tabella = self._rivalutazione_anno
        if anno not in tabella and anno <= anno_tabella:
            return None
        if anno_decorrenza <= anno_tabella:
            if anno_decorrenza < anno_tabella:
                avvisi.aggiungi_anno(
                    "rivalutazione_passata", anno_decorrenza,
                    f"Coefficienti di rivalutazione per le decorrenze del {{anni}} non presenti: "
                    f"usati quelli del {anno_tabella}.",
                    f"Coefficienti di rivalutazione per le decorrenze degli anni {{anni}} non presenti: "
                    f"usati quelli del {anno_tabella}.",
                )
            return tabella.get(anno, 1.0)

        fattore_annuo = 1 + inflazione + (self._maggiorazione_quota_b if quota == "B" else 0)
        percentuale = f"{inflazione * 100:.2f}".replace(".", ",")
        avvisi.aggiungi_anno(
            "rivalutazione_futura", anno_decorrenza,
            f"Rivalutazione delle retribuzioni per le decorrenze del {{anni}} non ancora pubblicata: "
            f"ipotizzata inflazione del {percentuale}% annuo (quota B: un punto in più).",
            f"Rivalutazione delle retribuzioni per le decorrenze degli anni {{anni}} non ancora pubblicata: "
            f"ipotizzata inflazione del {percentuale}% annuo (quota B: un punto in più).",
        )
        if anno < anno_tabella:
            return tabella[anno] * fattore_annuo ** (anno_decorrenza - anno_tabella)
        return fattore_annuo ** max(0, anno_decorrenza - 1 - anno)

    def rapporto_quota_b_al_1995(self, anno: int) -> float | None:
        """B[anno] / B[1995]: riporta al 1995 la retribuzione di un anno precedente (computo).
        Esempio: 1990 -> 3,1006 / 2,3330 = 1,329."""
        tabella = self._rivalutazione["B"]
        if anno not in tabella:
            return None
        return tabella[anno] / tabella[1995]

    # --- opzione contributiva: anni fino al 1995 (circ. INPS 181/2001) ---------------------

    def _dato_ante_1996(self, tabella: dict[int, float], nome: str, anno: int) -> float:
        if anno not in tabella:
            raise ValueError(f"Opzione contributiva: {nome} del {anno} non in tabella")
        return tabella[anno]

    def aliquota_ante_1996(self, anno: int, gestione: str = "FPLD") -> float:
        """Aliquota contributiva dell'anno, in percentuale. Esempio: 1994 -> 26,97; artigiani 15,00."""
        return self._dato_ante_1996(self._aliquote_opzione[gestione], "aliquota", anno)

    def aliquota_cambiata_nell_anno(self, anno: int, gestione: str = "FPLD") -> bool:
        """True se l'aliquota dell'anno è una media, perché è cambiata a metà anno. Esempio: 1995."""
        return anno in (self._anni_aliquota_media if gestione == "FPLD" else self._anni_aliquota_media_autonomi)

    def massimale_ante_1996(self, anno: int) -> float:
        """Massimale annuo in euro. Esempio: 1995 -> 125.237.000 lire / 1936,27 = 64.679,51 €."""
        return self._dato_ante_1996(self._massimali_lire, "massimale", anno) / LIRE_PER_EURO

    def prima_fascia_ante_1996(self, anno: int) -> float:
        """Retribuzione in euro oltre cui spetta la maggiorazione dell'1% (solo 1993-1995)."""
        return self._prima_fascia_lire.get(anno, float("inf")) / LIRE_PER_EURO

    def rivalutazione_al_1995(self, anno: int) -> float:
        """Fattore che porta al 31/12/1995 i contributi di un anno. Esempio: 1993 -> 1,072990 x 1,065726."""
        fattore = 1.0
        for a in range(anno, 1995):
            fattore *= self._dato_ante_1996(self._tassi, "coefficiente di rivalutazione", a)
        return fattore

    def media_aliquote_opzione(self, anno_opzione: int, gestione: str = "FPLD") -> float:
        """Media delle aliquote dei 10 anni prima dell'opzione. Esempio: 2001 -> 29,71; artigiani 14,85."""
        ultimo = max(self._aliquote_opzione[gestione])
        anni = [min(a, ultimo) for a in range(anno_opzione - 10, anno_opzione)]
        # arrotondata a 2 decimali, come nell'Allegato 12 della circolare
        return round(sum(self.aliquota_ante_1996(a, gestione) for a in anni) / 10, 2)

    # --- capitalizzazione ----------------------------------------------------------------

    def tasso_capitalizzazione(self, anno: int) -> float | None:
        return self._tassi.get(anno)

    def tasso_da_verificare(self, anno: int) -> bool:
        return anno in self._tassi_da_verificare

    # --- importi -------------------------------------------------------------------------

    def _importo_anno(self, tabella: dict, nome: str, anno: int, avvisi: Avvisi) -> float:
        if anno in tabella:
            return float(tabella[anno]["mensile"])
        disponibile = max(a for a in tabella if a <= anno) if any(a <= anno for a in tabella) else min(tabella)
        avvisi.aggiungi_anno(
            f"importo_{nome}_{disponibile}", anno,
            f"Importo {nome} per il {{anni}} non ancora disponibile: usato quello del {disponibile}.",
            f"Importo {nome} per gli anni {{anni}} non ancora disponibile: usato quello del {disponibile}.",
        )
        return float(tabella[disponibile]["mensile"])

    def assegno_sociale(self, anno: int, avvisi: Avvisi) -> float:
        return self._importo_anno(self._assegno_sociale, "dell'assegno sociale", anno, avvisi)

    def trattamento_minimo(self, anno: int, avvisi: Avvisi) -> float:
        return self._importo_anno(self._trattamento_minimo, "del trattamento minimo", anno, avvisi)

    def massimale_contributivo(self, anno: int, inflazione: float, avvisi: Avvisi) -> float:
        """Massimale annuo della base contributiva (art. 2, c. 18, L. 335/1995).

        Per gli anni dopo l'ultimo in tabella si prolunga con l'inflazione ipotizzata
        (il massimale si rivaluta ogni anno con l'indice ISTAT dei prezzi), e lo si segnala.
        """
        if anno in self._massimale:
            return self._massimale[anno]
        ultimo = max(self._massimale)
        if anno < ultimo:
            return self._massimale[min(self._massimale, key=lambda a: abs(a - anno))]
        avvisi.aggiungi_anno(
            "massimale_futuro", anno,
            f"Massimale contributivo del {{anni}} non ancora pubblicato: prolungato quello del {ultimo} con l'inflazione ipotizzata.",
            f"Massimale contributivo degli anni {{anni}} non ancora pubblicato: prolungato quello del {ultimo} con l'inflazione ipotizzata.",
        )
        return self._massimale[ultimo] * (1 + inflazione) ** (anno - ultimo)

    # --- rendimenti delle quote A e B -----------------------------------------------------

    def tetto_pensionabile(self, anno: int, inflazione: float, avvisi: Avvisi) -> float:
        """Prima fascia di retribuzione pensionabile dell'anno (annua).

        Per gli anni dopo l'ultimo in tabella si prolunga con l'inflazione ipotizzata.
        Esempio: tetto 2026 = 56.224 €, inflazione 1,5%: nel 2028 = 56.224 x 1,015 x 1,015.
        """
        if anno in self._tetto:
            return self._tetto[anno]
        ultimo = max(self._tetto)
        if anno < min(self._tetto):
            avvisi.aggiungi_anno(
                "tetto_passato", anno,
                f"Tetto pensionabile del {{anni}} non in tabella: usato quello del {min(self._tetto)}.",
                f"Tetto pensionabile degli anni {{anni}} non in tabella: usato quello del {min(self._tetto)}.",
            )
            return self._tetto[min(self._tetto)]
        avvisi.aggiungi_anno(
            "tetto_futuro", anno,
            f"Tetto pensionabile del {{anni}} non ancora pubblicato: prolungato quello del {ultimo} con l'inflazione ipotizzata.",
            f"Tetto pensionabile degli anni {{anni}} non ancora pubblicato: prolungato quello del {ultimo} con l'inflazione ipotizzata.",
        )
        return self._tetto[ultimo] * (1 + inflazione) ** (anno - ultimo)

    def rendimento_annuo(self, quota: str, retribuzione: float, tetto: float) -> float:
        """Euro di pensione annua per ogni anno di contributi, applicando le fasce.

        Esempio quota A, retribuzione 70.000 €, tetto 56.224 €:
        56.224 x 2% + (70.000 - 56.224) x 1,5% = 1.124,48 + 206,64 = 1.331,12 € per anno.
        """
        totale = 0.0
        inizio = 0.0
        for fascia in self._fasce[quota]:
            fine = fascia["fino_a"] * tetto if "fino_a" in fascia else float("inf")
            if retribuzione > inizio:
                totale += (min(retribuzione, fine) - inizio) * fascia["aliquota"] / 100
            inizio = fine
        return totale

    # --- aliquote ------------------------------------------------------------------------

    def gestione_supportata(self, gestione: str) -> bool:
        return gestione in self._gestioni

    def gestioni_supportate(self) -> list[str]:
        return list(self._gestioni)

    def tipo_gestione(self, gestione: str) -> str:
        """"dipendenti", "autonomi" (artigiani, commercianti) o "parasubordinati" (Gestione Separata)
        o "pubblici" (CPDEL, CPS, CPI, CPUG, CTPS)."""
        return self._gestioni[gestione].get("tipo", "dipendenti")

    def settimane_media(self, gestione: str, quota: str, avvisi: Avvisi) -> int:
        """Settimane per la retribuzione media della quota "A" o "B" nella gestione.

        Esempio: FPLD quota A 260 (ultimi 5 anni), artigiani quota A 520 (ultimi 10 anni).
        """
        g = self._gestioni[gestione]
        chiave = "media_quota_a" if quota == "A" else "media_quota_b"
        if chiave in g.get("da_verificare", []):
            avvisi.aggiungi(
                f"{g['nome']}: periodo di {g[chiave]} settimane per la media della quota {quota} "
                "da verificare su fonte ufficiale."
            )
        return int(g[chiave])

    def aliquote_pubbliche(self, gestione: str) -> dict[int, float]:
        """Tabella (anni interi -> percentuale) della cassa pubblica: 965/1965 o 16/1986."""
        return self._tabelle_pubbliche[self._gestioni[gestione]["tabella"]]

    def tabella_lineare(self, gestione: str) -> bool:
        """Vero per lo Stato: tra un anno e l'altro l'aliquota cresce in linea retta."""
        return self._gestioni[gestione]["tabella"] in self._tabelle_lineari

    def vale_legge_213(self, gestione: str) -> bool:
        """Riduzioni e finestre lunghe della L. 213/2023: CPDEL, CPS, CPI e CPUG sì, Stato no."""
        return self.tipo_gestione(gestione) == "pubblici" and self._gestioni[gestione].get("legge_213", True)

    def mensilita_quota_a(self, gestione: str) -> int:
        """In quante mensilità è espressa la base della quota A: 13, per lo Stato 12 (senza tredicesima)."""
        return int(self._gestioni[gestione].get("quota_a_mensilita", 13))

    def finestra_anticipata(self, anno_maturazione: int) -> int:
        """Mesi di finestra della pensione anticipata delle casse pubbliche, dalla tabella pubblici.toml."""
        return finestra_anticipata(anno_maturazione, self._finestre_anticipata)

    def aliquota_computo(self, gestione: str, anno: int) -> float:
        if gestione not in self._aliquote:
            raise ErroreConDettagli(f"Gestione non ancora supportata: {gestione}",
                                   "Gestione non ancora supportata. Verificare le retribuzioni.")
        validi = [p for p in self._aliquote[gestione] if p["dal"] <= anno]
        if not self._aliquote[gestione]:
            raise ValueError(
                f"{self._gestioni[gestione]['nome']}: manca l'aliquota del {anno}. Indicarla nelle "
                "retribuzioni (campo aliquota) e, per i contributi futuri, in aliquota_futura."
            )
        if not validi:
            raise ValueError(f"Nessuna aliquota {gestione} per l'anno {anno}")
        return float(validi[-1]["aliquota"])
