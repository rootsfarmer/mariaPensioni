"""Verifiche da fare e domande da porre all'assistito.

Ogni verifica compare solo se serve: quando il dato che la riguarda manca nel caso,
oppure quando la situazione dell'assistito la rende pertinente. Una volta inserito
il dato nel file del caso, la domanda non viene più posta.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .date_utils import formatta_data
from .diritto import EsitoPrestazione
from .modelli import Caso

# Il servizio di leva obbligatorio è stato sospeso dal 1° gennaio 2005: interessa i nati fino al 1985.
ULTIMA_CLASSE_LEVA = 1985


@dataclass
class Verifica:
    titolo: str
    testo: str
    norma: str = ""
    domanda: bool = False  # True: informazione da chiedere all'assistito


REGOLA_MATERNITA = (
    "I periodi di astensione obbligatoria (2 mesi prima e 3 dopo il parto) non coperti da "
    "contribuzione si accreditano a domanda come figurativi, se al momento della domanda "
    "risultano almeno 5 anni di contributi. Il congedo parentale fuori dal rapporto di "
    "lavoro si può riscattare (fino a 5 anni)."
)


def _buchi_maternita(caso: Caso) -> list[str]:
    """Per ogni nascita, gli anni del periodo di maternità (2 mesi prima, 3 dopo) con meno
    di 52 settimane nell'estratto: lì il periodo potrebbe essere scoperto.

    L'estratto letto dal programma ha le settimane per anno, non per mese: quindi si dice
    "fino a N settimane potrebbero mancare", da controllare sulle righe dell'estratto.
    """
    settimane_anno: dict[int, float] = {}
    for c in caso.contributi_per_anno:
        if c.gestione != "EXT":  # l'estero conta solo con le convenzioni
            settimane_anno[c.anno] = settimane_anno.get(c.anno, 0) + c.effettive + c.figurative
    righe = []
    for nascita in sorted(caso.date_nascita_figli):
        inizio = _sposta_mesi(nascita, -2)
        fine = _sposta_mesi(nascita, 3)
        mancanti = []
        for anno in range(inizio.year, fine.year + 1):
            # settimane del periodo di maternità che cadono in quell'anno
            dal, al = max(inizio, date(anno, 1, 1)), min(fine, date(anno, 12, 31))
            nel_periodo = ((al - dal).days + 1) / 7
            scoperte = min(nel_periodo, max(52 - min(settimane_anno.get(anno, 0), 52), 0))
            if scoperte >= 1:
                mancanti.append(f"{anno}: {settimane_anno.get(anno, 0):.0f} settimane su 52, "
                                f"fino a {scoperte:.0f} del periodo potrebbero mancare")
        if mancanti:
            righe.append(f"nascita del {nascita:%m/%Y} ({'; '.join(mancanti)})")
    return righe


def _sposta_mesi(d: date, mesi: int) -> date:
    totale = d.year * 12 + d.month - 1 + mesi
    anno, mese = divmod(totale, 12)
    return date(anno, mese + 1, min(d.day, 28))  # stesso giorno (al massimo il 28)


def _testo_maternita(caso: Caso) -> str:
    # Solo mese e anno delle nascite: il giorno non serve e non deve uscire nei resoconti.
    elenco = ", ".join(f"{d:%m/%Y}" for d in sorted(caso.date_nascita_figli))
    if not caso.contributi_per_anno:
        return f"Controllare nell'estratto conto i mesi intorno alle nascite ({elenco}). " + REGOLA_MATERNITA
    buchi = _buchi_maternita(caso)
    if not buchi:
        return (f"Gli anni delle nascite ({elenco}) risultano coperti per intero nell'estratto: "
                "nessun buco da accreditare per la maternità. " + REGOLA_MATERNITA)
    return ("Possibili periodi di maternità senza contributi, da controllare sulle righe "
            f"dell'estratto: {'; '.join(buchi)}. " + REGOLA_MATERNITA)


def _benefici_madri_contributive(n_figli: int) -> str:
    anticipo = min(4 * n_figli, 12)
    anni_coeff = 1 if n_figli <= 2 else 2
    return (
        f"Con {n_figli} figl{'io' if n_figli == 1 else 'i'} spetta, in alternativa: anticipo dell'età "
        f"di vecchiaia di {anticipo} mesi, oppure coefficiente di trasformazione dell'età superiore "
        f"di {anni_coeff} ann{'o' if anni_coeff == 1 else 'i'}. Entrambe le ipotesi sono calcolate nelle note "
        "delle prestazioni: scegliere la più conveniente."
    )


def elenca_verifiche(caso: Caso, esiti: list[EsitoPrestazione]) -> list[Verifica]:
    v: list[Verifica] = []
    non_maturabili = [e for e in esiti if e.applicabile and e.esito == "non maturabile"]

    # --- figli e maternità (solo per le donne) ----------------------------------------
    if caso.sesso == "F":
        if caso.numero_figli is None:
            v.append(Verifica(
                "Figli",
                "Chiedere se ha figli e le loro date di nascita. Servono per: soglia ridotta della "
                "pensione anticipata contributiva, benefici per le madri nel sistema contributivo, "
                "accredito della maternità avvenuta fuori dal rapporto di lavoro.",
                domanda=True,
            ))
        elif caso.numero_figli > 0:
            if len(caso.date_nascita_figli) < caso.numero_figli:
                v.append(Verifica(
                    "Date di nascita dei figli",
                    "Chiedere le date di nascita dei figli per controllare nell'estratto conto se i "
                    "periodi di maternità sono coperti da contribuzione.",
                    domanda=True,
                ))
            else:
                v.append(Verifica(
                    "Maternità fuori dal rapporto di lavoro",
                    _testo_maternita(caso),
                    norma="art. 25, c. 2, e art. 35, c. 5, D.Lgs. 151/2001",
                ))
            if caso.contributivo_puro:
                v.append(Verifica(
                    "Benefici per le madri nel sistema contributivo",
                    _benefici_madri_contributive(caso.numero_figli),
                    norma="art. 1, c. 40, lett. c, L. 335/1995",
                ))

    # --- servizio militare (solo se serve) --------------------------------------------
    if (
        caso.sesso == "M"
        and caso.data_nascita.year <= ULTIMA_CLASSE_LEVA
        and caso.servizio_militare is None
    ):
        v.append(Verifica(
            "Servizio militare",
            "Chiedere se ha svolto il servizio militare o civile. Se non risulta nell'estratto conto si "
            "accredita gratuitamente con il foglio matricolare: vale per il diritto e per l'importo.",
            norma="art. 49 L. 153/1969",
            domanda=True,
        ))

    # --- sistema di calcolo -----------------------------------------------------------
    if not caso.contributivo_puro and not caso.comparto_sicurezza:
        v.append(Verifica(
            "Convenienza del sistema di calcolo",
            "Contributi anteriori al 1996: valutare l'opzione per il calcolo contributivo (meno di 18 "
            "anni al 31/12/1995, almeno 15 anni di contributi di cui 5 dopo il 1995) e, se ci sono "
            "contributi nella Gestione Separata, il computo. Solo il computo dà accesso alle pensioni "
            "contributive a 64 e 71 anni; con l'opzione restano i requisiti ordinari (msg. INPS "
            "219/2013, punti 6.1 e 7). Il calcolo contributivo di solito riduce l'importo: il "
            "confronto tra i due calcoli è nelle note di ogni prestazione.",
            norma="art. 1, c. 23, L. 335/1995; DM 282/1996",
        ))

    # --- altre gestioni: cumulo, totalizzazione, ricongiunzione -----------------------
    if caso.altre_gestioni is None and not caso.periodi:
        v.append(Verifica(
            "Contributi in altre gestioni",
            "Chiedere se ci sono contributi in altre gestioni o casse (Gestione Separata, artigiani, "
            "commercianti, dipendenti pubblici, casse professionali) o all'estero.",
            domanda=True,
        ))
    elif caso.altre_gestioni and caso.comparto_sicurezza:
        v.append(Verifica(
            "Ricongiunzione",
            f"Contributi anche in: {', '.join(caso.altre_gestioni)}. Non sono contati nelle date. Se non sono già "
            "ricongiunti, valutare la ricongiunzione nella Cassa Stato: può anticipare la pensione, ma è a pagamento.",
            norma="art. 2 L. 29/1979",
        ))
    elif caso.altre_gestioni:
        gestioni = ", ".join(caso.altre_gestioni)
        if not caso.periodi:
            testo = (
                "Per verificare il diritto in cumulo o totalizzazione, aggiungere nella sezione [[periodi]] "
                "la gestione, le date e il tipo di ogni periodo (FPLD, artigiani, commercianti e Gestione Separata)."
            )
        else:
            testo = (
                "La sezione dedicata mostra il diritto e la stima, se disponibile. Controllare "
                "che i periodi comprendano tutte le gestioni e che malattia e disoccupazione siano indicate."
            )
        v.append(Verifica(
            "Cumulo, totalizzazione, ricongiunzione",
            f"Contributi anche in: {gestioni}. Confrontare le strade per unirli: cumulo (gratuito, ogni "
            "gestione calcola la sua quota con le proprie regole), totalizzazione (gratuita, calcolo "
            "contributivo, finestre più lunghe), ricongiunzione (onerosa, un'unica gestione e un unico "
            "calcolo), computo in Gestione Separata. " + testo,
            norma="L. 228/2012; D.Lgs. 42/2006; L. 29/1979; L. 45/1990",
        ))
    elif caso.altre_gestioni is None and caso.periodi:
        v.append(Verifica(
            "Conferma delle gestioni",
            "Sono stati inseriti periodi per più gestioni ma non è indicato l'elenco completo delle altre "
            "gestioni. Confermare che i periodi includano tutta la posizione assicurativa.",
            norma="L. 228/2012; D.Lgs. 42/2006",
            domanda=True,
        ))

    # --- requisiti non raggiunti ------------------------------------------------------
    if non_maturabili:
        nomi = ", ".join(e.nome.lower() for e in non_maturabili)
        v.append(Verifica(
            "Requisiti non raggiunti",
            f"Non maturabili con i dati inseriti: {nomi}. Prima di valutare versamenti volontari o "
            "riscatti verificare periodi mancanti nell'estratto (servizio militare, maternità, lavoro "
            "all'estero, NASpI successiva all'ultimo contributo) e, per la vecchiaia, le deroghe "
            "del D.Lgs. 503/1992.",
        ))
    return v


def nota_superata_da_vecchiaia(esiti: list[EsitoPrestazione]) -> None:
    """Segnala le pensioni anticipate che decorrerebbero dopo la vecchiaia."""
    vecchiaia = next((e for e in esiti if e.codice == "vecchiaia" and e.decorrenza), None)
    if vecchiaia is None:
        return
    for e in esiti:
        if e.codice in ("anticipata", "anticipata_contributiva") and e.decorrenza:
            if e.decorrenza >= vecchiaia.decorrenza:
                e.note.append(
                    f"Decorre dopo la pensione di vecchiaia ({formatta_data(vecchiaia.decorrenza)}): "
                    "di fatto non utile."
                )

