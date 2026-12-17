"""Riga di comando: `mariapensioni calcola caso.toml`."""

from __future__ import annotations

import argparse
import sys
from datetime import date

from . import __version__
from .input_caso import leggi_caso
from .modelli import Ipotesi
from .report_testo import resoconto_json, resoconto_testo
from .simulazione import simula


def _crea_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mariapensioni",
        description="Verifica del diritto e simulazione della pensione (INPS). Stime indicative.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sotto = parser.add_subparsers(dest="comando", required=True)

    calcola = sotto.add_parser("calcola", help="simula la pensione per il caso descritto in un file TOML")
    calcola.add_argument("caso", help="file TOML del caso (vedi la cartella esempi)")
    calcola.add_argument("--json", action="store_true", help="risultato in formato JSON")
    calcola.add_argument("--dettaglio", action="store_true", help="mostra il montante anno per anno")
    calcola.add_argument(
        "--tasso-futuro", type=float, default=3.0,
        help="tasso annuo di capitalizzazione ipotizzato per gli anni non pubblicati, in %% (predefinito 3,0)",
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
    if args.comando == "calcola":
        try:
            caso = leggi_caso(args.caso)
        except (OSError, ValueError, TypeError) as errore:
            print(f"Errore nel file del caso: {errore}", file=sys.stderr)
            return 2
        ipotesi = Ipotesi(tasso_capitalizzazione_futuro=args.tasso_futuro / 100)
        if args.data_elaborazione:
            ipotesi.data_elaborazione = args.data_elaborazione
        try:
            risultato = simula(caso, ipotesi)
        except ValueError as errore:
            print(f"Errore: {errore}", file=sys.stderr)
            return 2
        print(resoconto_json(risultato) if args.json else resoconto_testo(risultato, dettaglio=args.dettaglio))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
