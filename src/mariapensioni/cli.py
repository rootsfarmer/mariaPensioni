"""Riga di comando.

- `mariapensioni importa estratto.xml -o caso.toml`: dall'estratto INPS al file del caso;
- `mariapensioni calcola caso.toml` (oppure direttamente `calcola estratto.xml`).
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date

from . import __version__
from .anonimo import anonimizza
from .errori import descrizione
from .input_caso import leggi_caso
from .modelli import Ipotesi
from .opzioni import opzioni_json
from .report_testo import DEDICA, LINK_DONAZIONI, NOME_PROGRAMMA, resoconto_json, resoconto_testo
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
    importa.add_argument("-o", "--uscita", help="nuovo file TOML da creare senza sovrascrivere (altrimenti a video)")
    importa.add_argument(
        "--ecocert", help="ECOCERT in PDF della stessa persona: controlla le settimane con quelle certificate"
    )

    tipi = dict(choices=["privato", "pubblico", "sicurezza"], help="tipo di simulazione, solo per un estratto XML: "
                "privati e autonomi, dipendenti pubblici, militari-polizia-vigili del fuoco (se manca, si riconosce)")
    importa.add_argument("--tipo", **tipi)

    ecocert = sotto.add_parser("ecocert", help="legge il riepilogo delle settimane da un ECOCERT INPS in PDF")
    ecocert.add_argument("pdf", help="ECOCERT (estratto conto certificativo) in PDF, non scansionato")
    ecocert.add_argument("--json", action="store_true", help="risultato in formato JSON")

    finestra = sotto.add_parser("finestra", help="apre la finestra del programma (richiede PySide6)")
    finestra.add_argument("caso", nargs="?", help="estratto conto INPS in XML o file TOML da aprire subito")

    calcola = sotto.add_parser("calcola", help="simula la pensione per il caso descritto in un file TOML o XML")
    calcola.add_argument("caso", help="file TOML del caso (vedi la cartella esempi) o estratto conto INPS in XML")
    calcola.add_argument("--tipo", **tipi)
    formati = calcola.add_mutually_exclusive_group()
    formati.add_argument("--json", action="store_true", help="risultato in formato JSON")
    formati.add_argument("--opzioni", action="store_true", help="confronto in JSON, in ordine di decorrenza")
    calcola.add_argument("--pdf", metavar="FILE", help="salva anche il prospetto in un nuovo file .pdf")
    calcola.add_argument(
        "--dati-anagrafici", action="store_true",
        help="con --pdf, riporta nome e data di nascita nella prima pagina (non con --anonimo)",
    )
    calcola.add_argument("--dettaglio", action="store_true", help="mostra il montante anno per anno")
    formati.add_argument(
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
    calcola.add_argument("--regione", help="Regione di residenza, per il netto stimato (es. Puglia)")
    calcola.add_argument("--comune", help="Comune di residenza, per il netto stimato (es. Lecce, oppure \"Castro (LE)\")")
    calcola.add_argument("--altri-redditi", type=float, metavar="EURO",
                         help="altri redditi annui dell'assistito, senza la pensione e la casa di abitazione, "
                         "per l'integrazione al minimo (0 se non ne ha)")
    calcola.add_argument("--redditi-coniuge", type=float, metavar="EURO",
                         help="redditi annui del coniuge (0 se non ne ha); da omettere per chi è solo o separato")
    calcola.add_argument(
        "--data-elaborazione", type=date.fromisoformat, default=None,
        help="data di elaborazione AAAA-MM-GG (predefinita: oggi)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")  # anche i messaggi d'errore con le lettere accentate
    args = _crea_parser().parse_args(argv)
    if args.comando == "importa":
        from xml.etree.ElementTree import ParseError

        from .import_estratto import caso_da_estratto, dati_in_toml

        try:
            dati, note = caso_da_estratto(args.estratto, args.tipo)
        except (OSError, ValueError, ParseError) as errore:
            print(f"Errore nella lettura dell'estratto: {errore}", file=sys.stderr)
            return 2
        if args.ecocert:
            from .ecocert import applica_ecocert, leggi_ecocert

            try:
                applica_ecocert(dati, note, leggi_ecocert(args.ecocert))
            except (OSError, ValueError) as errore:
                note.append(f"ECOCERT non usato: {errore}.")
        testo = dati_in_toml(dati, note)
        if args.uscita is not None:
            try:
                # Creazione esclusiva anche con due importazioni contemporanee.
                # Su Linux la copia anagrafica è leggibile solo dal proprietario.
                with open(args.uscita, "x", encoding="utf-8",
                          opener=lambda nome, flags: os.open(nome, flags, 0o600)) as f:
                    f.write(testo)
            except FileExistsError:
                print("Il file esiste già. Scegliere un altro nome per il caso TOML.", file=sys.stderr)
                return 2
            except OSError as errore:
                print(f"Impossibile salvare il caso TOML: {errore}", file=sys.stderr)
                return 2
            print(f"Caso salvato in {args.uscita}. Controllarlo e completarlo prima del calcolo.")
            for n in note:
                print(f"- {n}")
        else:
            print(testo)
        return 0
    if args.comando == "ecocert":
        return _mostra_ecocert(args)
    if args.comando == "finestra":
        try:
            from .finestra import avvia
        except ImportError as errore:
            print(f'Finestra non disponibile ({errore}). Installarla con pip install -e ".[gui,pdf]".', file=sys.stderr)
            return 2
        return avvia(args.caso)
    if args.comando == "calcola":
        if args.dati_anagrafici and (args.anonimo or args.pdf is None):
            print("Errore: --dati-anagrafici richiede --pdf e non si usa con --anonimo.", file=sys.stderr)
            return 2
        try:
            caso = leggi_caso(args.caso, args.tipo)
        except (OSError, ValueError, TypeError) as errore:
            print(f"Errore nel file del caso: {descrizione(errore, args.anonimo)}", file=sys.stderr)
            return 2
        try:
            ipotesi = Ipotesi.da_percentuali(args.tasso_futuro, args.inflazione, args.data_elaborazione,
                                             args.regione, args.comune, args.altri_redditi, args.redditi_coniuge)
            risultato = simula(caso, ipotesi)
        except OverflowError:
            print("Errore: valori fuori intervallo. Verificare date, importi e tassi.", file=sys.stderr)
            return 2
        except ValueError as errore:
            print(f"Errore: {descrizione(errore, args.anonimo)}", file=sys.stderr)
            return 2
        if args.anonimo:
            risultato = anonimizza(risultato)
        if args.pdf is not None:
            from .prospetto import salva_pdf
            try:
                salva_pdf(risultato, args.pdf, args.dati_anagrafici)
            except (OSError, ValueError, ImportError) as errore:
                print(f"Errore PDF: {descrizione(errore, args.anonimo, pdf=True)}", file=sys.stderr)
                return 2
        if args.opzioni:
            print(opzioni_json(risultato))
        elif args.sintesi:
            print(sintesi_json(risultato))
        elif args.json:
            print(resoconto_json(risultato))
        else:
            print(resoconto_testo(risultato, dettaglio=args.dettaglio))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _mostra_ecocert(args) -> int:
    """Stampa il riepilogo delle settimane certificate (comando "ecocert")."""
    import json

    from .ecocert import leggi_ecocert

    try:
        riepiloghi = leggi_ecocert(args.pdf)
    except (OSError, ValueError) as errore:
        print(f"Errore nella lettura dell'ECOCERT: {errore}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([
            {"programma": f"mariaPensioni {__version__}", "gestione": r.gestione, "prestazione": r.prestazione,
             "dal": r.dal.isoformat() if not r.nota else None, "al": r.al.isoformat() if not r.nota else None,
             "collegato_eta": r.totale_collegato, "in_alternativa_eta": r.totale_alternativa,
             "voci": {v: list(n) for v, n in r.voci.items()}, "nota": r.nota or None}
            for r in riepiloghi
        ], ensure_ascii=False))
        return 0
    print(f"{NOME_PROGRAMMA} - {DEDICA}")
    print("Riepilogo ECOCERT (settimane certificate dall'INPS)")
    for r in riepiloghi:
        print()
        if r.nota:
            print(f"Gestione {r.gestione}: {r.nota}")
            continue
        print(f"Gestione {r.gestione}, pensione {r.prestazione}, contributi dal {r.dal:%d/%m/%Y} al {r.al:%d/%m/%Y}")
        print(f"  {'Tipo di contribuzione':<46} {'con l eta':>10} {'senza eta':>10}")
        for voce, (collegato, alternativa) in r.voci.items():
            print(f"  {voce[:46]:<46} {collegato:>10} {alternativa:>10}")
        print(f"  {'Totale (somma controllata)':<46} {r.totale_collegato:>10} {r.totale_alternativa:>10}")
    return 0
