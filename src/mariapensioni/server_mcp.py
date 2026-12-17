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


@server.tool()
def calcola_pensione(
    percorso: str,
    anonimo: bool = True,
    formato: str = "sintesi",
    data_elaborazione: str | None = None,
    inflazione: float = 1.5,
    tasso_futuro: float = 3.0,
) -> str:
    """Verifica il diritto alle pensioni INPS e stima l'importo (mariaPensioni).

    percorso: file del caso (.toml) o estratto conto INPS (.xml) su questo computer.
    anonimo: True (predefinito) toglie nome e date di nascita dal risultato.
    formato: "sintesi" (compatto, predefinito), "testo" (resoconto leggibile),
             "json" (completo, anche il montante anno per anno: molto lungo).
    data_elaborazione: AAAA-MM-GG, predefinita oggi.
    inflazione, tasso_futuro: ipotesi in percentuale (1,5 e 3,0 predefinite).
    Le simulazioni sono indicative: requisiti e importi definitivi li stabilisce l'INPS.
    """
    try:
        caso = leggi_caso(percorso)
        ipotesi = Ipotesi(tasso_capitalizzazione_futuro=tasso_futuro / 100, inflazione_futura=inflazione / 100)
        if data_elaborazione:
            ipotesi.data_elaborazione = date.fromisoformat(data_elaborazione)
        risultato = simula(caso, ipotesi)
    except (OSError, ValueError, TypeError) as errore:
        return f"Errore: {errore}"
    if anonimo:
        risultato = anonimizza(risultato)
    if formato == "testo":
        return resoconto_testo(risultato)
    if formato == "json":
        return resoconto_json(risultato)
    return sintesi_json(risultato)


def main() -> None:
    server.run()  # comunicazione con l'IA tramite stdin/stdout


if __name__ == "__main__":
    main()
