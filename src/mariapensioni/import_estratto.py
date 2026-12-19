"""Lettura dell'estratto conto contributivo in formato XML, scaricato dal sito INPS.

Dall'estratto si ricavano i dati del caso: nascita, settimane, figurative, retribuzioni.
Il risultato è lo stesso dizionario che si scriverebbe a mano nel file TOML del caso,
così si può controllare, completare (figli, servizio militare...) e salvare.

Come si conta, in breve:
- ogni riga dice quanti contributi vale "ai fini del diritto" e "ai fini del calcolo",
  in settimane o in mesi (1 mese = 52/12 settimane) o in giorni (6 giorni = 1 settimana);
- in uno stesso anno non si contano più di 52 settimane (le righe a volte si sovrappongono);
- le righe del FPLD (lavoro dipendente) formano il caso; le altre gestioni
  (commercianti, artigiani, estero...) vengono elencate a parte, perché si possono usare
  solo con cumulo, totalizzazione, ricongiunzione o convenzioni internazionali;
- le figurative si riconoscono dalla descrizione (malattia, cassa integrazione, maternità,
  servizio militare, disoccupazione); per la disoccupazione decide la nota "O" dell'INPS:
  con la nota (NASpI, ASpI...) o senza (disoccupazione agricola, mobilità) vale per
  l'anticipata, ma non entra nei 35 anni di contribuzione effettiva;
- la Gestione Separata e i dipendenti pubblici stanno in sezioni a parte dell'XML: si leggono e si
  elencano tra le altre gestioni; per FPLD e Gestione Separata si ricavano anche i periodi per
  cumulo e totalizzazione (vedi periodi_estratto.py).

Il codice fiscale e l'indirizzo NON vengono letti: non servono al calcolo.
"""

from __future__ import annotations

import calendar
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from .periodi_estratto import periodi_da_righe

SETTIMANE_ANNO = 52

# Nomi delle gestioni come compaiono nel campo CodiceFondo.
NOMI_FONDI = {
    "FPLD": "lavoro dipendente (FPLD)",
    "COM": "commercianti",
    "ART": "artigiani",
    "CD": "coltivatori diretti",
    "EXT": "estero",
    "GS": "Gestione Separata",
    "CTPS": "dipendenti dello Stato (CTPS)",
    "CPDEL": "dipendenti degli enti locali (CPDEL)",
    "CPS": "sanitari (CPS)",
    "CPI": "insegnanti di asilo (CPI)",
    "CPUG": "ufficiali giudiziari (CPUG)",
    "PUBBLICI": "dipendenti pubblici, cassa non indicata",
}

# Parola nel campo GestioneOFondo della sezione dei dipendenti pubblici -> codice della cassa.
CASSE_PUBBLICHE = {"stato": "CTPS", "enti locali": "CPDEL", "sanitari": "CPS", "insegnanti": "CPI", "giudiziari": "CPUG"}

# Gestioni che il programma sa calcolare: una di queste diventa la gestione del caso.
GESTIONI_CALCOLATE = ("FPLD", "ART", "COM")

# Parole che, nella descrizione della riga, indicano contributi figurativi.
PAROLE_DISOCCUPAZIONE = ("naspi", "disoccup", "mobilita", "dis-coll", "aspi")
PAROLE_MALATTIA = ("malattia", "infort")
PAROLE_ALTRE_FIGURATIVE = ("cassa integrazione", "maternit", "militare", "figurativ", "congedo", "donazione")


@dataclass
class RigaEstratto:
    """Una riga dell'estratto conto, già convertita in settimane."""

    dal: date
    al: date
    fondo: str  # FPLD, COM, ART, EXT...
    descrizione: str
    settimane_diritto: float
    settimane_calcolo: float
    retribuzione: float  # euro
    note: frozenset[str] = frozenset()  # codici delle note INPS della riga (es. "O")

    @property
    def tipo_figurativa(self) -> str | None:
        """"disoccupazione", "altra_disoccupazione", "malattia", "altra" oppure None
        se è contribuzione effettiva.

        "disoccupazione" = righe con la nota "O" dell'INPS ("non utile per la pensione di
        anzianità", cioè per i vecchi 35 anni: NASpI, ASpI, mini-ASpI...).
        "altra_disoccupazione" = disoccupazione agricola, mobilità e simili.
        Entrambe contano per l'anticipata (lo mostrano gli ECOCERT dell'INPS), ma non per
        i 35 anni di contribuzione effettiva.
        """
        testo = self.descrizione.lower().replace("'", "")
        if "O" in self.note:
            return "disoccupazione"
        if any(p in testo for p in PAROLE_DISOCCUPAZIONE):
            return "altra_disoccupazione"
        if any(p in testo for p in PAROLE_MALATTIA):
            return "malattia"
        if any(p in testo for p in PAROLE_ALTRE_FIGURATIVE):
            return "altra"
        return None


def _testo(nodo: ET.Element | None, percorso: str, predefinito: str = "") -> str:
    if nodo is None:
        return predefinito
    trovato = nodo.find(percorso)
    return (trovato.text or "").strip() if trovato is not None and trovato.text else predefinito


def _data(nodo: ET.Element | None) -> date | None:
    """Le date nell'estratto sono divise in <Giorno>, <Mese>, <Anno>."""
    if nodo is None:
        return None
    return date(int(_testo(nodo, "Anno")), int(_testo(nodo, "Mese")), int(_testo(nodo, "Giorno")))


GIORNATE_ANNO_AGRICOLI = 270  # operai agricoli: 270 giornate = un anno intero (52 settimane)


def _in_settimane(valore: str, unita: str, agricolo: bool = False) -> float:
    """Converte i contributi della riga in settimane.

    - mesi: 1 mese = 52/12 settimane (4,33);
    - giornate degli operai agricoli: 270 giornate = 52 settimane (1 giornata = 0,193 settimane);
    - altre giornate: 6 giornate = 1 settimana.
    """
    numero = float(valore.replace(",", ".") or 0)
    unita = unita.lower()
    if unita.startswith("mes"):
        return numero * SETTIMANE_ANNO / 12
    if unita.startswith("giorn"):
        if agricolo:
            return numero * SETTIMANE_ANNO / GIORNATE_ANNO_AGRICOLI
        return numero / 6
    return numero  # settimane


def _anni_agricoli(radice: ET.Element) -> set[int]:
    """Anni con lavoro agricolo: in quegli anni le giornate (anche di malattia,
    maternità, disoccupazione agricola) si convertono con la regola delle 270 giornate."""
    anni = set()
    for r in radice.iter("RigaContributi"):
        testo = _testo(r, "TipoContribuzione").lower()
        # "Agricolo giornaliero", "Disoccupazione agricola", ma anche "Trattamento speciale agr"
        if "agric" in testo or re.search(r"\bagr\b", testo):
            anni.add(int(_testo(r, "Dal/Anno")))
    return anni


def leggi_righe(radice: ET.Element) -> list[RigaEstratto]:
    righe = []
    anni_agricoli = _anni_agricoli(radice)
    for r in radice.iter("RigaContributi"):
        unita = _testo(r, "TipoContributo", "Settimane")
        agricolo = int(_testo(r, "Dal/Anno")) in anni_agricoli
        righe += _dividi_per_anno(RigaEstratto(
            dal=_data(r.find("Dal")),
            al=_data(r.find("Al")),
            fondo=_testo(r, "CodiceFondo", "?").strip(),
            descrizione=_testo(r, "TipoContribuzione"),
            settimane_diritto=_in_settimane(_testo(r, "ContributiUtiliDiritto", "0"), unita, agricolo),
            settimane_calcolo=_in_settimane(_testo(r, "ContributiUtiliCalcolo", "0"), unita, agricolo),
            retribuzione=float(_testo(r, "RetribuzioneEuro", "0") or 0),
            # le note stanno in <PrimaNota>, <SecondaNota>...: si prende il <Codice> di ognuna
            note=frozenset(
                (figlio.findtext("Codice") or "").strip() for figlio in r if figlio.tag.endswith("Nota")
            ),
        ))
    return righe


def _togli_righe_senza_data(radice: ET.Element) -> list[str]:
    """Toglie le righe senza data: non si sa in che anno metterle. Restituisce i contributi tolti,
    per l'avviso (es. ["13 settimane"]): vanno controllati a mano."""
    tolte = []
    for gruppo in list(radice.iter()):
        for r in gruppo.findall("RigaContributi"):
            if not _testo(r, "Dal/Anno") or not _testo(r, "Al/Anno"):
                gruppo.remove(r)
                tolte.append(f"{_testo(r, 'ContributiUtiliDiritto', '0')} {_testo(r, 'TipoContributo', 'Settimane').lower()}")
    return tolte


def _righe_gestione_separata(radice: ET.Element) -> list[RigaEstratto]:
    """Gestione Separata: l'estratto dà solo l'anno e i mesi accreditati, senza date.

    La legge mette i mesi accreditati all'inizio dell'anno (art. 2, c. 29, L. 335/1995): 5 mesi nel
    2010 = da gennaio a maggio. Nel 1996 si parte da aprile, quando la gestione è nata.
    """
    mesi: dict[int, int] = defaultdict(int)
    redditi: dict[int, float] = defaultdict(float)
    for r in radice.iter("RigaMontanteParasubordinati"):
        anno = int(_testo(r, "Anno"))
        mesi[anno] += int(float(_testo(r, "Mesi", "0")))
        redditi[anno] += float(_testo(r, "RedditoImponibile", "0"))
    righe = []
    for anno, numero in mesi.items():
        primo = 4 if anno == 1996 else 1
        numero = min(numero, 13 - primo)
        if numero > 0:
            ultimo = primo + numero - 1
            settimane = numero * SETTIMANE_ANNO / 12
            righe.append(RigaEstratto(
                dal=date(anno, primo, 1), al=date(anno, ultimo, calendar.monthrange(anno, ultimo)[1]),
                fondo="GS", descrizione="Gestione Separata", settimane_diritto=settimane,
                settimane_calcolo=settimane, retribuzione=redditi[anno],
            ))
    return righe


def _righe_pubblici(radice: ET.Element) -> list[RigaEstratto]:
    """Dipendenti pubblici: servizio in anni, mesi e giorni (1 mese = 30 giorni), date gg/mm/aaaa."""
    righe = []
    for r in radice.iter("RigaContributiGestionePubblica"):
        cassa = _testo(r, "GestioneOFondo").lower()
        mesi = {
            uso: int(_testo(r, f"AnniContribUtili{uso}", "0")) * 12 + int(_testo(r, f"MesiContribUtili{uso}", "0"))
            + float(_testo(r, f"GiorniContribUtili{uso}", "0").replace(",", ".")) / 30
            for uso in ("Diritto", "Misura")
        }
        righe += _dividi_per_anno(RigaEstratto(
            dal=datetime.strptime(_testo(r, "Dal"), "%d/%m/%Y").date(),
            al=datetime.strptime(_testo(r, "Al"), "%d/%m/%Y").date(),
            fondo=next((codice for parola, codice in CASSE_PUBBLICHE.items() if parola in cassa), "PUBBLICI"),
            descrizione=_testo(r, "TipoDiContribuzione"),
            settimane_diritto=mesi["Diritto"] * SETTIMANE_ANNO / 12,
            settimane_calcolo=mesi["Misura"] * SETTIMANE_ANNO / 12,
            retribuzione=0.0,  # non serve: queste righe non entrano nel calcolo dell'importo
        ))
    return righe


def _dividi_per_anno(riga: RigaEstratto) -> list[RigaEstratto]:
    """Una riga a cavallo di più anni (es. dal 01/11/1990 al 30/04/1991) si divide per anno,
    in proporzione ai giorni: altrimenti tutte le settimane finirebbero nell'anno di inizio
    e il tetto di 52 settimane l'anno le taglierebbe."""
    if riga.dal.year == riga.al.year:
        return [riga]
    giorni_totali = (riga.al - riga.dal).days + 1
    pezzi = []
    for anno in range(riga.dal.year, riga.al.year + 1):
        dal = max(riga.dal, date(anno, 1, 1))
        al = min(riga.al, date(anno, 12, 31))
        quota = ((al - dal).days + 1) / giorni_totali
        pezzi.append(replace(
            riga, dal=dal, al=al,
            settimane_diritto=riga.settimane_diritto * quota,
            settimane_calcolo=riga.settimane_calcolo * quota,
            retribuzione=round(riga.retribuzione * quota, 2),
        ))
    return pezzi


def _settimane_per_anno(righe: list[RigaEstratto], campo: str) -> dict[int, float]:
    """Somma delle settimane per anno, al massimo 52 (le righe possono sovrapporsi)."""
    per_anno: dict[int, float] = defaultdict(float)
    for r in righe:
        per_anno[r.dal.year] += getattr(r, campo)
    return {anno: min(s, SETTIMANE_ANNO) for anno, s in per_anno.items()}


# Ordine con cui si riempiono le 52 settimane di un anno: prima i contributi effettivi,
# poi le figurative (prima quelle che pesano di più sui requisiti).
ORDINE_TIPI = (None, "disoccupazione", "altra_disoccupazione", "malattia", "altra")


def _ripartizione_annua(righe: list[RigaEstratto]) -> dict[str, float]:
    """Settimane utili al diritto per tipo, con il tetto di 52 settimane in ogni anno.

    Esempio: in un anno 52 settimane di lavoro e 30 di disoccupazione agricola sovrapposte
    valgono 52 settimane, tutte effettive (la disoccupazione non aggiunge nulla).
    Restituisce {"totali": ..., "disoccupazione": ..., "altra_disoccupazione": ..., ...}.
    """
    per_anno: dict[int, dict] = defaultdict(lambda: defaultdict(float))
    for r in righe:
        per_anno[r.dal.year][r.tipo_figurativa] += r.settimane_diritto
    risultato: dict[str, float] = defaultdict(float)
    for tipi in per_anno.values():
        spazio = float(SETTIMANE_ANNO)
        for tipo in ORDINE_TIPI:
            preso = min(tipi.get(tipo, 0.0), spazio)
            spazio -= preso
            risultato[tipo or "effettive"] += preso
    risultato["totali"] = sum(risultato.values())
    return risultato


def _arrotonda(valore: float) -> float:
    return round(valore, 1)


def caso_da_estratto(percorso: str | Path) -> tuple[dict, list[str]]:
    """Legge l'estratto XML. Restituisce (dati del caso, note per l'operatore).

    I dati hanno la stessa forma del file TOML: {"assistito": {...}, "retribuzioni": [...]}.
    """
    # Un file rovinato o incompleto deve dare un messaggio chiaro, non un errore di Python.
    try:
        radice = ET.parse(percorso).getroot()
        anagrafica = radice.find("DatiAnagrafici")
        sesso_testo = _testo(anagrafica, "Sesso").lower()
        emissione = _data(radice.find("Aggiornamento/DataEmissioneEstratto"))
        senza_data = _togli_righe_senza_data(radice)
        righe = leggi_righe(radice) + _righe_gestione_separata(radice) + _righe_pubblici(radice)
    except ET.ParseError as errore:
        raise ValueError(f"il file non è un XML valido ({errore}). Riscaricarlo dal sito INPS.") from errore
    except (AttributeError, TypeError) as errore:
        raise ValueError("l'estratto è incompleto: manca una data in una riga dei contributi.") from errore
    note: list[str] = []
    if senza_data:
        note.append("Righe dell'estratto senza data, NON contate: " + "; ".join(senza_data)
                    + ". Controllarle sull'estratto e aggiungerle a mano.")

    # Gestione principale: quella, tra le gestioni che il programma calcola, con più settimane.
    # Esempio: 30 anni da artigiano e 3 da dipendente -> il caso è da artigiano (ART) e il
    # lavoro dipendente resta elencato tra le altre gestioni.
    settimane_fondo: dict[str, float] = defaultdict(float)
    for r in righe:
        if r.fondo in GESTIONI_CALCOLATE:
            settimane_fondo[r.fondo] += r.settimane_diritto
    if not settimane_fondo:
        raise ValueError(
            "Nell'estratto non ci sono contributi da lavoro dipendente (FPLD), da artigiano (ART) "
            "o da commerciante (COM)."
            + (" Ci sono contributi da dipendente pubblico: scrivere il caso a mano, vedi esempi/enti_locali.toml."
               if any(r.fondo == "PUBBLICI" or r.fondo in CASSE_PUBBLICHE.values() for r in righe) else "")
        )
    principale = max(settimane_fondo, key=settimane_fondo.get)
    # Il nome "fpld" resta per brevità: sono le righe della gestione principale.
    fpld = [r for r in righe if r.fondo == principale]
    altre = [r for r in righe if r.fondo != principale]

    # Settimane utili al diritto, con il tetto di 52 l'anno, divise per tipo.
    ripartizione = _ripartizione_annua(fpld)
    diritto = _settimane_per_anno(fpld, "settimane_diritto")
    totali = ripartizione["totali"]
    figurative = ripartizione
    tutte_figurative = totali - ripartizione["effettive"]

    # Retribuzioni e settimane per il calcolo, anno per anno.
    retribuzioni_anno: dict[int, float] = defaultdict(float)
    for r in fpld:
        retribuzioni_anno[r.dal.year] += r.retribuzione
    calcolo = _settimane_per_anno(fpld, "settimane_calcolo")
    retribuzioni = [
        {"anno": anno, "imponibile": round(retribuzioni_anno[anno], 2), "settimane": _arrotonda(calcolo.get(anno, 0))}
        for anno in sorted(retribuzioni_anno)
        if retribuzioni_anno[anno] > 0
    ]

    assistito = {
        "nome": f"{_testo(anagrafica, 'Cognome')} {_testo(anagrafica, 'Nome')}".strip() or "Assistito",
        "sesso": "F" if sesso_testo.startswith("f") else "M",
        "data_nascita": _data(anagrafica.find("DataNascita")) if anagrafica is not None else None,
        "gestione": principale,
        "data_riferimento": emissione or max(r.al for r in fpld),
        # Il primo contributo in QUALSIASI gestione decide se la posizione è contributiva pura
        # (L. 335/1995): chi ha contributi da commerciante prima del 1996 non lo è.
        # I periodi esteri (EXT) restano fuori: contano solo con le convenzioni internazionali.
        "primo_contributo": min(
            r.dal for r in righe if r.fondo == principale or (r.settimane_diritto > 0 and r.fondo != "EXT")
        ),
        "settimane_totali": _arrotonda(totali),
        "settimane_figurative": _arrotonda(tutte_figurative),
        "settimane_figurative_disoccupazione": _arrotonda(figurative["disoccupazione"]),
        "settimane_figurative_altra_disoccupazione": _arrotonda(figurative["altra_disoccupazione"]),
        "settimane_figurative_malattia": _arrotonda(figurative["malattia"]),
        # Dall'estratto non si sa se lavora ancora: si ipotizza che non versi più contributi.
        "settimane_annue_future": 0.0,
    }
    # Solo per chi ha contributi prima del 1996: settimane ai tre spartiacque.
    if assistito["primo_contributo"].year < 1996:
        assistito["settimane_al_1992"] = _arrotonda(sum(s for a, s in diritto.items() if a <= 1992))
        assistito["settimane_al_1995"] = _arrotonda(sum(s for a, s in diritto.items() if a <= 1995))
        assistito["settimane_al_2011"] = _arrotonda(sum(s for a, s in diritto.items() if a <= 2011))

    # Altre gestioni: elencate, non sommate.
    if altre:
        per_fondo: dict[str, list[RigaEstratto]] = defaultdict(list)
        for r in altre:
            per_fondo[r.fondo].append(r)
        elenco = []
        for fondo, righe_fondo in per_fondo.items():
            settimane = sum(_settimane_per_anno(righe_fondo, "settimane_diritto").values())
            dal = min(r.dal for r in righe_fondo).year
            al = max(r.al for r in righe_fondo).year
            elenco.append(f"{NOMI_FONDI.get(fondo, fondo)}: {settimane:.0f} settimane ({dal}-{al})")
        assistito["altre_gestioni"] = elenco
        note.append(
            f"Contributi in altre gestioni non sommati alla gestione principale ({NOMI_FONDI[principale]}): " + "; ".join(elenco)
            + ". Valutare cumulo, totalizzazione, ricongiunzione o convenzioni internazionali."
        )
    else:
        assistito["altre_gestioni"] = []
    if assistito["primo_contributo"] < min(r.dal for r in fpld):
        note.append(
            f"Primo contributo ({assistito['primo_contributo'].strftime('%d/%m/%Y')}) in un'altra gestione: "
            "la posizione non è contributiva pura anche se nella gestione principale si è iniziato più tardi."
        )

    # Gestione Separata senza mesi accreditati nell'estratto: si segnala, non si inventa.
    if radice.find(".//RigaParasubordinati") is not None and not any(r.fondo == "GS" for r in righe):
        assistito["altre_gestioni"].append("Gestione Separata: mesi accreditati non indicati nell'estratto")
        note.append("Gestione Separata: l'estratto ha compensi ma non i mesi accreditati. Chiederli all'INPS.")

    # Periodi per cumulo e totalizzazione: solo se le gestioni sono FPLD e Gestione Separata.
    periodi = []
    utili = [r for r in righe if r.settimane_diritto > 0]
    if {r.fondo for r in utili} == {"FPLD", "GS"}:
        periodi = periodi_da_righe(utili, assistito["data_riferimento"])
        note.append(
            "Periodi per cumulo e totalizzazione ricavati dalle settimane dell'estratto (52 settimane = 12 mesi, "
            "mai più del dovuto): la data di maturazione può spostarsi di qualche mese. I mesi della Gestione "
            "Separata si contano dall'inizio dell'anno. Controllarli se il diritto è vicino."
        )

    if _anni_agricoli(radice):
        note.append(
            "Lavoro agricolo: le giornate sono convertite in settimane in modo approssimato "
            "(270 giornate = 52 settimane, massimo 52 l'anno). Sostituire i totali con le settimane "
            "certificate nell'ECOCERT."
        )
    senza_retribuzione = sum(r.settimane_calcolo for r in fpld if r.retribuzione == 0)
    if senza_retribuzione > 0:
        note.append(
            f"{senza_retribuzione:.0f} settimane hanno nell'estratto la retribuzione mancante (es. agricoli "
            "fino al 1997, figurative per disoccupazione agricola, malattia, maternità): quota C, "
            "quote retributive e opzione contributiva risultano sottostimate. Integrare le retribuzioni "
            "dall'ECOCERT o dalla stampa del calcolo INPS."
        )
    note.append(
        "Ipotesi: nessun contributo dopo la data dell'estratto. Se lavora ancora, indicare "
        "retribuzione_annua_futura e settimane_annue_future (es. 52)."
    )
    note.append("Dati da completare a mano se servono: figli, servizio militare, data di cessazione.")
    return {"assistito": assistito, "retribuzioni": retribuzioni, "contributi": _contributi_per_anno(righe),
            "periodi": periodi}, note


def _contributi_per_anno(righe: list[RigaEstratto]) -> list[dict]:
    """Settimane per anno e per gestione, al massimo 52 per gestione: prima il lavoro,
    poi le figurative. Servono solo ai grafici della situazione contributiva."""
    somme: dict[tuple[int, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in righe:
        tipo = "figurative" if r.tipo_figurativa else "effettive"
        somme[(r.dal.year, r.fondo)][tipo] += r.settimane_diritto
    risultato = []
    for (anno, fondo), s in sorted(somme.items()):
        effettive = min(s["effettive"], SETTIMANE_ANNO)
        figurative = min(s["figurative"], SETTIMANE_ANNO - effettive)
        if effettive + figurative > 0:
            risultato.append({"anno": anno, "gestione": fondo,
                              "effettive": _arrotonda(effettive), "figurative": _arrotonda(figurative)})
    return risultato


# --- scrittura in TOML ------------------------------------------------------------------


def _valore_toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, list):
        return "[" + ", ".join(_valore_toml(x) for x in v) + "]"
    testo = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{testo}"'


def dati_in_toml(dati: dict, note: list[str]) -> str:
    """Il caso in formato TOML, pronto da salvare e completare."""
    righe = ["# mariaPensioni — caso importato dall'estratto conto INPS (XML). Controllare e completare.", ""]
    righe += [f"# NOTA: {n}" for n in note]
    righe += ["", "[assistito]"]
    righe += [f"{k} = {_valore_toml(v)}" for k, v in dati["assistito"].items() if v is not None]
    for r in dati["retribuzioni"]:
        righe += ["", "[[retribuzioni]]"]
        righe += [f"{k} = {_valore_toml(v)}" for k, v in r.items()]
    righe += ["", "# Settimane anno per anno e per gestione: servono solo ai grafici."]
    for c in dati.get("contributi", []):
        righe += ["", "[[contributi]]"]
        righe += [f"{k} = {_valore_toml(v)}" for k, v in c.items()]
    if dati.get("periodi"):
        righe += ["", "# Periodi per il diritto in cumulo e totalizzazione: controllarli con l'estratto."]
    for periodo in dati.get("periodi", []):
        righe += ["", "[[periodi]]"]
        righe += [f"{k} = {_valore_toml(v)}" for k, v in periodo.items()]
    return "\n".join(righe) + "\n"
