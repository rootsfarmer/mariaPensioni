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
- una sola cassa pubblica civile può formare il caso se non ci sono gestioni private, oppure se lo sceglie
  l'operatore (tipo="pubblico");
- militari e polizia si riconoscono dalle maggiorazioni di servizio (tipo="sicurezza", vedi sicurezza.py).
  Per FPLD e Gestione Separata si ricavano anche i periodi per
  cumulo e totalizzazione (vedi periodi_estratto.py).

Il codice fiscale e l'indirizzo NON vengono letti: non servono al calcolo.
"""

from __future__ import annotations

import calendar
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path

from .avvisi import elenca_anni
from .date_utils import formatta_euro
from .normativa import Normativa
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

# Nomi e sigle della cassa sono letti solo da GestioneOFondo.
CASSE_PUBBLICHE = {"stato": "CTPS", "enti locali": "CPDEL", "sanitari": "CPS", "insegnanti": "CPI", "giudiziari": "CPUG"}

# Tipo di simulazione: senza una scelta il programma lo riconosce dall'estratto.
TIPI_SIMULAZIONE = {
    "privato": "Privati e autonomi",
    "pubblico": "Dipendenti pubblici",
    "sicurezza": "Militari, polizia e vigili del fuoco",
}
# Maggiorazioni che spettano a militari e forze di polizia (inizio della descrizione, minuscolo).
MAGGIORAZIONI_MILITARI = ("servizio di istituto con percezione dell", "impiego operativo di campagna",
                          "imbarco su mezzi di superficie", "servizio a bordo di navi militari")
ALTRE_CASSE = ("enti locali", "cpdel", "sanitari", "insegnanti", "giudiziari")  # tutte tranne lo Stato
# Righe pubbliche che non sono servizio nel corpo: per loro non manca nessun aumento.
SERVIZI_SENZA_AUMENTO = ("ricongiun", "computo", "riscatt", "serv. milit", "servizio militare")

SESSI = {"f": "F", "femmina": "F", "femminile": "F", "m": "M", "maschio": "M", "maschile": "M"}

# Gestioni private che possono diventare la gestione principale.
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
    settimane_diritto: float | Fraction
    settimane_calcolo: float | Fraction | None
    retribuzione: float | None  # euro, se presente
    note: frozenset[str] = frozenset()  # codici delle note INPS della riga (es. "O")
    # Solo Stato: quanto vale in più il servizio (1/5, 1/3...) e se manca qualunque maggiorazione.
    aumento: Fraction = Fraction(0)
    senza_aumento: bool = False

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


def _in_settimane(numero: float, unita: str, agricolo: bool = False) -> float:
    """Converte i contributi della riga in settimane.

    - mesi: 1 mese = 52/12 settimane (4,33);
    - giornate degli operai agricoli: 270 giornate = 52 settimane (1 giornata = 0,193 settimane);
    - altre giornate: 6 giornate = 1 settimana.
    """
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
            anno = _testo(r, "Dal/Anno")
            if anno.isdecimal() and len(anno) <= 4:
                anni.add(int(anno))  # le date errate sono segnalate in leggi_righe
    return anni


def _valore_privato(r: ET.Element, campo: str, numero: int, *, facoltativo=False) -> float:
    """Un errore nella misura FPLD con GS non deve cancellare i mesi di diritto."""
    valore = _numero_estratto(_testo(r, campo, "0"))
    if valore is None:
        if facoltativo:
            return 0.0  # l'anno incompleto viene segnalato nel controllo del cumulo
        raise ValueError(f"Contributi, riga {numero}: controllare {campo}, valore non valido.")
    return valore


def leggi_righe(radice: ET.Element) -> list[RigaEstratto]:
    righe = []
    anni_agricoli = _anni_agricoli(radice)
    con_gs = radice.find(".//RigaMontanteParasubordinati") is not None
    for numero, r in enumerate(radice.iter("RigaContributi"), 1):
        try:
            dal, al = _data(r.find("Dal")), _data(r.find("Al"))
        except ValueError as errore:
            raise ValueError(f"Contributi, riga {numero}: data non valida, controllare Dal e Al.") from errore
        if dal is None or al is None:
            raise ValueError(f"Contributi, riga {numero}: data mancante.")
        if al < dal:
            raise ValueError(f"Contributi, riga {numero}: la fine precede l'inizio del periodo.")
        unita = _testo(r, "TipoContributo", "Settimane")
        agricolo = dal.year in anni_agricoli
        fondo = _testo(r, "CodiceFondo", "?")
        con_cumulo = con_gs and fondo == "FPLD"
        diritto = _valore_privato(r, "ContributiUtiliDiritto", numero)
        calcolo = _valore_privato(r, "ContributiUtiliCalcolo", numero, facoltativo=con_cumulo)
        importo = _valore_privato(r, "RetribuzioneEuro", numero, facoltativo=con_cumulo)
        righe += _dividi_per_anno(RigaEstratto(
            dal=dal,
            al=al,
            fondo=fondo,
            descrizione=_testo(r, "TipoContribuzione"),
            settimane_diritto=_in_settimane(diritto, unita, agricolo),
            settimane_calcolo=_in_settimane(calcolo, unita, agricolo),
            retribuzione=importo,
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
                # L'avviso finisce anche nei prospetti anonimi. Non copiare testo
                # libero e non attribuire zero settimane a una quantità assente.
                quantita = _testo(r, "ContributiUtiliDiritto").strip()
                unita = _testo(r, "TipoContributo").strip().lower()
                if not re.fullmatch(r"[0-9]{1,6}(?:[.,][0-9]{1,6})?", quantita):
                    quantita = "quantità da verificare"
                if unita not in {"settimana", "settimane", "mese", "mesi", "giorno", "giorni", "giornata", "giornate"}:
                    unita = "unità da verificare"
                tolte.append(f"{quantita} {unita}")
    return tolte


def _numero_estratto(testo: str) -> float | None:
    try:
        return _euro_pubblici(testo)
    except ValueError:
        return None


def _controlla_montante_gs(contributi, saldi, note, primo_incompleto):
    """Confronto a fine anno. Nessun saldo INPS entra nel calcolo della pensione."""
    if not saldi or not contributi:
        return
    normativa = Normativa()
    programma = confronto = 0.0
    scarto = None
    solo_2021 = True
    primo = min(contributi)
    for anno in range(primo, max(saldi) + 1):
        # Il saldo è progressivo. Dal primo anno incerto il confronto non è più affidabile.
        if primo_incompleto is not None and anno >= primo_incompleto:
            break
        tasso = 1.0 if anno == primo else normativa.tasso_capitalizzazione(anno - 1)
        if tasso is None:
            break  # niente tassi ipotetici nel controllo
        versato = contributi.get(anno, 0)
        programma = programma * tasso + versato
        # Fattore osservato nel passaggio 2021-22, solo per spiegare lo scarto.
        confronto = confronto * (1.01920 if anno == 2022 and anno > primo else tasso) + versato
        if anno not in saldi:
            continue
        inps = saldi[anno]
        if abs(inps - confronto) > 1:  # sotto 1 euro sono gli arrotondamenti INPS anno per anno
            solo_2021 = False
        if abs(inps - programma) > 1:
            scarto = (anno, inps, programma)
    if scarto:
        anno, inps, calcolato = scarto
        motivo = " Scarto compatibile con il solo tasso 2021 (1,01920 nell'estratto)." if solo_2021 else ""
        note.append(f"Montante GS al 31/12/{anno}. INPS {formatta_euro(inps)}, "
                    f"programma {formatta_euro(calcolato)}.{motivo} Si usano i tassi del programma.")


def _aliquota_gs(reddito, contributi):
    """Controllo di plausibilità del riepilogo, non una tabella di aliquote legali."""
    valore = contributi / reddito * 100 if reddito else 0
    return valore if 5 <= valore <= 50 else None


def _righe_gestione_separata(radice, note):
    """Per il diritto valgono i mesi. Per la misura solo i contributi del riepilogo."""
    righe, retribuzioni = [], []
    incompleti, contributi, saldi = set(), {}, {}
    campi = ("Mesi", "RedditoImponibile", "Contributi")
    somme = {}
    for r in radice.iter("RigaMontanteParasubordinati"):
        anno = int(_testo(r, "Anno"))
        saldo = _numero_estratto(_testo(r, "MontanteContributivo"))
        if saldo is not None:
            saldi[anno] = saldo
        if not any(_testo(r, c) for c in campi):
            continue  # solo rivalutazione, nessun mese da accreditare
        valori = [_numero_estratto(_testo(r, c)) or 0.0 for c in campi]
        # Due anomalie possono compensarsi nella somma annuale (es. 5,5 + 6,5 mesi).
        mesi, reddito, valore = valori
        if not mesi or not mesi.is_integer() or _aliquota_gs(reddito, valore) is None:
            incompleti.add(anno)
        # Più righe dello stesso anno si sommano.
        somme[anno] = [x + y for x, y in zip(somme.get(anno, (0.0, 0.0, 0.0)), valori)]
    for anno, (mesi, reddito, valore) in sorted(somme.items()):
        primo = 4 if anno == 1996 else 1
        numero = min(int(mesi), 13 - primo)
        settimane = numero * SETTIMANE_ANNO / 12
        if numero:
            # I mesi accreditati partono da gennaio, da aprile nel 1996.
            ultimo = primo + numero - 1
            righe.append(RigaEstratto(
                dal=date(anno, primo, 1), al=date(anno, ultimo, calendar.monthrange(anno, ultimo)[1]),
                fondo="GS", descrizione="Gestione Separata", settimane_diritto=settimane,
                settimane_calcolo=settimane, retribuzione=reddito,
            ))
        aliquota = _aliquota_gs(reddito, valore)
        valida = anno not in incompleti and numero == mesi and aliquota is not None
        if not valida:
            incompleti.add(anno)
        else:
            contributi[anno] = valore
        if numero and reddito:
            voce = dict(anno=anno, gestione="GS", imponibile=reddito, settimane=settimane)
            if valida:
                voce["aliquota"] = aliquota
            retribuzioni.append(voce)
    if incompleti:
        note.append(
            f"GS, dati incompleti o incoerenti per {elenca_anni(incompleti)}. "
            "Verificare mesi, reddito e contributi di ogni riga. "
            f"Confronto del montante sospeso dal {min(incompleti)}."
        )
    _controlla_montante_gs(contributi, saldi, note, min(incompleti, default=None))
    return righe, retribuzioni, sorted(incompleti)


def _elenco_pubblici(radice: ET.Element, note: list[str]) -> list[RigaEstratto]:
    """Per un caso privato conserva il riepilogo storico senza leggere gli imponibili pubblici."""
    righe = []
    for r in radice.iter("RigaContributiGestionePubblica"):
        try:
            cassa = _testo(r, "GestioneOFondo").lower()
            mesi = (int(_testo(r, "AnniContribUtiliDiritto", "0")) * 12
                    + int(_testo(r, "MesiContribUtiliDiritto", "0"))
                    + float(_testo(r, "GiorniContribUtiliDiritto", "0").replace(",", ".")) / 30)
            if not math.isfinite(mesi) or mesi < 0:
                raise ValueError
            righe += _dividi_per_anno(RigaEstratto(
                dal=datetime.strptime(_testo(r, "Dal"), "%d/%m/%Y").date(),
                al=datetime.strptime(_testo(r, "Al"), "%d/%m/%Y").date(),
                fondo=next((codice for parola, codice in CASSE_PUBBLICHE.items() if parola in cassa), "PUBBLICI"),
                descrizione=_testo(r, "TipoDiContribuzione"),
                settimane_diritto=mesi * SETTIMANE_ANNO / 12,
                settimane_calcolo=0.0,
                retribuzione=0.0,  # non serve: queste righe non entrano nel calcolo dell'importo
            ), solo_elenco=True)
        except (ValueError, OverflowError):
            note.append("Periodo pubblico non conteggiato nel riepilogo. Verificare date e servizio.")
    return righe


def _maggiorazioni(r: ET.Element) -> list[str]:
    return [" ".join(_testo(m, "Descrizione").lower().split()) for m in r.iter("Maggiorazione")]


def _riga_militare(r: ET.Element) -> bool:
    """True se la riga è di un militare o di un poliziotto."""
    if any(m.startswith(MAGGIORAZIONI_MILITARI) for m in _maggiorazioni(r)):
        return True
    tipo = _testo(r, "TipoDiContribuzione").lower()
    if tipo.startswith(("serv. milit.", "servizio militare")):
        tipo = ""  # la leva del civile non identifica il comparto
    fondo = _testo(r, "GestioneOFondo").lower()
    if any(cassa in fondo for cassa in ALTRE_CASSE):
        return False  # la polizia locale è iscritta alla cassa degli enti locali e segue le regole ordinarie
    descrizione = " ".join((fondo, tipo,
                            _testo(r, "Qualifica").lower(), _testo(r, "Comparto").lower()))
    return bool(re.search(r"\b(militar\w*|polizi\w*|carabinier\w*|forze armate|guardia di finanza|"
                          r"esercito|marina militare|aeronautica|forze dell.ordine)\b", descrizione))


def _e_comparto_sicurezza(radice: ET.Element, private: list[RigaEstratto]) -> bool:
    """Riconosce militari e polizia, solo quando è chiaro.

    - Le maggiorazioni militari devono prevalere sulle altre: un civile della Difesa può averne avute poche.
    - Il servizio pubblico deve essere l'ultimo lavoro: chi ha lasciato il corpo per un impiego privato segue le
      regole del privato.
    """
    militari, altre, ultimo = 0, 0, date.min
    for r in radice.iter("RigaContributiGestionePubblica"):
        fondo = _testo(r, "GestioneOFondo").lower()
        if fondo and not re.search(r"stato|ctps", fondo.replace(".", "")) and not _riga_militare(r):
            return False
        try:
            durata = _servizio_pubblico(r, "Diritto") or 0
            ultimo = max(ultimo, datetime.strptime(_testo(r, "Al"), "%d/%m/%Y").date())
        except ValueError:
            continue  # l'errore preciso lo segnala la lettura delle righe
        if _riga_militare(r):
            militari += durata
        elif _maggiorazioni(r):
            altre += durata
    lavoro_privato = [r.al for r in private if r.fondo in GESTIONI_CALCOLATE and r.settimane_diritto > 0]
    return militari > altre and (not lavoro_privato or max(lavoro_privato) <= ultimo)


def _aumento(r: ET.Element) -> Fraction:
    """Aumento utile al diritto scritto alla fine della descrizione: "(1/5)", "(misura 3,5%, diritto 1/3)".

    Con due maggiorazioni sullo stesso periodo si usa la più alta, senza sommarle.
    """
    trovati = [re.search(r"\((?:[^()]*diritto )?(\d)/(\d)\)$", m) for m in _maggiorazioni(r)]
    return max((Fraction(int(t[1]), int(t[2])) for t in trovati if t and t[2] != "0"), default=Fraction(0))


def _cassa_pubblica(r: ET.Element, comparto: bool = False) -> str:
    fondo = " ".join(_testo(r, "GestioneOFondo").lower().split())
    if _riga_militare(r):
        if not comparto:
            raise ValueError("Militari e polizia hanno regole proprie, diverse dal personale civile. "
                             f"Scegliere il tipo di simulazione: {TIPI_SIMULAZIONE['sicurezza']}.")
        if not any(cassa in fondo for cassa in ALTRE_CASSE):
            return "CTPS"  # il nome del corpo può stare al posto della cassa
    if not fondo:
        return ""
    # Accetta anche le sigle puntate, ad esempio C.P.D.E.L.
    fondo = fondo.replace(".", "")
    casse = {codice for parola, codice in CASSE_PUBBLICHE.items()
             if re.search(rf"\b(?:{parola}|{codice.lower()})\b", fondo)}
    if len(casse) != 1:
        raise ValueError("Cassa del dipendente pubblico sconosciuta o ambigua in GestioneOFondo. Nessun importo.")
    return casse.pop()


def _servizio_pubblico(r: ET.Element, uso: str) -> Fraction | None:
    """Conserva i giorni, anche frazionari, fino alla conversione finale in settimane."""
    campi = [_testo(r, f"{unita}ContribUtili{uso}") for unita in ("Anni", "Mesi", "Giorni")]
    if not any(campi):
        return None
    anni, mesi, giorni = (v.replace(",", ".") or "0" for v in campi)
    if not (anni.isdecimal() and mesi.isdecimal() and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", giorni)):
        raise ValueError(f"Servizio pubblico non valido per {uso}: controllare anni, mesi e giorni.")
    return (int(anni) * 360 + int(mesi) * 30 + Fraction(giorni)) * SETTIMANE_ANNO / 360


def _euro_pubblici(testo: str) -> float | None:
    if testo in ("", "-"):
        return None
    if "," in testo and re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", testo):
        testo = testo.replace(".", "")
    if not re.fullmatch(r"\d+(?:[.,]\d+)?", testo):
        raise ValueError("Retribuzione pubblica non valida: controllare il valore in euro.")
    valore = float(testo.replace(",", "."))
    if not math.isfinite(valore):
        raise ValueError("Retribuzione pubblica fuori intervallo.")
    return valore


def _righe_pubblici(radice: ET.Element, note: list[str], comparto: bool = False) -> list[RigaEstratto]:
    elementi = [(r, _cassa_pubblica(r, comparto)) for r in radice.iter("RigaContributiGestionePubblica")]
    if not elementi:
        return []
    casse = {c for _, c in elementi if c}
    if not casse:
        raise ValueError("Cassa del dipendente pubblico sconosciuta: manca GestioneOFondo. Nessun importo.")
    if len(casse) > 1:
        raise ValueError("Più casse pubbliche nello stesso estratto. Nessun importo.")
    cassa = casse.pop()
    if comparto and cassa != "CTPS":
        raise ValueError(f"Militari, polizia e vigili del fuoco sono iscritti alla Cassa Stato: l'estratto riguarda {cassa}.")
    if any(not c for _, c in elementi):
        note.append(f"GestioneOFondo assente in alcune righe. Attribuzione a {cassa} da verificare.")
    righe = []
    for r, _ in elementi:
        try:
            dal, al = (datetime.strptime(_testo(r, campo), "%d/%m/%Y").date() for campo in ("Dal", "Al"))
        except ValueError as errore:
            raise ValueError("Data del servizio pubblico mancante o non valida (Dal/Al, gg/mm/aaaa).") from errore
        if al < dal:
            raise ValueError("Servizio pubblico con date invertite: controllare Dal e Al.")
        diritto = _servizio_pubblico(r, "Diritto")
        if diritto is None:
            raise ValueError("Manca il servizio utile al diritto del dipendente pubblico.")
        imponibile = ""
        for campo in ("RetribuzioneAiFiniPensionistici", "RetribuzionePensionabile",
                      "ImponibilePensionistico", "RetribuzioneImponibile", "RetribuzioneEuro", "Retribuzione"):
            imponibile = _testo(r, campo)
            if imponibile:
                break
        righe += _dividi_per_anno(RigaEstratto(
            dal=dal, al=al, fondo=cassa,
            descrizione=_testo(r, "TipoDiContribuzione"),
            settimane_diritto=diritto,
            settimane_calcolo=_servizio_pubblico(r, "Misura"),
            retribuzione=_euro_pubblici(imponibile),
            aumento=_aumento(r),
            senza_aumento=not _maggiorazioni(r)
            and not _testo(r, "TipoDiContribuzione").lower().startswith(SERVIZI_SENZA_AUMENTO),
        ))
        if comparto and _maggiorazioni(r) and not _aumento(r):
            note.append(f"Maggiorazione del {dal.year} senza una misura leggibile: aumento non contato. Verificarla.")
    return righe


def _mesi_calendario(dal: date, al: date) -> Fraction:
    """Peso per ripartire il servizio: un anno intero vale 12 mesi anche se bisestile."""
    mesi = (al.year - dal.year) * 12 + al.month - dal.month
    return mesi + Fraction(al.day, calendar.monthrange(al.year, al.month)[1]) - Fraction(
        dal.day - 1, calendar.monthrange(dal.year, dal.month)[1])


def _dividi_per_anno(riga: RigaEstratto, *, solo_elenco: bool = False) -> list[RigaEstratto]:
    """Una riga a cavallo di più anni (es. dal 01/11/1990 al 30/04/1991) si divide per anno,
    in proporzione ai giorni o, per il servizio pubblico, ai mesi di calendario."""
    if riga.dal.year == riga.al.year:
        return [riga]
    pubblica = not solo_elenco and riga.fondo in CASSE_PUBBLICHE.values()
    durata = _mesi_calendario(riga.dal, riga.al) if pubblica else (riga.al - riga.dal).days + 1
    pezzi = []
    for anno in range(riga.dal.year, riga.al.year + 1):
        dal = max(riga.dal, date(anno, 1, 1))
        al = min(riga.al, date(anno, 12, 31))
        quota = (_mesi_calendario(dal, al) if pubblica else (al - dal).days + 1) / durata
        pezzi.append(replace(
            riga, dal=dal, al=al,
            settimane_diritto=riga.settimane_diritto * quota,
            settimane_calcolo=riga.settimane_calcolo * quota if riga.settimane_calcolo is not None else None,
            # Un importo pubblico pluriennale non individua le singole retribuzioni annue.
            retribuzione=None if pubblica else round(riga.retribuzione * quota, 2),
        ))
    return pezzi


def _settimane_per_anno(righe: list[RigaEstratto], campo: str) -> dict[int, float]:
    """Somma delle settimane per anno, al massimo 52 (le righe possono sovrapporsi)."""
    per_anno: dict[int, float] = defaultdict(int if righe and isinstance(righe[0].settimane_diritto, Fraction) else float)
    for r in righe:
        per_anno[r.dal.year] += getattr(r, campo)
    return {anno: min(s, SETTIMANE_ANNO) for anno, s in per_anno.items()}


# Ordine con cui si riempiono le 52 settimane di un anno: prima i contributi effettivi,
# poi le figurative (prima quelle che pesano di più sui requisiti).
ORDINE_TIPI = (None, "disoccupazione", "altra_disoccupazione", "malattia", "altra")


def _ripartizione_annua(righe: list[RigaEstratto], pubblica: bool = False) -> dict[str, float]:
    """Settimane utili al diritto per tipo, con il tetto di 52 settimane in ogni anno.

    Esempio: in un anno 52 settimane di lavoro e 30 di disoccupazione agricola sovrapposte
    valgono 52 settimane, tutte effettive (la disoccupazione non aggiunge nulla).
    Restituisce {"totali": ..., "disoccupazione": ..., "altra_disoccupazione": ..., ...}.
    """
    zero = int if pubblica else float
    per_anno: dict[int, dict] = defaultdict(lambda: defaultdict(zero))
    for r in righe:
        per_anno[r.dal.year][r.tipo_figurativa] += r.settimane_diritto
    risultato: dict[str, float] = defaultdict(zero)
    for tipi in per_anno.values():
        spazio = zero(SETTIMANE_ANNO)
        for tipo in ORDINE_TIPI:
            preso = min(tipi.get(tipo, 0.0), spazio)
            spazio -= preso
            risultato[tipo or "effettive"] += preso
    risultato["totali"] = sum(risultato.values())
    return risultato


def _arrotonda(valore: float) -> float:
    return round(valore, 1)


def _settimane_forse_mancanti(misura: list[RigaEstratto]) -> list[int]:
    """Anni con poche settimane ma una retribuzione da anno intero: forse mancano settimane.

    Esempio: 15.600 € in 52 settimane, poi 15.600 € in 24, poi 16.120 € in 52: si segnala l'anno di mezzo.
    Si segnala, non si corregge: possono essere arretrati o premi. La retribuzione settimanale deve essere
    almeno il doppio di quella dell'anno prima e dell'anno dopo.
    """
    euro, settimane = defaultdict(float), defaultdict(float)
    for r in misura:
        if r.tipo_figurativa is None and r.retribuzione and r.settimane_calcolo:
            euro[r.dal.year] += r.retribuzione
            settimane[r.dal.year] += r.settimane_calcolo
    media = {anno: euro[anno] / settimane[anno] for anno in euro}
    return [anno for anno in sorted(media) if settimane[anno] <= 39 and anno - 1 in media and anno + 1 in media
            and media[anno] >= 2 * max(media[anno - 1], media[anno + 1])]


def _misura_fpld(righe: list[RigaEstratto], note: list[str]) -> list[RigaEstratto]:
    """Stima solo per la misura. Il diritto e i periodi conservano le righe originali."""
    salari = defaultdict(float)
    lavoro = defaultdict(float)
    occupate = defaultdict(float)
    da_stimare = []
    misura = []
    for r in righe:  # già divise per anno
        anno = r.dal.year
        if (anno <= 2012 and r.descrizione == "Disoccupazione"
                and r.retribuzione == 0 and r.settimane_calcolo > 0):
            da_stimare.append(r)
            continue
        misura.append(r)
        occupate[anno] += r.settimane_calcolo
        # Non basta l'assenza di una nota figurativa: escludere riscatti, volontari e voci ignote.
        testo = r.descrizione.lower()
        if (r.tipo_figurativa is None and r.retribuzione > 0 and r.settimane_calcolo > 0
                and math.isfinite(r.retribuzione) and math.isfinite(r.settimane_calcolo)
                and re.match(r"(lavoro|lav\.|apprendist|operaio|impiegat|dipendente)", testo)
                and not re.search(r"agric|\bagr\b", testo)):
            salari[anno] += r.retribuzione
            lavoro[anno] += r.settimane_calcolo

    stimati = set()
    for r in da_stimare:
        anno = r.dal.year
        base = max((a for a in lavoro if a <= anno), default=None)
        if base is None:
            misura.append(r)
            continue
        settimane = min(r.settimane_calcolo, SETTIMANE_ANNO - occupate[anno])
        if settimane > 0:
            media = salari[base] / lavoro[base]
            misura.append(replace(r, settimane_calcolo=settimane, retribuzione=media * settimane))
            occupate[anno] += settimane
            stimati.add(anno)
    if stimati:
        note.append(
            f"Disoccupazione FPLD, retribuzione stimata per {elenca_anni(stimati)} (art. 8 L. 155/1981). "
            "Si usa la media settimanale del lavoro nell'anno o, se assente, dell'ultimo anno utile precedente. "
            "La stima può essere alta perché l'estratto può comprendere tredicesima e voci simili. "
            "Se si ha il dato INPS, correggere la retribuzione annua (imponibile) nel TOML."
        )
    return misura


def _retribuzioni_annue(misura: list[RigaEstratto], gestione: str) -> list[dict]:
    """Imponibile e settimane di ogni anno di una gestione diversa dalla principale."""
    imponibili: dict[int, float] = defaultdict(float)
    for r in misura:
        imponibili[r.dal.year] += r.retribuzione
    settimane = _settimane_per_anno(misura, "settimane_calcolo")
    return [
        {"anno": anno, "gestione": gestione, "imponibile": round(imponibile, 2),
         "settimane": _arrotonda(settimane.get(anno, 0))}
        for anno, imponibile in sorted(imponibili.items()) if imponibile > 0
    ]


def caso_da_estratto(percorso: str | Path, tipo: str | None = None) -> tuple[dict, list[str]]:
    """Legge l'estratto XML. Restituisce (dati del caso, note per l'operatore).

    tipo: "privato", "pubblico" o "sicurezza" (vedi TIPI_SIMULAZIONE). Senza, si riconosce dall'estratto.
    I dati hanno la stessa forma del file TOML: {"assistito": {...}, "retribuzioni": [...]}.
    """
    # Un file rovinato o incompleto deve dare un messaggio chiaro, non un errore di Python.
    note: list[str] = []
    if tipo is not None and tipo not in TIPI_SIMULAZIONE:
        raise ValueError(f"Tipo di simulazione non riconosciuto: scegliere fra {', '.join(TIPI_SIMULAZIONE)}.")
    try:
        radice = ET.parse(percorso).getroot()
        anagrafiche = radice.findall("DatiAnagrafici")
        if len(anagrafiche) > 1:
            raise ValueError("Più sezioni DatiAnagrafici nello stesso estratto. Verificare il file prima del calcolo.")
        anagrafica = radice.find("DatiAnagrafici")
        # Non scegliere il primo valore se un campo è ripetuto e discordante.
        sessi = {SESSI.get((n.text or "").strip().lower()) for n in radice.findall("DatiAnagrafici/Sesso")}
        try:
            nascite = {_data(n) for n in radice.findall("DatiAnagrafici/DataNascita")}
        except ValueError:
            nascite = set()
        try:
            emissione = _data(radice.find("Aggiornamento/DataEmissioneEstratto"))
        except ValueError as errore:
            raise ValueError("DataEmissioneEstratto non valida. Controllare la data di emissione.") from errore
        senza_data = _togli_righe_senza_data(radice)
        generali = leggi_righe(radice)
        comparto = tipo == "sicurezza" or (tipo is None and _e_comparto_sicurezza(radice, generali))
        scelta_pubblica = comparto or tipo == "pubblico"
        privato = tipo == "privato" or (not scelta_pubblica and any(r.fondo in GESTIONI_CALCOLATE for r in generali))
        pubblici = _elenco_pubblici(radice, note) if privato else _righe_pubblici(radice, note, comparto)
        if scelta_pubblica and not pubblici:
            raise ValueError("Nell'estratto non ci sono contributi da dipendente pubblico. Scegliere un altro tipo di simulazione.")
        gs, retribuzioni_gs, incompleti_gs = _righe_gestione_separata(radice, note)
        righe = generali + gs + pubblici
    except ET.ParseError as errore:
        raise ValueError(f"il file non è un XML valido ({errore}). Riscaricarlo dal sito INPS.") from errore
    except (AttributeError, TypeError) as errore:
        raise ValueError("l'estratto è incompleto: manca una data in una riga dei contributi.") from errore
    if senza_data:
        note.append("Righe dell'estratto senza data, NON contate: " + "; ".join(senza_data)
                    + ". Controllarle sull'estratto e aggiungerle a mano.")

    # Gestione principale: quella, tra le gestioni che il programma calcola, con più settimane.
    # Esempio: 30 anni da artigiano e 3 da dipendente -> il caso è da artigiano (ART) e il
    # lavoro dipendente resta elencato tra le altre gestioni.
    settimane_fondo: dict[str, float] = defaultdict(float)
    for r in righe:
        if r.fondo in GESTIONI_CALCOLATE and not scelta_pubblica:
            settimane_fondo[r.fondo] += r.settimane_diritto
    if not settimane_fondo and pubblici and tipo != "privato":
        # Se la scelta è chiara le altre gestioni si elencano a parte, senza contarle.
        if scelta_pubblica:
            pass
        elif len(righe) != len(pubblici) or radice.find(".//RigaParasubordinati") is not None:
            raise ValueError("Più gestioni insieme alla cassa pubblica. Verificare i periodi separatamente. Nessun importo.")
        if not any(r.settimane_diritto for r in pubblici):
            raise ValueError("Nessun servizio pubblico utile al diritto indicato.")
        settimane_fondo[pubblici[0].fondo] = sum(r.settimane_diritto for r in pubblici)
    if not settimane_fondo:
        raise ValueError(
            "Nell'estratto non ci sono contributi da lavoro dipendente (FPLD), da artigiano (ART) "
            "o da commerciante (COM), né servizi pubblici utilizzabili."
        )
    principale = max(settimane_fondo, key=settimane_fondo.get)
    pubblica = principale in CASSE_PUBBLICHE.values()
    converti = float if pubblica else _arrotonda
    principali = [r for r in righe if r.fondo == principale]
    altre = [r for r in righe if r.fondo != principale]

    # Settimane utili al diritto, con il tetto di 52 l'anno, divise per tipo.
    ripartizione = _ripartizione_annua(principali, pubblica)
    diritto = _settimane_per_anno(principali, "settimane_diritto")
    totali = ripartizione["totali"]
    figurative = ripartizione
    tutte_figurative = totali - ripartizione["effettive"]

    # Retribuzioni e settimane per il calcolo, anno per anno.
    misura = _misura_fpld(principali, note) if principale == "FPLD" else principali
    retribuzioni_anno: dict[int, float] = defaultdict(float)
    incompleti = set()
    for r in misura:
        if pubblica and (not r.retribuzione or not r.settimane_calcolo):
            incompleti.add(r.dal.year)
            continue
        retribuzioni_anno[r.dal.year] += r.retribuzione
    calcolo = _settimane_per_anno([r for r in misura if r.dal.year not in incompleti], "settimane_calcolo")
    retribuzioni = [
        {"anno": anno, "imponibile": round(retribuzioni_anno[anno], 2), "settimane": converti(calcolo.get(anno, 0))}
        for anno in sorted(retribuzioni_anno)
        if retribuzioni_anno[anno] > 0 and anno not in incompleti
    ]

    assistito = {
        "nome": f"{_testo(anagrafica, 'Cognome')} {_testo(anagrafica, 'Nome')}".strip() or "Assistito",
        "sesso": sessi.pop() if len(sessi) == 1 else None,
        "data_nascita": nascite.pop() if len(nascite) == 1 else None,
        "gestione": principale,
        "data_riferimento": emissione if pubblica else emissione or max(r.al for r in principali),
        # Il primo contributo in QUALSIASI gestione decide se la posizione è contributiva pura
        # (L. 335/1995): chi ha contributi da commerciante prima del 1996 non lo è.
        # I periodi esteri (EXT) restano fuori: contano solo con le convenzioni internazionali.
        "primo_contributo": min(
            r.dal for r in righe if (not pubblica and r.fondo == principale)
            or (r.settimane_diritto > 0 and r.fondo != "EXT")
        ),
        "settimane_totali": converti(totali),
        "settimane_figurative": converti(tutte_figurative),
        "settimane_figurative_disoccupazione": converti(figurative["disoccupazione"]),
        "settimane_figurative_altra_disoccupazione": converti(figurative["altra_disoccupazione"]),
        "settimane_figurative_malattia": converti(figurative["malattia"]),
        # Dall'estratto non si sa se lavora ancora: si ipotizza che non versi più contributi.
        "settimane_annue_future": 0.0,
    }
    if any("milit" in r.descrizione.lower() and r.settimane_diritto > 0 for r in righe):
        assistito["servizio_militare"] = True  # già accreditato: non serve chiederlo
    for campo in ("sesso", "data_nascita", "data_riferimento"):
        if assistito[campo] is None:
            note.append(f"Campo {campo} mancante o non riconosciuto. Completarlo nel TOML prima del calcolo.")
    if pubblica or assistito["primo_contributo"].year < 1996:
        for anno in ((1992, 1994, 1995, 2011) if pubblica else (1992, 1995, 2011)):
            assistito[f"settimane_al_{anno}"] = converti(sum(s for a, s in diritto.items() if a <= anno))
    if comparto:
        assistito["comparto_sicurezza"] = True
        note.append(("Militare o poliziotto riconosciuto dall'estratto: confermare. " if tipo is None else "")
                    + "Controllare il limite di età del grado.")
        if emissione and any(r.al > emissione for r in pubblici):
            raise ValueError("Il servizio pubblico termina dopo la data di emissione dell'estratto.")
    elif pubblica:
        # La base dell'ultimo giorno non si ricava dall'imponibile dell'anno.
        ultima = _euro_pubblici(_testo(radice, ".//GestionePubblica/UltimaRetribuzioneAnnua"))
        assistito["ultima_retribuzione_annua"] = ultima or None
        if not ultima:
            note.append("Manca ultima_retribuzione_annua, base annua dell'ultimo giorno di servizio. "
                        "Per la quota A completarla a mano, senza usare l'ultimo imponibile come sostituto.")
        note.append("Le voci accessorie non sono determinate dall'importazione. Verificarle prima del calcolo, "
                    "senza aggiungere importi già compresi nell'imponibile.")
        if principale == "CTPS":
            note.append("CTPS: confermare che si tratti di personale civile. Per militari e polizia cambiare il tipo di simulazione.")
        if emissione and any(r.al > emissione for r in pubblici):
            raise ValueError("Il servizio pubblico termina dopo la data di emissione dell'estratto.")
        if incompleti:
            note.append("Retribuzione o servizio utile alla misura assente, nullo o non distinto per anno. "
                        "Completare le retribuzioni per gli anni " + ", ".join(map(str, sorted(incompleti))) + ".")

    # Altre gestioni: elencate, non sommate.
    if altre:
        per_fondo: dict[str, list[RigaEstratto]] = defaultdict(list)
        for r in altre:
            per_fondo[r.fondo].append(r)
        elenco = []
        for fondo, righe_fondo in per_fondo.items():
            settimane = float(sum(_settimane_per_anno(righe_fondo, "settimane_diritto").values()))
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
    if assistito["primo_contributo"] < min(r.dal for r in principali):
        note.append(
            f"Primo contributo ({assistito['primo_contributo'].strftime('%d/%m/%Y')}) in un'altra gestione: "
            "la posizione non è contributiva pura anche se nella gestione principale si è iniziato più tardi."
        )

    # Gestione Separata senza mesi accreditati nell'estratto: si segnala, non si inventa.
    if not gs and (incompleti_gs or radice.find(".//RigaParasubordinati") is not None):
        assistito["altre_gestioni"].append("Gestione Separata: mesi accreditati non indicati nell'estratto")
        note.append("Gestione Separata: l'estratto ha compensi ma non i mesi accreditati. Chiederli all'INPS.")

    # Periodi per il cumulo: solo se tutte le gestioni con contributi utili sono fra quelle calcolate.
    periodi = []
    utili = [r for r in righe if r.settimane_diritto > 0]
    fondi = {r.fondo for r in utili}
    if len(fondi) > 1 and fondi <= {*GESTIONI_CALCOLATE, "GS"}:
        periodi = periodi_da_righe(utili, assistito["data_riferimento"])
        misure = {principale: misura}
        # Le retribuzioni della gestione principale ci sono già: si aggiungono quelle delle altre.
        for fondo in sorted(fondi - {principale, "GS"}):
            proprie = [r for r in righe if r.fondo == fondo]
            misure[fondo] = _misura_fpld(proprie, note) if fondo == "FPLD" else proprie
            retribuzioni.extend(_retribuzioni_annue(misure[fondo], fondo))
        retribuzioni.extend(retribuzioni_gs)
        mancanti = [r for m in misure.values() for r in m
                    if r.settimane_diritto > 0 and (not r.retribuzione or not r.settimane_calcolo)]
        for campo, anni in (
            ("anni_incompleti_cumulo", {r.dal.year for r in mancanti if r.fondo == "FPLD"}),
            ("anni_disoccupazione_fpld", {r.dal.year for r in mancanti if r.fondo == "FPLD" and not r.retribuzione
                                          and r.tipo_figurativa in ("disoccupazione", "altra_disoccupazione")}),
            ("anni_incompleti_autonomi", {r.dal.year for r in mancanti if r.fondo != "FPLD"}),
        ):
            if anni:
                assistito[campo] = sorted(anni)
        if incompleti_gs:
            assistito["anni_incompleti_gs"] = incompleti_gs
        if mancanti or incompleti_gs:
            note.append("Dopo aver integrato i dati togliere gli anni corretti dagli elenchi delle incompletezze.")
        note.append(
            "Periodi per cumulo e totalizzazione ricavati dalle settimane dell'estratto (52 settimane = 12 mesi, "
            "mai più del dovuto): la data di maturazione può spostarsi di qualche mese. I mesi della Gestione "
            "Separata si contano dall'inizio dell'anno. Controllarli se il diritto è vicino."
        )

    if not pubblica:
        sospetti = _settimane_forse_mancanti(misura)
        if sospetti:
            note.append(
                f"Poche settimane ma retribuzione da anno intero: {', '.join(map(str, sospetti))}. Controllare con buste "
                "paga o CU se mancano settimane e, nel caso, chiedere la correzione all'INPS."
            )
        ultimo = max(r.al for r in principali)
        if emissione and 31 <= (emissione - ultimo).days <= 366:
            note.append(
                f"Ultimo contributo registrato il {ultimo.strftime('%d/%m/%Y')}, prima della data dell'estratto: i mesi in "
                "mezzo non sono stimati. Se il lavoro è continuato, con i campi del futuro indicare anche "
                f"data_riferimento = {ultimo.isoformat()}."
            )

    if _anni_agricoli(radice):
        note.append(
            "Lavoro agricolo: le giornate sono convertite in settimane in modo approssimato "
            "(270 giornate = 52 settimane, massimo 52 l'anno). Sostituire i totali con le settimane "
            "certificate nell'ECOCERT."
        )
    senza_retribuzione = 0 if pubblica else sum(r.settimane_calcolo for r in misura if r.retribuzione == 0)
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
    return {"assistito": assistito, "retribuzioni": retribuzioni, "contributi": _contributi_per_anno(righe, pubblica),
            "periodi": periodi}, note


def _contributi_per_anno(righe: list[RigaEstratto], pubblica: bool = False) -> list[dict]:
    """Settimane per anno e per gestione, al massimo 52 per gestione: prima il lavoro,
    poi le figurative. Servono solo ai grafici della situazione contributiva."""
    somme: dict[tuple[int, str], dict[str, float]] = defaultdict(lambda: defaultdict(int if pubblica else float))
    for r in righe:
        tipo = "figurative" if r.tipo_figurativa else "effettive"
        somme[(r.dal.year, r.fondo)][tipo] += r.settimane_diritto
        if r.fondo == "CTPS":
            somme[(r.dal.year, r.fondo)]["aumento"] += r.settimane_diritto * r.aumento
            somme[(r.dal.year, r.fondo)]["servizio_senza_aumento"] += r.settimane_diritto * r.senza_aumento
    risultato = []
    for (anno, fondo), s in sorted(somme.items()):
        effettive = min(s["effettive"], SETTIMANE_ANNO)
        figurative = min(s["figurative"], SETTIMANE_ANNO - effettive)
        if effettive + figurative > 0:
            converti = float if pubblica else _arrotonda
            risultato.append({"anno": anno, "gestione": fondo,
                              "effettive": converti(effettive), "figurative": converti(figurative)}
                             | {k: converti(s[k]) for k in ("aumento", "servizio_senza_aumento") if s[k] > 0})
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
    # Le stringhe TOML ammettono gli escape JSON. Conservare i caratteri
    # Unicode ed evitare che una nuova riga spezzi un campo del caso.
    return json.dumps(str(v), ensure_ascii=False).replace("\x7f", "\\u007f")


def dati_in_toml(dati: dict, note: list[str]) -> str:
    """Il caso in formato TOML, pronto da salvare e completare."""
    righe = ["# mariaPensioni — caso importato dall'estratto conto INPS (XML). Controllare e completare.", ""]
    righe += [f"# NOTA: {riga}" for n in note for riga in n.splitlines()]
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
