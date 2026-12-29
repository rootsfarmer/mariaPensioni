"""Confronto tra due pensioni nel tempo e messaggio per l'assistito. Non ricalcola nulla."""
from __future__ import annotations

from datetime import date
from math import ceil

from .date_utils import aggiungi_mesi, eta_in_mesi, formatta_data, formatta_euro, formatta_mesi
from .netto import Residenza, calcola_netto
from .opzioni import Alternativa

VALORE_STIMA = "Questa stima non ha valore legale."


def mese_del_pareggio(prima: Alternativa, dopo: Alternativa) -> date | None:
    """Quando chi aspetta la pensione più alta recupera le rate che non ha preso.

    Esempio: 1.000 € al mese da gennaio 2027 oppure 1.100 € da gennaio 2028. Chi aspetta rinuncia
    a 13.000 € e poi riceve 1.300 € in più all'anno: li recupera in 10 anni, a gennaio 2038.
    Importi lordi e fermi: niente perequazione, tasse o contributi versati nell'attesa.
    None: manca un importo, oppure la seconda pensione non è più alta e non recupera mai.
    """
    if prima.mensile is None or dopo.mensile is None or prima.decorrenza > dopo.decorrenza:
        return None
    annuo_prima, annuo_dopo = prima.lordo_annuo(prima.mensile), dopo.lordo_annuo(dopo.mensile)
    if annuo_dopo <= annuo_prima:
        return None
    attesa = (dopo.decorrenza.year - prima.decorrenza.year) * 12 + dopo.decorrenza.month - prima.decorrenza.month
    mesi = ceil(round(attesa * annuo_prima / (annuo_dopo - annuo_prima), 6))
    try:
        return aggiungi_mesi(dopo.decorrenza, mesi)
    except (ValueError, OverflowError):  # differenza di pochi centesimi: oltre l'anno 9999
        return None


def spiega_confronto(a: Alternativa, b: Alternativa, nascita: date) -> str:
    """Il confronto in parole semplici, qualunque sia l'ordine in cui si scelgono le due pensioni."""
    prima, dopo = sorted((a, b), key=lambda v: v.decorrenza)
    if prima.mensile is None or dopo.mensile is None:
        return "Il confronto richiede due pensioni con un importo calcolato."
    differenza = dopo.mensile - prima.mensile
    if prima.decorrenza == dopo.decorrenza:
        alta = dopo if differenza > 0 else prima
        return (f"Stessa decorrenza. Differenza di {formatta_euro(abs(differenza))} lordi al mese"
                + (f" a favore di «{alta.nome}»." if differenza else "."))
    attesa = eta_in_mesi(prima.decorrenza, dopo.decorrenza)
    testo = (f"«{dopo.nome}» parte {formatta_mesi(attesa)} dopo «{prima.nome}». "
             f"Nell'attesa non si ricevono circa {formatta_euro(prima.lordo_annuo(prima.mensile) / 12 * attesa)} lordi. ")
    pareggio = mese_del_pareggio(prima, dopo)
    if differenza <= 0:
        testo += "Non dà un importo mensile più alto: l'attesa non si recupera."
    elif pareggio is None:
        testo += "La differenza è troppo piccola per recuperare l'attesa."
    else:
        testo += (f"Dà {formatta_euro(differenza)} lordi in più al mese: l'attesa si recupera nel "
                  f"{pareggio:%m/%Y}, a {eta_in_mesi(nascita, pareggio) // 12} anni di età.")
    return testo + " Importi lordi e fermi nel tempo, senza aumenti, tasse e contributi versati nell'attesa."


def messaggio_per_assistito(voci: list[Alternativa], residenza: Residenza | None = None) -> str:
    """Testo da incollare in un messaggio: solo paragrafi, senza nomi e senza termini tecnici."""
    con_importo = [v for v in voci if v.mensile is not None]
    if not voci:
        return ("Buongiorno, dall'estratto conto non risulta ancora una data di pensione. "
                "Prima di dare una risposta servono altre verifiche.")
    def netto(v):
        # Senza la Regione mancherebbero le addizionali: meglio non promettere una cifra troppo alta.
        if residenza is None:
            return ""
        return f", circa {formatta_euro(calcola_netto(v.lordo_annuo(v.mensile), residenza).mensile)} netti"

    def integrazione(v):
        if v.integrato is None or not v.redditi_noti:
            return ""
        return f" Con l'integrazione al minimo, per i redditi indicati, si arriva a circa {formatta_euro(v.integrato)} lordi."

    frasi = [f"{v.nome}, dal {formatta_data(v.decorrenza)}: circa {formatta_euro(v.mensile)} lordi{netto(v)} al mese per 13 mensilità.{integrazione(v)}"
             for v in con_importo]
    altre = [f"{v.nome}, dal {formatta_data(v.decorrenza)}: importo ancora da calcolare."
             for v in voci if v.mensile is None]
    return "\n\n".join([
        "Buongiorno, ecco il risultato della verifica sull'estratto conto INPS.", *frasi, *altre,
        *(["Il netto vale per chi ha solo la pensione e nessun familiare a carico."] if residenza and con_importo else []),
        f"Le possibilità non si sommano: se ne sceglie una. {VALORE_STIMA}"])
