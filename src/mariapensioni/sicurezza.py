"""Date della pensione per militari, forze di polizia e vigili del fuoco operativi (D.Lgs. 165/1997).

Per ora solo le date: l'importo ha regole proprie e non è calcolato.

Tre strade, con i requisiti in dati/sicurezza.toml:
1. soli contributi (41 anni nel 2026), finestra di 15 mesi;
2. età e 35 anni di contributi (58 anni nel 2026), finestra di 12 mesi;
3. limite di età del grado, di regola 60 anni:
   - se al limite c'è già una delle due anzianità, la pensione parte dal mese dopo il limite, oppure dalla
     fine della finestra se è successiva;
   - altrimenti si aspettano l'aumento per la speranza di vita (12 mesi nel 2026) e altri 12 di finestra.

Il servizio operativo vale di più ("aumento di un quinto" e simili), fino a cinque anni in tutto. L'estratto INPS
scrive a parte la maggiorazione e NON la comprende nel servizio utile: un anno intero resta di 360 giorni.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from .avvisi import Avvisi, elenca_anni
from .date_utils import aggiungi_mesi, formatta_data, primo_del_mese_successivo, settimane_in_anni_mesi
from .diritto import EsitoPrestazione, _requisito_contributi, decorrenza, periodo_alla_data, settimane_alla_data
from .modelli import Caso, Ipotesi
from .normativa import Durata, Normativa, Prestazione

LIMITE_ETA_ORDINARIO = 60
UN_QUINTO = 1 / 5
ANNI_DI_RICERCA = 50  # oltre non ha senso cercare
SENZA_IMPORTO = "Importo non calcolato. Per militari e polizia il programma calcola solo le date."


def _dopo(caso: Caso, d: date, valore) -> float:
    """Parte di valore(anno) maturata dopo la data d, che precede quella dell'estratto.

    Nell'anno di d si divide in proporzione ai giorni. Serve perché chi ha già i requisiti può averli raggiunti
    prima dell'estratto, e la finestra parte da quel giorno.
    """
    totale = 0.0
    for c in caso.contributi_per_anno:
        if c.gestione != caso.gestione or c.anno < d.year:
            continue
        inizio = max(date(c.anno, 1, 1), caso.primo_contributo)
        fine = min(date(c.anno, 12, 31), caso.data_riferimento)
        giorni = (fine - inizio).days + 1
        dopo = min(max((fine - d).days, 0), giorni)
        totale += valore(c) * (dopo / giorni if giorni > 0 else 0)
    return totale


def aumenti(caso: Caso, d: date, normativa: Normativa, anche_mancanti: bool = False) -> float:
    """Settimane in più alla data d, entro il massimo di cinque anni.

    anche_mancanti=True aggiunge un quinto del servizio che nell'estratto non ha la maggiorazione, compreso quello
    futuro: è l'ipotesi alternativa, da far confermare all'amministrazione.
    """
    def dell_anno(c):
        return c.aumento + (c.servizio_senza_aumento * UN_QUINTO if anche_mancanti else 0)

    totale = sum(dell_anno(c) for c in caso.contributi_per_anno if c.gestione == caso.gestione)
    if d < caso.data_riferimento:
        totale -= _dopo(caso, d, dell_anno)
    elif anche_mancanti:
        totale += settimane_alla_data(caso, 0, d) * UN_QUINTO
    return min(max(totale, 0), normativa.aumento_massimo_sicurezza.in_settimane)


def servizio_utile(caso: Caso, d: date, normativa: Normativa, anche_mancanti: bool = False) -> float:
    """Settimane utili al diritto alla data d: servizio più aumenti."""
    if d < caso.data_riferimento:
        servizio = caso.settimane_totali - _dopo(caso, d, lambda c: c.effettive + c.figurative)
    else:
        servizio = settimane_alla_data(caso, caso.settimane_totali, d)
    return servizio + aumenti(caso, d, normativa, anche_mancanti)


def maturazione(caso: Caso, prestazione: Prestazione, normativa: Normativa, anche_mancanti: bool = False) -> date | None:
    """Primo giorno con età e contributi richiesti in quel giorno. None se non si arriva mai."""
    fine_ricerca = aggiungi_mesi(caso.data_riferimento, 12 * ANNI_DI_RICERCA)
    for i, periodo in enumerate(prestazione.periodi):
        # Il primo periodo vale anche prima della sua data: chi aveva i requisiti allora li ha comunque.
        primo = caso.primo_contributo if i == 0 else periodo.dal
        ultimo = prestazione.periodi[i + 1].dal - timedelta(days=1) if i + 1 < len(prestazione.periodi) else fine_ricerca
        if periodo.eta is not None:
            primo = max(primo, aggiungi_mesi(caso.data_nascita, periodo.eta[caso.sesso].in_mesi))
        richieste = periodo.contributi[caso.sesso].in_settimane

        def bastano(d):
            # Il millesimo evita che un arrotondamento del computer sposti la data di un giorno.
            return servizio_utile(caso, d, normativa, anche_mancanti) >= richieste - 0.001

        if primo > ultimo or not bastano(ultimo):
            continue
        # I contributi non diminuiscono mai: si dimezza l'intervallo fino al primo giorno utile.
        while primo < ultimo:
            meta = primo + (ultimo - primo) // 2
            if bastano(meta):
                ultimo = meta
            else:
                primo = meta + timedelta(days=1)
        return primo
    return None


def _per_limite(prestazione: Prestazione, limite: int) -> Prestazione:
    """La tabella è scritta per il limite di 60 anni: per un grado con 63 si aggiungono 3 anni."""
    in_piu = limite - LIMITE_ETA_ORDINARIO
    return replace(prestazione, nome=f"{prestazione.nome} ({limite} anni)", periodi=tuple(
        replace(p, eta={s: Durata(d.anni + in_piu, d.mesi) for s, d in p.eta.items()}) for p in prestazione.periodi))


def _date(caso: Caso, normativa: Normativa, anche_mancanti: bool = False) -> dict[str, tuple]:
    """Per ogni strada: (maturazione, decorrenza, True se al limite di età c'era già un'anzianità)."""
    regole = normativa.prestazioni_sicurezza
    risultato = {}
    for codice in ("comparto_anzianita", "comparto_eta"):
        d = maturazione(caso, regole[codice], normativa, anche_mancanti)
        risultato[codice] = (d, decorrenza(regole[codice], d) if d else None, False)
    compie_limite = aggiungi_mesi(caso.data_nascita, 12 * caso.limite_eta)
    gia_pronte = [dec for mat, dec, _ in risultato.values() if mat and mat <= compie_limite]
    if gia_pronte:
        dec = max(primo_del_mese_successivo(compie_limite), min(gia_pronte))
        risultato["comparto_limite_eta"] = (compie_limite, dec, True)
    else:
        regola = _per_limite(regole["comparto_limite_eta"], caso.limite_eta)
        d = maturazione(caso, regola, normativa, anche_mancanti)
        risultato["comparto_limite_eta"] = (d, decorrenza(regola, d) if d else None, False)
    return risultato


def esiti_sicurezza(caso: Caso, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi) -> list[EsitoPrestazione]:
    registrate = _date(caso, normativa)
    con_mancanti = _date(caso, normativa, anche_mancanti=True)
    mancanti = sorted({c.anno for c in caso.contributi_per_anno
                       if c.gestione == caso.gestione and c.servizio_senza_aumento > 0})
    prima_possibile = primo_del_mese_successivo(ipotesi.data_elaborazione)
    esiti = []
    for codice, (mat, dec, al_limite) in registrate.items():
        prestazione = normativa.prestazioni_sicurezza[codice]
        if codice == "comparto_limite_eta":
            prestazione = _per_limite(prestazione, caso.limite_eta)
        periodo = periodo_alla_data(prestazione, mat or caso.data_riferimento)
        esito = EsitoPrestazione(
            codice=codice, nome=prestazione.nome, norma=prestazione.norma, applicabile=True, esito="non maturabile",
            fonte_requisiti=periodo.fonte, note=[SENZA_IMPORTO, *prestazione.note],
            settimane_utili=servizio_utile(caso, caso.data_riferimento, normativa),
            requisito_eta=str(periodo.eta[caso.sesso]) if periodo.eta else "qualsiasi",
        )
        esito.requisito_contributi, esito.requisito_settimane = _requisito_contributi(periodo, caso)
        if al_limite:
            esito.requisito_eta = f"{caso.limite_eta} anni"
            esito.fonte_requisiti = "limite di età del grado, con un'anzianità già maturata"
            esito.requisito_contributi, esito.requisito_settimane = "un'anzianità già maturata", None
            esito.note.append("Al limite di età una delle due anzianità c'è già: la pensione parte dal mese dopo, "
                              "o dalla fine della finestra se è successiva.")
        elif codice == "comparto_limite_eta":
            esito.note.append("Al limite di età manca ancora un'anzianità: si aggiungono l'aumento per la speranza di "
                              "vita e 12 mesi di finestra. In attesa si può chiedere di restare in servizio.")
            if caso.contributivo_puro:
                esito.note.append("Primo contributo dopo il 1995: verificare l'importo minimo richiesto per la vecchiaia.")
        if codice == "comparto_limite_eta" and caso.limite_eta == LIMITE_ETA_ORDINARIO:
            esito.note.append("Per alcuni gradi il limite supera i 60 anni: controllare e, se serve, cambiarlo.")
        if mat is None:
            esito.note.append("Contributi insufficienti con le ipotesi indicate.")
        else:
            esito.esito = "già maturato" if mat <= caso.data_riferimento else "maturabile"
            esito.data_maturazione, esito.decorrenza = mat, max(dec, prima_possibile)
            if dec < prima_possibile:
                esito.note.append("Finestra già conclusa: decorrenza dal mese successivo alla verifica.")
            if not al_limite and mat >= normativa.incremento_sicurezza_in_attesa:
                esito.note.append("Dal 2028 la legge prevede un altro mese di attesa, due dal 2029 e tre dal 2030 (art. 1, "
                                  "c. 180, L. 199/2025). Le tabelle INPS non lo comprendono, in attesa di un decreto.")
        altra = con_mancanti[codice][1]
        if altra:
            altra = max(altra, prima_possibile)
            if esito.decorrenza is None or altra < esito.decorrenza:
                # Solo la decorrenza, che è sempre il primo del mese: nella vista anonima non rivela la nascita.
                esito.note.append(
                    f"Decorrenza dal {formatta_data(altra)} se l'aumento di un quinto spetta anche per il servizio senza "
                    f"maggiorazione nell'estratto{f' ({elenca_anni(set(mancanti))})' if mancanti else ''} e per quello futuro. "
                    "Chiedere all'amministrazione di completare la posizione.")
        esiti.append(esito)

    registrati = sum(c.aumento for c in caso.contributi_per_anno if c.gestione == caso.gestione)
    contati = aumenti(caso, caso.data_riferimento, normativa)
    avvisi.aggiungi("Militari, polizia e vigili del fuoco operativi: calcolate le date, non l'importo. Ausiliaria, "
                    "pensione privilegiata, inidoneità e TFS non sono compresi.")
    avvisi.aggiungi(f"Aumenti di servizio registrati nell'estratto: {settimane_in_anni_mesi(registrati)}. Contati: "
                    f"{settimane_in_anni_mesi(contati)}, al massimo cinque anni (art. 5 D.Lgs. 165/1997)."
                    if registrati else "Nessun aumento di servizio registrato: controllare se spetta un quinto o altro.")
    if any(e.data_maturazione and e.data_maturazione > normativa.requisiti_definiti_fino_al for e in esiti):
        avvisi.aggiungi(f"Requisiti successivi al {formatta_data(normativa.requisiti_definiti_fino_al)} non ancora "
                        "stabiliti: applicati gli ultimi disponibili.")
    return esiti
