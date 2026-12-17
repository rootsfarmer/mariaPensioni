"""Riga di comando.

- `mariapensioni importa estratto.xml -o caso.toml`: dall'estratto INPS al file del caso;
- `mariapensioni calcola caso.toml` (oppure direttamente `calcola estratto.xml`).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from . import __version__
from .anonimo import anonimizza
from .input_caso import leggi_caso
from .modelli import Ipotesi
from .report_testo import LINK_DONAZIONI, resoconto_json, resoconto_testo
from .simulazione import simula
from .sintesi import sintesi_json


def _crea_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mariapensioni",
        description="mariaPensioni — verifica del diritto e simulazione della pensione (INPS). "
        "Stime indicative. Programma dedicato a Maria Linciano.",
        # Solo nell'aiuto: mai nei resoconti, che vanno agli assistiti.
        epilog=f"Programma gratuito. Per sostenerlo: {LINK_DONAZIONI}",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sotto = parser.add_subparsers(dest="comando", required=True)

    importa = sotto.add_parser(
        "importa", help="trasforma l'estratto conto INPS (XML) in un file TOML del caso, da controllare e completare"
    )
    importa.add_argument("estratto", help="estratto conto in formato XML scaricato dal sito INPS")
    importa.add_argument("-o", "--uscita", help="file TOML da creare (se manca, il caso viene stampato a video)")

    calcola = sotto.add_parser("calcola", help="simula la pensione per il caso descritto in un file TOML o XML")
    calcola.add_argument("caso", help="file TOML del caso (vedi la cartella esempi) o estratto conto INPS in XML")
    calcola.add_argument("--json", action="store_true", help="risultato in formato JSON")
    calcola.add_argument("--dettaglio", action="store_true", help="mostra il montante anno per anno")
    calcola.add_argument(
        "--sintesi", action="store_true",
        help="risultato in JSON compatto, solo l'essenziale (per un'IA: pochi token)",
    )
    calcola.add_argument(
        "--anonimo", action="store_true",
        help="toglie nome e date di nascita dal risultato (es. per darlo a un'IA o a un collega)",
    )
    calcola.add_argument(
        "--tasso-futuro", type=float, default=3.0,
        help="tasso annuo di capitalizzazione ipotizzato per gli anni non pubblicati, in %% (predefinito 3,0)",
    )
    calcola.add_argument(
        "--inflazione", type=float, default=1.5,
        help="inflazione annua ipotizzata per rivalutare le retribuzioni delle quote A e B "
        "e prolungare il tetto pensionabile, per le decorrenze non ancora in tabella, in %% (predefinito 1,5)",
    )
    calcola.add_argument(
        "--data-elaborazione", type=date.fromisoformat, default=None,
        help="data di elaborazione AAAA-MM-GG (predefinita: oggi)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _crea_parser().parse_args(argv)
    if args.comando == "importa":
        from xml.etree.ElementTree import ParseError

        from .import_estratto import caso_da_estratto, dati_in_toml

        try:
            dati, note = caso_da_estratto(args.estratto)
        except (OSError, ValueError, ParseError) as errore:
            print(f"Errore nella lettura dell'estratto: {errore}", file=sys.stderr)
            return 2
        testo = dati_in_toml(dati, note)
        if args.uscita:
            with open(args.uscita, "w", encoding="utf-8") as f:
                f.write(testo)
            print(f"Caso salvato in {args.uscita}. Controllarlo e completarlo prima del calcolo.")
            for n in note:
                print(f"- {n}")
        else:
            print(testo)
        return 0
    if args.comando == "calcola":
        try:
            caso = leggi_caso(args.caso)
        except (OSError, ValueError, TypeError) as errore:
            print(f"Errore nel file del caso: {errore}", file=sys.stderr)
            return 2
        ipotesi = Ipotesi(
            tasso_capitalizzazione_futuro=args.tasso_futuro / 100,
            inflazione_futura=args.inflazione / 100,
        )
        if args.data_elaborazione:
            ipotesi.data_elaborazione = args.data_elaborazione
        try:
            risultato = simula(caso, ipotesi)
        except ValueError as errore:
            print(f"Errore: {errore}", file=sys.stderr)
            return 2
        if args.anonimo:
            risultato = anonimizza(risultato)
        if args.sintesi:
            print(sintesi_json(risultato))
        elif args.json:
            print(resoconto_json(risultato))
        else:
            print(resoconto_testo(risultato, dettaglio=args.dettaglio))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
