"""Verifica del diritto: quando si maturano i requisiti, quando decorre la pensione, con quale importo.

Come ragiona questo file, in breve:

1. Per ogni prestazione (vecchiaia, anticipata, ...) le tabelle in `dati/requisiti.toml`
   danno i requisiti per periodo: ad esempio la vecchiaia chiede 67 anni nel 2026,
   67 anni e 1 mese nel 2027, 67 anni e 3 mesi dal 2028.
2. Si cerca la prima data in cui l'assistito ha sia l'età sia i contributi richiesti
   dal periodo in vigore a quella data (data di MATURAZIONE).
3. Si aggiunge l'eventuale finestra (es. 3 mesi per l'anticipata) e si passa al primo
   giorno del mese successivo: è la DECORRENZA.
4. Se il calcolo è contributivo si calcola l'importo alla decorrenza. Alcune prestazioni
   chiedono un importo minimo (es. 3 volte l'assegno sociale): se non c'è, si prova
   mese per mese più avanti, finché l'importo basta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from .avvisi import Avvisi
from .contributivo import CalcoloContributivo, calcola_contributivo
from .date_utils import aggiungi_mesi, formatta_data, formatta_euro, primo_del_mese_successivo
from .minimo import integrazione_annua
from .modelli import Caso, Ipotesi
from .normativa import Durata, Normativa, Periodo, Prestazione
from .opzione import avvertenze_opzione, motivo_opzione_non_calcolabile, requisito_opzione_mancante
from .retributivo import Quota, calcola_quote, riduzione_legge_213

GIORNI_ANNO = 365.25
# Se l'importo minimo non si raggiunge entro 10 anni dalla prima maturazione, ci si ferma.
MESI_RICERCA_SOGLIA = 120


@dataclass
class EsitoPrestazione:
    """Risultato per una prestazione: è ciò che finisce nel resoconto."""

    codice: str
    nome: str
    norma: str
    applicabile: bool
    esito: str  # "maturabile", "già maturato", "non maturabile", "non applicabile"
    requisito_eta: str | None = None
    requisito_contributi: str | None = None
    requisito_settimane: int | None = None  # lo stesso requisito in settimane (per i grafici)
    settimane_utili: float | None = None  # settimane possedute che contano per questa pensione
    fonte_requisiti: str | None = None
    data_maturazione: date | None = None
    decorrenza: date | None = None
    importo_mensile: float | None = None  # lordo, per 13 mensilità
    soglia_importo: float | None = None  # importo minimo richiesto, se previsto
    calcolo: CalcoloContributivo | None = None  # quota contributiva (o tutta la pensione)
    quote_retributive: list[Quota] | None = None  # quote A e B, solo sistema misto/retributivo
    importo_opzione: float | None = None  # mensile con l'opzione contributiva, per confronto
    importo_integrato: float | None = None  # con l'integrazione al minimo, se spetta per i redditi
    note: list[str] = field(default_factory=list)


# =========================================================================================
# CONTRIBUTI
# =========================================================================================


def settimane_utili(caso: Caso, criterio: str) -> float:
    """Settimane alla data dell'estratto, contate come chiede la prestazione.

    - "totali": tutte le settimane (vecchiaia);
    - "effettivi": senza alcuna figurativa (prestazioni contributive);
    - "esclusa_disoccupazione": senza NASpI/ASpI (oggi non usato da nessuna prestazione:
      l'anticipata conta anche la NASpI, che resta fuori solo dai 35 anni effettivi);
    - "esclusa_disoccupazione_malattia": senza alcuna disoccupazione né malattia
      (i 35 anni di contribuzione effettiva dell'anticipata).
    """
    # Con il computo si aggiungono le settimane della Gestione Separata (vedi modelli.py).
    totali = caso.settimane_complessive
    if criterio == "totali":
        return totali
    if criterio == "effettivi":
        return totali - caso.settimane_figurative
    if criterio == "esclusa_disoccupazione":
        return totali - caso.settimane_figurative_disoccupazione
    if criterio == "esclusa_disoccupazione_malattia":
        return (
            totali
            - caso.settimane_figurative_disoccupazione
            - caso.settimane_figurative_altra_disoccupazione
            - caso.settimane_figurative_malattia
        )
    raise ValueError(f"Criterio di contribuzione sconosciuto: {criterio}")


def settimane_alla_data(caso: Caso, settimane_iniziali: float, d: date) -> float:
    """Settimane alla data d, se l'assistito continua a lavorare dopo l'estratto.

    Esempio: 1.000 settimane al 30/11/2026, 52 l'anno: al 30/11/2027 sono circa 1.052.
    Dopo la data di cessazione non se ne aggiungono più.
    """
    fine = d if caso.data_cessazione is None else min(d, caso.data_cessazione)
    giorni_lavorati = max(0, (fine - caso.data_riferimento).days)
    return settimane_iniziali + giorni_lavorati / GIORNI_ANNO * caso.settimane_annue_future


def data_raggiungimento(caso: Caso, settimane_iniziali: float, richieste: float) -> date | None:
    """Data in cui si arriva alle settimane richieste, continuando a lavorare.

    Restituisce la data dell'estratto se le settimane ci sono già,
    None se non si arriva prima della cessazione.
    """
    if settimane_iniziali >= richieste:
        return caso.data_riferimento
    if caso.settimane_annue_future <= 0:
        return None
    mancanti = richieste - settimane_iniziali
    giorni = math.ceil(mancanti / caso.settimane_annue_future * GIORNI_ANNO)
    d = caso.data_riferimento + timedelta(days=giorni)
    if caso.data_cessazione is not None and d > caso.data_cessazione:
        return None
    return d


# =========================================================================================
# MATURAZIONE E DECORRENZA
# =========================================================================================


def maturazione_con_periodo(caso: Caso, prestazione: Prestazione, periodo: Periodo) -> date | None:
    """Data in cui si avrebbero età e contributi richiesti da UN periodo di requisiti.

    È la più lontana tra: data in cui si compie l'età, data in cui si raggiungono i contributi
    (e, per l'anticipata, data in cui si raggiungono i 35 anni senza malattia e NASpI).
    """
    date_requisiti = []

    if periodo.eta is not None:
        eta_mesi = periodo.eta[caso.sesso].in_mesi
        date_requisiti.append(aggiungi_mesi(caso.data_nascita, eta_mesi))

    iniziali = settimane_utili(caso, prestazione.contributi_considerati)
    richieste = periodo.contributi[caso.sesso].in_settimane
    data_contributi = data_raggiungimento(caso, iniziali, richieste)
    if data_contributi is None:
        return None
    date_requisiti.append(data_contributi)

    if prestazione.contributi_effettivi_minimi is not None:
        iniziali_35 = settimane_utili(caso, "esclusa_disoccupazione_malattia")
        richieste_35 = prestazione.contributi_effettivi_minimi.in_settimane
        data_35 = data_raggiungimento(caso, iniziali_35, richieste_35)
        if data_35 is None:
            return None
        date_requisiti.append(data_35)

    return max(date_requisiti)


def maturazione(caso: Caso, prestazione: Prestazione) -> tuple[date | None, Periodo]:
    """Prima data in cui si hanno i requisiti IN VIGORE A QUELLA DATA.

    Esempio con la vecchiaia, nata il 15/01/1960: con le regole 2026 (67 anni) maturerebbe il
    15/01/2027, ma nel 2027 servono 67 anni e 1 mese, quindi matura il 15/02/2027.
    Per questo si provano i periodi in ordine e si accetta il primo in cui la data cade
    dentro il periodo stesso.
    """
    periodi = prestazione.periodi
    for i, periodo in enumerate(periodi):
        d = maturazione_con_periodo(caso, prestazione, periodo)
        if d is None:
            return None, periodo  # contributi mai raggiunti: i periodi dopo chiedono di più
        inizio_periodo_dopo = periodi[i + 1].dal if i + 1 < len(periodi) else None
        if inizio_periodo_dopo is None or d < inizio_periodo_dopo:
            return d, periodo
    return None, periodi[-1]


def nota_senza_35_anni(
    caso: Caso, prestazione: Prestazione, data_mat: date | None, ipotesi: Ipotesi
) -> str | None:
    """Data dell'anticipata senza il vincolo dei 35 anni di contribuzione effettiva.

    Il vincolo è un orientamento INPS contestato dalla Cassazione (24916/2024): se è lui a
    spostare la data, o a rendere la pensione non maturabile, si mostra anche l'alternativa.
    """
    if prestazione.contributi_effettivi_minimi is None:
        return None
    senza_35, _ = maturazione(caso, replace(prestazione, contributi_effettivi_minimi=None))
    if senza_35 is None or (data_mat is not None and senza_35 >= data_mat):
        return None
    dec = max(decorrenza(prestazione, senza_35), primo_del_mese_successivo(ipotesi.data_elaborazione))
    return (
        f"Senza il vincolo dei 35 anni effettivi (Cass. 24916/2024) i requisiti si raggiungono "
        f"il {formatta_data(senza_35)}, decorrenza {formatta_data(dec)}: "
        "probabile contestazione INPS, da valutare anche in sede giudiziale."
    )


def periodo_alla_data(prestazione: Prestazione, d: date) -> Periodo:
    """Periodo di requisiti in vigore alla data d."""
    in_vigore = [p for p in prestazione.periodi if p.dal <= d]
    return in_vigore[-1] if in_vigore else prestazione.periodi[0]


def ha_i_requisiti(caso: Caso, prestazione: Prestazione, periodo: Periodo, d: date) -> bool:
    """True se alla data d l'assistito ha età e contributi del periodo."""
    if periodo.eta is not None:
        compie_eta = aggiungi_mesi(caso.data_nascita, periodo.eta[caso.sesso].in_mesi)
        if compie_eta > d:
            return False
    iniziali = settimane_utili(caso, prestazione.contributi_considerati)
    return settimane_alla_data(caso, iniziali, d) >= periodo.contributi[caso.sesso].in_settimane


def decorrenza(prestazione: Prestazione, data_maturazione: date) -> date:
    """Primo giorno del mese successivo alla maturazione, dopo l'eventuale finestra.

    Esempio con finestra di 3 mesi: maturazione 30/04/2027, finestra fino al 30/07/2027,
    decorrenza 01/08/2027. Senza finestra: maturazione 20/07/2029, decorrenza 01/08/2029.
    """
    fine_finestra = aggiungi_mesi(data_maturazione, prestazione.finestra_mesi)
    return primo_del_mese_successivo(fine_finestra)


# =========================================================================================
# IMPORTO NEL SISTEMA MISTO
# =========================================================================================


def importo_misto(
    caso: Caso, data_dec: date, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi
) -> tuple[float | None, CalcoloContributivo, list[Quota] | None]:
    """Pensione mensile = (quota A + quota B) / 13 + quota C mensile.

    La quota C (contributiva) parte dal 1996, o dal 2012 per chi aveva 18 anni al 1995.
    Restituisce None come importo se le quote A e B non si possono calcolare.
    """
    dal_anno = 2012 if caso.sistema == "retributivo" else 1996
    quota_c = calcola_contributivo(caso, data_dec, normativa, ipotesi, avvisi, dal_anno=dal_anno)
    quote = calcola_quote(caso, data_dec, normativa, ipotesi, avvisi)
    if quote is None:
        return None, quota_c, None
    annuo_retributivo = sum(q.importo_annuo for q in quote)
    return annuo_retributivo / 13 + quota_c.importo_mensile, quota_c, quote


def importo_con_opzione(
    caso: Caso, data_dec: date, normativa: Normativa, ipotesi: Ipotesi
) -> float:
    """Importo mensile se si opta per il calcolo tutto contributivo (art. 1 c. 23 L. 335/1995).

    Si rifà il calcolo su una copia del caso: l'originale non cambia.
    """
    copia = replace(caso, opzione_contributiva=True)
    return calcola_contributivo(copia, data_dec, normativa, ipotesi, Avvisi()).importo_mensile


def _durata_da_mesi(mesi: int) -> Durata:
    return Durata(anni=mesi // 12, mesi=mesi % 12)


def _requisito_contributi(periodo: Periodo, caso: Caso) -> tuple[str, int]:
    """Requisito contributivo in parole ("20 anni") e in settimane (1040)."""
    durata = periodo.contributi[caso.sesso]
    return str(durata), durata.in_settimane


def con_integrazione(importo: float, minimo: float, ipotesi: Ipotesi) -> tuple[float | None, str]:
    """Importo mensile integrato e nota, per una pensione sotto il minimo. None se con quei redditi non spetta.

    Senza redditi indicati restituisce il minimo: è il massimo possibile, e la nota lo dice.
    """
    if ipotesi.redditi is None:
        return minimo, nota_integrazione_minimo(importo, minimo)
    in_piu = integrazione_annua(importo * 13, minimo * 13, ipotesi.redditi) / 13
    return (importo + in_piu if in_piu > 0 else None), nota_integrazione_calcolata(in_piu, importo, minimo)


def nota_integrazione_calcolata(in_piu: float, importo: float, minimo: float) -> str:
    """La cifra dei redditi non si scrive: la nota finisce anche nei risultati anonimi."""
    if in_piu <= 0:
        return "Con i redditi indicati l'integrazione al minimo non spetta."
    misura = "intera" if math.isclose(importo + in_piu, minimo) else "ridotta"
    return (
        f"Con i redditi indicati spetta un'integrazione al minimo {misura}: {formatta_euro(in_piu)} al mese in più "
        "(art. 6 D.L. 463/1983). I redditi si controllano ogni anno: se aumentano, può ridursi o cessare."
    )


def nota_integrazione_minimo(importo: float, minimo: float) -> str:
    """Nota sull'integrazione al trattamento minimo (art. 6 L. 638/1983).

    Spetta solo a chi ha contributi prima del 1996 e dipende dai redditi dell'anno,
    se non sono indicati: per questo è una nota. Con i redditi il conto è in minimo.py.
    """
    return (
        f"Importo inferiore al trattamento minimo ({formatta_euro(minimo)}): l'integrazione fino a "
        f"{formatta_euro(minimo)} spetta per intero con redditi personali fino al minimo annuo "
        f"(coniugali fino a 3 volte), in parte fino a 2 volte (coniugali fino a 4). Verificare i redditi."
    )


# =========================================================================================
# BENEFICI PER LE MADRI (art. 1, c. 40, L. 335/1995)
# =========================================================================================


def note_benefici_madri(
    caso: Caso,
    prestazione: Prestazione,
    periodo: Periodo,
    esito: EsitoPrestazione,
    normativa: Normativa,
    ipotesi: Ipotesi,
) -> list[str]:
    """Le due alternative per le madri con calcolo contributivo, già calcolate.

    1. Anticipo dell'età di 4 mesi per figlio, al massimo 12 (solo pensione di vecchiaia).
    2. Coefficiente di trasformazione dell'età superiore: +1 anno con 1 o 2 figli, +2 con 3 o più.
    Si sceglie l'una o l'altra: il programma le mostra entrambe con date e importi.
    """
    figli = caso.numero_figli or 0
    if caso.sesso != "F" or figli == 0 or not caso.calcolo_contributivo or esito.calcolo is None:
        return []
    note = []

    # Alternativa 2: coefficiente di un'età superiore, stessa decorrenza.
    anni_in_piu = 1 if figli <= 2 else 2
    con_coeff = calcola_contributivo(
        caso, esito.decorrenza, normativa, ipotesi, Avvisi(), mesi_eta_in_piu=12 * anni_in_piu
    )
    vantaggio = con_coeff.importo_mensile - esito.calcolo.importo_mensile
    if vantaggio < 0.01:
        # Oltre i 71 anni il coefficiente non cresce più: il beneficio non dà nulla.
        return []
    note.append(
        f"Beneficio madri, coefficiente dell'età +{anni_in_piu} ann{'o' if anni_in_piu == 1 else 'i'}: "
        f"{formatta_euro(con_coeff.importo_mensile)} al mese dal {formatta_data(esito.decorrenza)} "
        f"(+{formatta_euro(vantaggio)})."
    )

    # Alternativa 1: anticipo dell'età, solo per la vecchiaia. Si rifà la ricerca della
    # maturazione con tutte le età ridotte, così vale il requisito dell'anno giusto
    # (es. un anticipo che porta dal 2028 al 2027 usa i 67 anni e 1 mese del 2027).
    if prestazione.codice == "vecchiaia" and periodo.eta is not None:
        mesi_anticipo = min(4 * figli, 12)
        periodi_ridotti = tuple(
            replace(p, eta={s: _durata_da_mesi(d.in_mesi - mesi_anticipo) for s, d in p.eta.items()})
            if p.eta else p
            for p in prestazione.periodi
        )
        data_mat, _ = maturazione(caso, replace(prestazione, periodi=periodi_ridotti))
        if data_mat is not None:
            data_dec = max(decorrenza(prestazione, data_mat), primo_del_mese_successivo(ipotesi.data_elaborazione))
            if data_dec < esito.decorrenza:
                anticipata = calcola_contributivo(caso, data_dec, normativa, ipotesi, Avvisi())
                note.append(
                    f"Beneficio madri, anticipo dell'età di {mesi_anticipo} mesi: decorrenza "
                    f"{formatta_data(data_dec)}, {formatta_euro(anticipata.importo_mensile)} al mese "
                    "(verificare che l'importo raggiunga l'assegno sociale)."
                )
    note.append("Le due agevolazioni per le madri sono alternative: scegliere la più conveniente.")
    return note


# =========================================================================================
# IMPORTO MINIMO
# =========================================================================================


def moltiplicatore_soglia(caso: Caso, periodo: Periodo) -> float | None:
    """Quante volte l'assegno sociale deve valere la pensione (None = nessun minimo).

    Anticipata contributiva: 3 volte, 2,8 per le madri con un figlio, 2,6 con due o più.
    Vecchiaia con primo contributo dopo il 1995: almeno 1 volta.
    """
    figli = caso.numero_figli or 0
    if periodo.soglia_assegno_sociale is not None:
        if caso.sesso == "F" and figli >= 2 and periodo.soglia_madri_2_figli is not None:
            return periodo.soglia_madri_2_figli
        if caso.sesso == "F" and figli == 1 and periodo.soglia_madri_1_figlio is not None:
            return periodo.soglia_madri_1_figlio
        return periodo.soglia_assegno_sociale
    if periodo.soglia_assegno_sociale_contributivi_puri is not None and caso.regole_contributivi_puri:
        return periodo.soglia_assegno_sociale_contributivi_puri
    return None


# =========================================================================================
# VERIFICA DI UNA PRESTAZIONE
# =========================================================================================


def _note_per_tipo(prestazione: Prestazione, tipo: str) -> list[str]:
    """Note che valgono solo per dipendenti o solo per autonomi (es. la cessazione del lavoro)."""
    if tipo == "dipendenti":
        return list(prestazione.note_dipendenti)
    if tipo == "autonomi":
        return list(prestazione.note_autonomi)
    return []


def verifica_prestazione(
    caso: Caso, prestazione: Prestazione, normativa: Normativa, ipotesi: Ipotesi, avvisi: Avvisi
) -> EsitoPrestazione:
    esito = EsitoPrestazione(
        codice=prestazione.codice,
        nome=prestazione.nome,
        norma=prestazione.norma,
        applicabile=True,
        esito="",
        # note generali e, per la vecchiaia, quella su dipendenti o autonomi
        note=list(prestazione.note) + _note_per_tipo(prestazione, normativa.tipo_gestione(caso.gestione)),
        # settimane che contano per QUESTA pensione (es. le contributive senza figurativi)
        settimane_utili=settimane_utili(caso, prestazione.contributi_considerati),
    )

    # Le prestazioni "contributive" sono solo per chi ha iniziato a versare dopo il 1995.
    if prestazione.solo_contributivi_puri and not caso.regole_contributivi_puri:
        esito.applicabile = False
        esito.esito = "non applicabile"
        # Msg. INPS 219/2013: con l'opzione contributiva (punto 6.1) valgono i requisiti di chi
        # ha contributi al 1995, cioè vecchiaia e anticipata ordinarie; con il computo nella
        # Gestione Separata (punto 7) invece si accede anche a queste pensioni.
        esito.note = [
            "Riservata a chi ha il primo contributo dopo il 31/12/1995. Accessibile anche con il "
            "computo nella Gestione Separata (msg. INPS 219/2013, punto 7), non con l'opzione "
            "contributiva, che lascia i requisiti di vecchiaia e anticipata ordinarie (punto 6.1)."
        ]
        return esito

    pubblica = normativa.tipo_gestione(caso.gestione) == "pubblici"  # CPDEL, CPS, CPI, CPUG, CTPS
    legge_213 = normativa.vale_legge_213(caso.gestione)  # come sopra, ma non lo Stato (CTPS)

    # --- 1. Data di maturazione ---------------------------------------------------------
    data_mat, periodo = maturazione(caso, prestazione)
    nota_35 = nota_senza_35_anni(caso, prestazione, data_mat, ipotesi)
    if data_mat is None:
        esito.esito = "non maturabile"
        esito.requisito_eta = str(periodo.eta[caso.sesso]) if periodo.eta else "qualsiasi"
        esito.requisito_contributi, esito.requisito_settimane = _requisito_contributi(periodo, caso)
        esito.fonte_requisiti = periodo.fonte
        if caso.data_cessazione is not None:
            esito.note.append(
                f"Contributi insufficienti alla cessazione del {formatta_data(caso.data_cessazione)}."
            )
        else:
            esito.note.append("Contributi insufficienti con le ipotesi indicate.")
        if nota_35:
            esito.note.append(nota_35)
        return esito
    gia_maturato = data_mat <= caso.data_riferimento
    if nota_35:
        esito.note.append(nota_35)

    # --- 2. Decorrenza ------------------------------------------------------------------
    # Casse pubbliche, anticipata ordinaria: i mesi di finestra dipendono dall'anno di maturazione
    # e si leggono nella tabella dati/pubblici.toml (L. 213/2023, art. 1, c. 162-163).
    if legge_213 and prestazione.codice == "anticipata":
        prestazione = replace(prestazione, finestra_mesi=normativa.finestra_anticipata(data_mat.year))
        esito.note.append(f"Finestra di {prestazione.finestra_mesi} mesi per la maturazione nel {data_mat.year}.")
    data_dec = decorrenza(prestazione, data_mat)
    # Se i requisiti ci sono già, la pensione non può decorrere prima della domanda.
    prima_decorrenza_possibile = primo_del_mese_successivo(ipotesi.data_elaborazione)
    if data_dec < prima_decorrenza_possibile:
        data_dec = prima_decorrenza_possibile
        esito.note.append("Requisiti già maturati: decorrenza dal mese successivo alla domanda.")

    # --- 3. Importo ----------------------------------------------------------------------
    # Gli avvisi di ogni tentativo si tengono da parte: nel resoconto va solo quello finale.
    avvisi_calcolo = Avvisi()
    calcolo = None
    quote = None
    importo_retributivo = None  # importo totale nel sistema misto/retributivo
    # Un estratto pubblico incompleto non equivale a una carriera con stipendio zero.
    # La verifica resta valida anche se il caso è passato attraverso il TOML.
    if pubblica:
        anni = {c.anno for c in caso.contributi_per_anno if c.gestione == caso.gestione}
        pagati = {r.anno for r in caso.retribuzioni if r.imponibile > 0 and r.settimane > 0
                  and r.gestione in (None, caso.gestione)}
        if not pagati or anni - pagati:
            esito.requisito_eta = str(periodo.eta[caso.sesso]) if periodo.eta else "qualsiasi"
            esito.requisito_contributi, esito.requisito_settimane = _requisito_contributi(periodo, caso)
            esito.fonte_requisiti = periodo.fonte
            esito.note.append("Importo non calcolato. Completare retribuzioni e servizio utile alla misura.")
            if caso.regole_contributivi_puri and moltiplicatore_soglia(caso, periodo) is not None:
                esito.esito = "da verificare"
                esito.note.append("Soglia di importo non verificabile.")
            else:
                esito.esito = "già maturato" if gia_maturato else "maturabile"
                esito.data_maturazione = data_mat
                esito.decorrenza = data_dec
            return esito
    if caso.regole_contributivi_puri:
        calcolo = calcola_contributivo(caso, data_dec, normativa, ipotesi, avvisi_calcolo)
    else:
        importo_retributivo, calcolo, quote = importo_misto(caso, data_dec, normativa, ipotesi, avvisi_calcolo)
        # Casse pubbliche, pensione anticipata: confronto con le aliquote della L. 213/2023 e riduzione.
        if legge_213 and quote is not None and prestazione.codice == "anticipata":
            riduzione = riduzione_legge_213(caso, quote, data_mat <= date(2023, 12, 31), esito.note)
            importo_retributivo -= riduzione / 13

    # --- 4. Importo minimo: se non basta, si sposta la maturazione mese per mese ----------
    # (le soglie riguardano solo chi ha iniziato dopo il 1995: per il misto non si applicano)
    moltiplicatore = moltiplicatore_soglia(caso, periodo)
    if moltiplicatore is not None and caso.regole_contributivi_puri:
        if moltiplicatore == 1:
            esito.note.append("Importo minimo richiesto: pari all'assegno sociale.")
        else:
            volte = f"{moltiplicatore:g}".replace(".", ",")
            esito.note.append(f"Importo minimo richiesto: {volte} volte l'assegno sociale.")
        soglia = moltiplicatore * normativa.assegno_sociale(data_dec.year, avvisi_calcolo)
        importo_iniziale, soglia_iniziale, data_iniziale = calcolo.importo_mensile, soglia, data_mat
        mesi = 0
        while calcolo.importo_mensile < soglia and mesi < MESI_RICERCA_SOGLIA:
            mesi += 1
            data_prova = aggiungi_mesi(data_iniziale, mesi)
            periodo_prova = periodo_alla_data(prestazione, data_prova)
            if not ha_i_requisiti(caso, prestazione, periodo_prova, data_prova):
                continue
            avvisi_calcolo = Avvisi()
            data_mat, periodo = data_prova, periodo_prova
            data_dec = decorrenza(prestazione, data_mat)
            calcolo = calcola_contributivo(caso, data_dec, normativa, ipotesi, avvisi_calcolo)
            soglia = (moltiplicatore_soglia(caso, periodo) or moltiplicatore) * normativa.assegno_sociale(
                data_dec.year, avvisi_calcolo
            )
        esito.soglia_importo = soglia

        if calcolo.importo_mensile < soglia:
            avvisi.unisci(avvisi_calcolo)
            esito.esito = "non maturabile"
            esito.requisito_eta = str(periodo.eta[caso.sesso]) if periodo.eta else "qualsiasi"
            esito.requisito_contributi, esito.requisito_settimane = _requisito_contributi(periodo, caso)
            esito.fonte_requisiti = periodo.fonte
            esito.note.append(
                f"Importo stimato ({formatta_euro(calcolo.importo_mensile)}) inferiore alla soglia "
                f"di {formatta_euro(soglia)} anche nei dieci anni successivi."
            )
            return esito
        if mesi > 0:
            gia_maturato = False
            esito.note.append(
                f"Alla prima maturazione ({formatta_data(data_iniziale)}) l'importo di "
                f"{formatta_euro(importo_iniziale)} era inferiore alla soglia di "
                f"{formatta_euro(soglia_iniziale)}: la maturazione slitta."
            )
    avvisi.unisci(avvisi_calcolo)

    if data_mat > normativa.requisiti_definiti_fino_al:
        avvisi.aggiungi(
            f"Requisiti successivi al {formatta_data(normativa.requisiti_definiti_fino_al)} non ancora stabiliti: "
            "applicati gli ultimi disponibili; i futuri adeguamenti alla speranza di vita possono spostare le date."
        )

    # --- 5. Risultato -------------------------------------------------------------------
    esito.requisito_eta = str(periodo.eta[caso.sesso]) if periodo.eta else "qualsiasi"
    esito.requisito_contributi, esito.requisito_settimane = _requisito_contributi(periodo, caso)
    esito.fonte_requisiti = periodo.fonte
    esito.esito = "già maturato" if gia_maturato else "maturabile"
    esito.data_maturazione = data_mat
    esito.decorrenza = data_dec
    esito.calcolo = calcolo
    if caso.regole_contributivi_puri:
        esito.importo_mensile = calcolo.importo_mensile
        esito.note.extend(note_benefici_madri(caso, prestazione, periodo, esito, normativa, ipotesi))
    else:
        esito.quote_retributive = quote
        esito.importo_mensile = importo_retributivo
        # Confronto con l'opzione contributiva: possibile solo con meno di 18 anni al 1995,
        # almeno 15 anni in tutto e almeno 5 dopo il 1995 (contati fino al giorno prima della pensione).
        confronto = caso.sistema == "misto" and importo_retributivo is not None
        settimane = settimane_alla_data(caso, caso.settimane_totali, data_dec - timedelta(days=1))
        mancante = requisito_opzione_mancante(caso, settimane)
        motivo = motivo_opzione_non_calcolabile(caso)
        if pubblica:
            motivo = "calcolo non disponibile per le casse pubbliche, da verificare"
        if confronto and mancante:
            esito.note.append(f"Opzione contributiva non possibile: {mancante}.")
        elif confronto and motivo:
            esito.note.append(f"Importo con l'opzione contributiva non calcolato: {motivo}.")
        elif confronto:
            opzione = importo_con_opzione(caso, data_dec, normativa, ipotesi)
            esito.importo_opzione = opzione
            differenza = opzione - importo_retributivo
            esito.note.append(
                f"Con l'opzione contributiva: {formatta_euro(opzione)} al mese "
                f"({formatta_euro(abs(differenza))} {'in più' if differenza > 0 else 'in meno'}). "
                "Contributi prima del 1996 calcolati come da circ. INPS 181/2001. Prima di scegliere "
                "chiedere il conteggio all'INPS."
            )
            esito.note.extend(avvertenze_opzione(caso, normativa))
        # Integrazione al minimo: solo per chi ha contributi prima del 1996 (non calcolata per le casse pubbliche).
        if importo_retributivo is not None and not pubblica:
            minimo = normativa.trattamento_minimo(data_dec.year, avvisi)
            if importo_retributivo < minimo:
                esito.importo_integrato, nota = con_integrazione(importo_retributivo, minimo, ipotesi)
                esito.note.append(nota)
    return esito
