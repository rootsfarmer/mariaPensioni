"""Lettura dell'ECOCERT (estratto conto certificativo INPS) in PDF: il riepilogo delle settimane.

L'ECOCERT riporta le settimane CERTIFICATE dall'INPS, già convertite (giornate agricole,
part-time): sono più affidabili di quelle ricavate dall'estratto XML. Il primo riquadro di
ogni gestione elenca, per tipo di contribuzione, due colonne:
- "collegato all'età": contribuzione valida per il requisito minimo che si somma all'età;
- "in alternativa all'età": tutta la contribuzione utile per la pensione anticipata
  ordinaria (quella dei 42 anni e 10 mesi), come spiega la nota dell'INPS sull'ECOCERT.

Sicurezza: molti ECOCERT sono scansioni con errori di lettura. Il riepilogo si accetta solo
se la somma delle voci è uguale al totale stampato dall'INPS; altrimenti si dà errore e i
dati vanno inseriti a mano. Meglio nessun numero che un numero sbagliato.

Serve il pacchetto facoltativo:  pip install -e ".[pdf]"
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# Voci del riepilogo, come le stampa l'INPS (bastano le prime parole per riconoscerle).
VOCI = (
    "Lavoro dipendente o assimilato",
    "Figurativi non agricoli",
    "Disoccupazione",
    "Malattia",
    "Lavoro agricolo dipendente",
    "Lavoro autonomo: artigiano",
    "Lavoro autonomo: esercente att. commerciale",
    "Lavoro autonomo: Coltivatore diretto",
    "Maggiorazioni per benefici",
    "Enti Creditizi",
    "Obbligatoria pescatori",
    "Gestione Separata",
    "Fondo Esattoriali",
)

GESTIONI = (  # parola nel titolo del riquadro -> codice della gestione (in quest'ordine)
    ("cassa pensioni", "PUBBLICA"),  # casse dei dipendenti pubblici (CPDEL ecc.): prima di FPLD
    ("lavoratori dipendenti", "FPLD"),
    ("commercianti", "COM"),
    ("artigiani", "ART"),
    ("coltivatori", "CD"),
)

NUMERO = re.compile(r"^\d{1,3}(?:\.\d{3})*$")  # 1.234 oppure 56
TOTALE = re.compile(r"Totale contributi dal (\d{2})-(\d{2})-(\d{4}) al (\d{2})-(\d{2})-(\d{4})(.*)")


@dataclass
class RiepilogoGestione:
    gestione: str  # FPLD, COM, ART, CD o "?"
    prestazione: str  # "anticipata", "vecchiaia" o "?"
    dal: date
    al: date
    voci: dict[str, tuple[int, int]] = field(default_factory=dict)  # voce -> (collegato, alternativa)
    totale_collegato: int = 0
    totale_alternativa: int = 0
    nota: str = ""  # riquadro non letto, con il motivo (es. gestione pubblica)


def _semplice(testo: str) -> str:
    """Minuscole, senza accenti e spazi doppi: per riconoscere le voci."""
    testo = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode()
    return " ".join(testo.lower().split())


def _numeri(testo: str) -> list[int]:
    return [int(t.replace(".", "")) for t in testo.split() if NUMERO.match(t)]


def leggi_testo_pdf(percorso: str | Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as errore:
        raise ValueError('per leggere i PDF serve il pacchetto facoltativo: pip install -e ".[pdf]"') from errore
    try:
        return "\n".join((pagina.extract_text() or "") for pagina in PdfReader(str(percorso)).pages)
    except Exception as errore:  # PDF rovinato o protetto
        raise ValueError(f"il PDF non si riesce a leggere ({errore})") from errore


def riepilogo_da_testo(testo: str) -> list[RiepilogoGestione]:
    """I riquadri di riepilogo (uno per gestione), già controllati sul totale."""
    righe = [r.strip() for r in testo.splitlines() if r.strip()]
    risultato = []
    i = 0
    while i < len(righe):
        if not (righe[i].startswith("Contributi") and "utili per il raggiungimento" in righe[i]):
            i += 1
            continue
        titolo = _semplice(" ".join(righe[i:i + 3]))
        gestione = next((codice for parola, codice in GESTIONI if parola in titolo), "?")
        prestazione = "anticipata" if "anticipata" in titolo else "vecchiaia" if "vecchiaia" in titolo else "?"
        voci: dict[str, tuple[int, int]] = {}
        voce_aperta = None
        j = i + 1
        if "settimanali" not in _semplice(righe[i]):
            # casse pubbliche: contributi in anni, mesi e giorni, non in settimane (versione 0.5)
            while j < len(righe) and not righe[j].startswith("Totale contributi"):
                j += 1
            risultato.append(RiepilogoGestione(
                gestione, prestazione, date.min, date.min,
                nota="riquadro in anni, mesi e giorni (gestione pubblica): non letto, da inserire a mano",
            ))
            i = j + 1
            continue
        while j < len(righe):
            riga = righe[j]
            m = TOTALE.match(riga)
            if m:
                # i due totali: sulla stessa riga (pypdf) o nelle due righe sotto
                numeri = _numeri(m.group(7))
                for seguente in righe[j + 1:j + 3]:
                    if NUMERO.match(seguente):
                        numeri.append(int(seguente.replace(".", "")))
                if len(numeri) < 2:
                    raise ValueError("ECOCERT: totale del riepilogo non leggibile")
                g = [int(x) for x in m.groups()[:6]]
                riepilogo = RiepilogoGestione(
                    gestione, prestazione, date(g[2], g[1], g[0]), date(g[5], g[4], g[3]), voci,
                    totale_collegato=numeri[0], totale_alternativa=numeri[1],
                )
                _controlla(riepilogo)
                risultato.append(riepilogo)
                break
            semplice = _semplice(riga)
            voce = next((v for v in VOCI if semplice.startswith(_semplice(v))), None)
            if voce:
                numeri = _numeri(riga[len(voce):])  # numeri sulla stessa riga (pypdf)
                voce_aperta = None
                if len(numeri) >= 2:
                    voci[voce] = (numeri[-2], numeri[-1])
                elif len(numeri) == 1:
                    # un solo numero: vale solo "in alternativa all'età" (es. la disoccupazione
                    # non serve per il requisito minimo collegato all'età). Il controllo sul
                    # totale stampato conferma o smentisce questa lettura.
                    voci[voce] = (0, numeri[0])
                else:
                    voce_aperta = voce  # i numeri possono stare nelle righe sotto
            elif voce_aperta and NUMERO.match(riga):
                gia = voci.get(voce_aperta, ())
                voci[voce_aperta] = (*gia, int(riga.replace(".", "")))  # type: ignore[assignment]
            j += 1
        i = j + 1
    if not any(not r.nota for r in risultato):
        raise ValueError(
            "nel PDF non c'è un riepilogo ECOCERT leggibile (forse è una scansione): inserire le settimane a mano"
        )
    return risultato


def _controlla(r: RiepilogoGestione) -> None:
    """La somma delle voci deve dare il totale stampato: altrimenti la lettura non è sicura."""
    for voce, valori in r.voci.items():
        if len(valori) == 1:
            r.voci[voce] = (0, valori[0])  # come sopra: un solo numero è della seconda colonna
        elif len(valori) != 2:
            raise ValueError(f"ECOCERT: la voce '{voce}' non si legge con sicurezza (scansione?)")
    collegato = sum(v[0] for v in r.voci.values())
    alternativa = sum(v[1] for v in r.voci.values())
    if (collegato, alternativa) != (r.totale_collegato, r.totale_alternativa):
        raise ValueError(
            "ECOCERT: la somma delle voci non corrisponde al totale stampato "
            "(probabile scansione con errori di lettura): inserire le settimane a mano"
        )


def leggi_ecocert(percorso: str | Path) -> list[RiepilogoGestione]:
    return riepilogo_da_testo(leggi_testo_pdf(percorso))


# Voci che appartengono ad altre gestioni: se ci sono, il totale dell'ECOCERT non è
# confrontabile con le sole settimane della gestione principale lette dall'XML.
VOCI_ALTRE_GESTIONI = (
    "Lavoro autonomo: artigiano",
    "Lavoro autonomo: esercente att. commerciale",
    "Lavoro autonomo: Coltivatore diretto",
    "Gestione Separata",
    "Enti Creditizi",
    "Obbligatoria pescatori",
    "Fondo Esattoriali",
)


def applica_ecocert(dati: dict, note: list[str], riepiloghi: list[RiepilogoGestione]) -> None:
    """Confronta le settimane lette dall'XML con quelle certificate dall'ECOCERT.

    Le settimane certificate sostituiscono quelle dell'XML solo quando il confronto è
    sicuro: stessa gestione, ECOCERT non più vecchio dell'XML, nessuna voce di altre
    gestioni nel riquadro. Negli altri casi si scrive solo una nota per l'operatore.
    """
    a = dati["assistito"]
    gestione = a["gestione"]
    for r in riepiloghi:
        if r.nota:
            note.append(f"ECOCERT, gestione {r.gestione}: {r.nota}.")
    riquadro = next((r for r in riepiloghi if r.gestione == gestione and not r.nota), None)
    if riquadro is None:
        note.append(f"L'ECOCERT non contiene il riepilogo della gestione {gestione}: settimane dall'XML.")
        return
    dall_xml = a["settimane_totali"]
    certificate = riquadro.totale_alternativa
    if abs(certificate - dall_xml) < 1:
        note.append(f"Settimane confermate dall'ECOCERT ({certificate}).")
        return
    ultimo_anno_xml = max((c["anno"] for c in dati.get("contributi", []) if c["gestione"] == gestione), default=0)
    altre = [v for v in VOCI_ALTRE_GESTIONI if riquadro.voci.get(v, (0, 0)) != (0, 0)]
    if ultimo_anno_xml > riquadro.al.year:
        note.append(
            f"ATTENZIONE: l'ECOCERT (contributi fino al {riquadro.al:%d/%m/%Y}) è più vecchio dell'XML: "
            f"certifica {certificate} settimane, l'XML ne dà {dall_xml}. Restano quelle dell'XML."
        )
    elif altre:
        note.append(
            f"ATTENZIONE: l'ECOCERT certifica {certificate} settimane comprese altre gestioni "
            f"({', '.join(altre)}); l'XML ne dà {dall_xml} per la sola gestione {gestione}. Verificare a mano."
        )
    else:
        a["settimane_totali"] = float(certificate)
        note.append(
            f"Settimane totali prese dall'ECOCERT, dato certificato dall'INPS: {certificate} "
            f"(dall'XML risultavano {dall_xml}). Le altre settimane del caso restano quelle dell'XML."
        )
