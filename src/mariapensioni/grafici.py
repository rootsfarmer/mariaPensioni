"""Grafici in testo della situazione contributiva, prima della verifica del diritto.

Tre grafici fatti con caratteri a blocchi, leggibili in qualsiasi finestra di testo:
1. settimane per gestione;
2. quanto manca ai requisiti contributivi di ogni pensione;
3. anno per anno, con gli anni senza contributi in evidenza (da controllare: servizio
   militare, maternità, lavoro all'estero, periodi non registrati).
"""

from __future__ import annotations

from .date_utils import formatta_settimane as _numero
from .import_estratto import NOMI_FONDI
from .modelli import ContributiAnno

LAVORO = "█"  # lavoro dipendente (FPLD)
FIGURATIVI = "▒"  # disoccupazione, malattia, maternità...
ALTRE = "▓"  # altre gestioni italiane (commercianti, artigiani...)
ESTERO = "░"  # periodi all'estero
VUOTO = "·"

LARGHEZZA = 40  # lunghezza massima delle barre dei primi due grafici
SETTIMANE_PER_CARATTERE = 2  # grafico anno per anno: 52 settimane = 26 caratteri


def _barra(parti: list[tuple[str, float]], scala: float, larghezza: int) -> str:
    """Barra fatta di più pezzi: [(carattere, valore), ...]; scala = valore della barra piena."""
    testo = ""
    for carattere, valore in parti:
        n = round(valore / scala * larghezza) if scala else 0
        if valore > 0 and n == 0:
            n = 1  # anche poche settimane si devono vedere
        testo += carattere * n
    return testo[:larghezza].ljust(larghezza, VUOTO)


def grafici_situazione(r) -> list[str]:
    c = r.caso
    righe: list[str] = []
    a = righe.append
    # Dati anno per anno: ci sono con l'estratto XML. Nei casi scritti a mano di solito no,
    # e allora si mostrano solo i totali (le retribuzioni non bastano: mancherebbero anni).
    contributi = c.contributi_per_anno

    # --- 1. Settimane per gestione ---------------------------------------------------
    a("SITUAZIONE CONTRIBUTIVA")
    a("")
    a(f"  Settimane per gestione            {LAVORO} lavoro   {FIGURATIVI} figurativi")
    gestioni: dict[str, list[ContributiAnno]] = {}
    for x in contributi:
        gestioni.setdefault(x.gestione, []).append(x)
    if not gestioni:  # caso scritto a mano senza dati per anno: solo i totali
        gestioni[c.gestione] = [ContributiAnno(anno=c.data_riferimento.year, gestione=c.gestione,
                                               effettive=c.settimane_totali - c.settimane_figurative,
                                               figurative=c.settimane_figurative)]
    totali = {g: sum(x.effettive + x.figurative for x in v) for g, v in gestioni.items()}
    scala = max(totali.values()) or 1
    for g, elenco in sorted(gestioni.items(), key=lambda kv: -totali[kv[0]]):
        eff = sum(x.effettive for x in elenco)
        fig = sum(x.figurative for x in elenco)
        primo = min(x.anno for x in elenco) if contributi else c.primo_contributo.year
        anni = f"{primo}-{max(x.anno for x in elenco)}"
        dettaglio = _numero(eff + fig) + (f" (di cui {_numero(fig)} fig.)" if fig > 0 else "")
        a(f"  {NOMI_FONDI.get(g, g)[:24]:<24} {_barra([(LAVORO, eff), (FIGURATIVI, fig)], scala, LARGHEZZA)}"
          f"  {dettaglio}  {anni}")
    if c.gestione == "FPLD" and len(gestioni) > 1:
        a("  Le altre gestioni non sono sommate: vedi cumulo e totalizzazione nelle verifiche.")
    a("")

    # --- 2. Quanto manca ai requisiti ------------------------------------------------
    con_requisito = [e for e in r.esiti if e.applicabile and e.requisito_settimane]
    if con_requisito:
        a(f"  Verso i requisiti contributivi ({c.gestione}, settimane al {c.data_riferimento.strftime('%d/%m/%Y')})")
        for e in con_requisito:
            # settimane che contano per questa pensione (es. le contributive senza figurativi)
            utili = e.settimane_utili if e.settimane_utili is not None else c.settimane_totali
            fatto = min(utili, e.requisito_settimane)
            percentuale = utili / e.requisito_settimane * 100
            manca = e.requisito_settimane - utili
            esito = "raggiunto" if manca <= 0 else f"mancano {_numero(manca)}"
            escluse = c.settimane_totali - utili
            nota = f" (senza {_numero(escluse)} figurative)" if escluse > 0 else ""
            barra = _barra([(LAVORO, fatto)], e.requisito_settimane, 30)
            quota = f"{min(percentuale, 100):3.0f}%"
            if manca > 0:
                barra = barra[:-1] + VUOTO
                if percentuale >= 99.5:
                    quota = ">99%"
                elif 0 < percentuale <= 0.5:
                    quota = "<1%"
            a(f"  {e.nome[:32]:<32} {barra}"
              f" {quota}  {_numero(utili)}/{_numero(e.requisito_settimane)}"
              f"  {esito}{nota}")
        a("  (le date tengono conto anche dei contributi futuri ipotizzati; vedi ogni pensione)")
        a("")

    # --- 3. Anno per anno ------------------------------------------------------------
    if contributi:
        a(f"  Anno per anno (52 settimane = barra piena)   {LAVORO} lavoro  {FIGURATIVI} figurativi"
          f"  {ALTRE} altre gestioni  {ESTERO} estero")
        per_anno: dict[int, list[ContributiAnno]] = {}
        for x in contributi:
            per_anno.setdefault(x.anno, []).append(x)
        larghezza = 52 // SETTIMANE_PER_CARATTERE
        buchi = []
        for anno in range(min(per_anno), max(per_anno) + 1):
            elenco = per_anno.get(anno, [])
            if not elenco:
                buchi.append(anno)
                a(f"  {anno} {VUOTO * larghezza}   0  <- nessun contributo")
                continue
            parti = []
            for x in elenco:
                if x.gestione == "FPLD":
                    parti += [(LAVORO, x.effettive), (FIGURATIVI, x.figurative)]
                elif x.gestione == "EXT":
                    parti.append((ESTERO, x.effettive + x.figurative))
                else:
                    parti.append((ALTRE, x.effettive + x.figurative))
            settimane = min(sum(x.effettive + x.figurative for x in elenco), 52)
            nomi = ", ".join(sorted({NOMI_FONDI.get(x.gestione, x.gestione).split(" (")[0] for x in elenco}))
            a(f"  {anno} {_barra(parti, 52, larghezza)} {_numero(settimane):>3}  {nomi}")
        if buchi:
            a(f"  Anni senza contributi: {len(buchi)}. Verificare servizio militare, maternità, lavoro "
              "all'estero o periodi non registrati.")
        a("")
    return righe
