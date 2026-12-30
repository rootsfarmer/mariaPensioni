"""Server MCP: mariaPensioni usabile direttamente da un'IA (Claude e altre).

Un'IA collegata chiama lo strumento "calcola_pensione" con il percorso di un caso (.toml)
o di un estratto conto INPS (.xml) che si trova su QUESTO computer. Il calcolo avviene
qui: all'IA arriva solo il risultato.

Privacy: il risultato è ANONIMO in modo predefinito (niente nome, data di nascita, date
dei figli; maturazione solo mese e anno). Si può chiedere quello completo solo con
anonimo=False.

Avvio (lo fa l'applicazione dell'IA, non l'utente):  mariapensioni-mcp
Serve il pacchetto facoltativo:  pip install -e ".[mcp]"
"""

from __future__ import annotations

from datetime import date

from mcp.server.mcpserver import MCPServer  # libreria mcp, versione 2

from .anonimo import anonimizza
from .errori import descrizione
from .input_caso import leggi_caso
from .modelli import Ipotesi
from .opzioni import opzioni_json
from .report_testo import resoconto_json, resoconto_testo
from .simulazione import simula
from .sintesi import sintesi_json

server = MCPServer("mariaPensioni")


@server.tool()
def calcola_pensione(
    percorso: str,
    anonimo: bool = True,
    formato: str = "sintesi",
    data_elaborazione: str | None = None,
    inflazione: float = 1.5,
    tasso_futuro: float = 3.0,
    pdf: str | None = None,
    dati_anagrafici: bool = False,
    regione: str | None = None,
    comune: str | None = None,
    altri_redditi: float | None = None,
    redditi_coniuge: float | None = None,
    tipo: str | None = None,
) -> str:
    """Verifica il diritto alle pensioni INPS e stima l'importo (mariaPensioni).

    percorso: file del caso (.toml) o estratto conto INPS (.xml) su questo computer.
    anonimo: True (predefinito) toglie nome e date di nascita dal risultato.
    formato: "sintesi" (compatto, predefinito), "opzioni" (confronto in ordine di decorrenza),
             "testo" (resoconto leggibile),
             "json" (completo, anche il montante anno per anno: molto lungo).
    data_elaborazione: AAAA-MM-GG, predefinita oggi.
    inflazione, tasso_futuro: ipotesi in percentuale (1,5 e 3,0 predefinite).
    pdf: percorso locale di un nuovo file .pdf. Restituisce anche il percorso salvato.
         Il PDF segue la stessa scelta di anonimato del risultato. Non sovrascrive.
    dati_anagrafici: True riporta nome e data di nascita nella prima pagina del PDF. Solo se
         l'utente lo chiede, con pdf e anonimo=False. In quel caso anche la risposta non è anonima.
    regione, comune: residenza, per le addizionali del netto stimato (es. "Puglia", "Lecce"). Il Comune
         basta da solo. Nel risultato anonimo il nome del Comune non compare.
    altri_redditi, redditi_coniuge: euro annui, per calcolare l'integrazione al minimo. Escludere la pensione
         e la casa di abitazione. altri_redditi 0 se non ne ha; redditi_coniuge solo per i coniugati.
    tipo: solo per un estratto .xml: "privato" (dipendenti privati e autonomi), "pubblico" (dipendenti pubblici) o
         "sicurezza" (militari, polizia, vigili del fuoco: solo date, senza importo). Se manca, si riconosce.
    Questa stima non ha valore legale.
    """
    formati = {"sintesi": sintesi_json, "opzioni": opzioni_json, "testo": resoconto_testo, "json": resoconto_json}
    if formato not in formati:
        return "Errore: formato non riconosciuto. Scegliere sintesi, opzioni, testo o json."
    if dati_anagrafici and (anonimo or pdf is None):
        return "Errore: dati_anagrafici richiede pdf e anonimo=False."
    try:
        data = date.fromisoformat(data_elaborazione) if data_elaborazione is not None else None
    except (TypeError, ValueError):
        return "Errore: data_elaborazione non valida. Usare AAAA-MM-GG."
    try:
        ipotesi = Ipotesi.da_percentuali(tasso_futuro, inflazione, data, regione, comune, altri_redditi, redditi_coniuge)
        caso = leggi_caso(percorso, tipo)
        risultato = simula(caso, ipotesi)
    except OverflowError:
        return "Errore: valori fuori intervallo. Verificare date, importi e tassi."
    except (OSError, ValueError, TypeError) as errore:
        return f"Errore: {descrizione(errore, anonimo)}"
    if anonimo:
        risultato = anonimizza(risultato)
    testo = formato == "testo"
    risposta = formati[formato](risultato)
    if pdf is None:
        return risposta
    import json
    from .prospetto import salva_pdf
    try:
        percorso_pdf = str(salva_pdf(risultato, pdf, dati_anagrafici))
    except (OSError, ValueError, ImportError) as errore:
        return f"Errore PDF: {descrizione(errore, anonimo, pdf=True)}"
    if testo:
        return risposta + "\nPDF: " + percorso_pdf
    return json.dumps({**json.loads(risposta), "pdf": percorso_pdf}, ensure_ascii=False)


def main() -> None:
    server.run()  # comunicazione con l'IA tramite stdin/stdout


if __name__ == "__main__":
    main()
