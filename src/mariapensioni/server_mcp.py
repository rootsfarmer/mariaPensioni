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
from .input_caso import leggi_caso
from .modelli import Ipotesi
from .report_testo import resoconto_json, resoconto_testo
from .simulazione import simula
from .sintesi import sintesi_json

server = MCPServer("mariaPensioni")


def _errore_file(errore: OSError, anonimo: bool, *, pdf: bool = False) -> str:
    """Un errore del sistema operativo può contenere il percorso personale completo."""
    prefisso = "Errore PDF" if pdf else "Errore"
    if not anonimo:
        return f"{prefisso}: {errore}"
    if isinstance(errore, FileExistsError):
        motivo = "Il file esiste già. Scegliere un altro nome."
    elif isinstance(errore, FileNotFoundError):
        motivo = "Cartella di destinazione non trovata." if pdf else "File del caso non trovato."
    elif isinstance(errore, PermissionError):
        motivo = "Accesso negato. Verificare i permessi del file e della cartella."
    else:
        motivo = "Verificare il percorso e la disponibilità del file."
    return f"{prefisso}: {motivo}"


@server.tool()
def calcola_pensione(
    percorso: str,
    anonimo: bool = True,
    formato: str = "sintesi",
    data_elaborazione: str | None = None,
    inflazione: float = 1.5,
    tasso_futuro: float = 3.0,
    pdf: str | None = None,
) -> str:
    """Verifica il diritto alle pensioni INPS e stima l'importo (mariaPensioni).

    percorso: file del caso (.toml) o estratto conto INPS (.xml) su questo computer.
    anonimo: True (predefinito) toglie nome e date di nascita dal risultato.
    formato: "sintesi" (compatto, predefinito), "testo" (resoconto leggibile),
             "json" (completo, anche il montante anno per anno: molto lungo).
    data_elaborazione: AAAA-MM-GG, predefinita oggi.
    inflazione, tasso_futuro: ipotesi in percentuale (1,5 e 3,0 predefinite).
    pdf: percorso locale di un nuovo file .pdf. Restituisce anche il percorso salvato.
         Il PDF segue la stessa scelta di anonimato del risultato. Non sovrascrive.
    Le simulazioni sono indicative: requisiti e importi definitivi li stabilisce l'INPS.
    """
    if formato not in ("sintesi", "testo", "json"):
        return "Errore: formato non riconosciuto. Scegliere sintesi, testo o json."
    try:
        data = date.fromisoformat(data_elaborazione) if data_elaborazione is not None else None
    except (TypeError, ValueError):
        return "Errore: data_elaborazione non valida. Usare AAAA-MM-GG."
    try:
        ipotesi = Ipotesi.da_percentuali(tasso_futuro, inflazione, data)
        caso = leggi_caso(percorso)
        risultato = simula(caso, ipotesi)
    except OverflowError:
        return "Errore: valori fuori intervallo. Verificare date, importi e tassi."
    except OSError as errore:
        return _errore_file(errore, anonimo)
    except (ValueError, TypeError) as errore:
        return f"Errore: {errore}"
    if anonimo:
        risultato = anonimizza(risultato)
    testo = formato == "testo"
    risposta = (resoconto_testo(risultato) if testo else
                resoconto_json(risultato) if formato == "json" else sintesi_json(risultato))
    if pdf is None:
        return risposta
    import json
    from .prospetto import salva_pdf
    try:
        percorso_pdf = str(salva_pdf(risultato, pdf))
    except OSError as errore:
        return _errore_file(errore, anonimo, pdf=True)
    except (ValueError, ImportError) as errore:
        return f"Errore PDF: {errore}"
    if testo:
        return risposta + "\nPDF: " + percorso_pdf
    return json.dumps({**json.loads(risposta), "pdf": percorso_pdf}, ensure_ascii=False)


def main() -> None:
    server.run()  # comunicazione con l'IA tramite stdin/stdout


if __name__ == "__main__":
    main()
