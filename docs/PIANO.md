# Piano generale di mariaPensioni

Programma desktop gratuito e open source, per Windows e Linux, per verificare il diritto
a pensione e stimarne l'importo (gestioni INPS private, autonome e pubbliche).
Pensato per patronati, CAF, consulenti e singoli cittadini.

> Il programma fornisce stime. Non sostituisce la certificazione INPS.

## Decisioni prese

| Tema | Scelta |
|---|---|
| Nome | **mariaPensioni** (come mariaIMUF24); comando `mariapensioni` |
| Linguaggio | Python 3.11+, motore senza dipendenze esterne |
| Interfaccia | Riga di comando e finestra **PySide6 (Qt)**, `finestra.py`, dal 28/12/2026 |
| Tabelle normative | File TOML in `src/mariapensioni/dati/`, ognuno con fonte e data di aggiornamento |
| Archivio locale | SQLite, dati solo sul PC dell'utente (dalla GUI) |
| Pacchetti | Windows: installer/.exe — Linux: AppImage o Flatpak |
| Licenza | **GNU GPL-3.0** (scelta tra quelle proposte da GitHub; chi modifica e redistribuisce deve pubblicare il codice) |
| Controllo | Ogni modifica esterna approvata dal responsabile (CODEOWNERS + ramo protetto) |
| Nome visibile | "mariaPensioni" (con la dedica a Maria Linciano) sempre in evidenza: schermata di avvio e intestazione della finestra, intestazione e piè di pagina di ogni pagina del prospetto PDF, testa e fondo del resoconto, campo `programma` del JSON |
| Stile del codice | Il più semplice possibile, commenti in italiano comprensibili a chi conosce la previdenza |

## Architettura

1. **Motore di calcolo** (`src/mariapensioni/`) — libreria Python pura, coperta da test.
2. **Tabelle normative** (`src/mariapensioni/dati/`) — requisiti per periodo, coefficienti di
   trasformazione, tassi di capitalizzazione, importi, aliquote. Ogni valore con la fonte.
3. **Verifiche** (`verifiche.py`) — domande da porre all'assistito e controlli da eseguire,
   mostrati solo quando servono.
4. **Interfacce** — riga di comando e finestra PySide6, che usano solo il motore.

## Roadmap

| Versione | Contenuto | Stato |
|---|---|---|
| 0.1 | Contributivo puro FPLD; diritto a vecchiaia, vecchiaia contributiva, anticipata, anticipata contributiva; verifiche (figli e maternità, servizio militare, altre gestioni, sistema di calcolo); riga di comando | fatta |
| 0.2 | Sistema misto e retributivo (quote A e B); **benefici per le madri** nel contributivo (anticipo di 4 mesi per figlio o coefficiente maggiorato, entrambi calcolati); **confronto misto / opzione contributiva**; rendimenti ridotti sopra il tetto; nota sull'integrazione al minimo | fatta |
| 0.2.x | Server MCP: il programma usabile direttamente da un'IA (Claude e altre), per risparmiare token | fatta |
| 0.3 | Artigiani, commercianti, Gestione Separata; computo in Gestione Separata (con confronto automatico) | fatta |
| 0.4 | Import ECOCERT da PDF (riepilogo controllato sul totale; scansioni rifiutate); controllo automatico dei buchi intorno alle nascite dei figli | fatta |
| 0.5 | Dipendenti pubblici; **confronto cumulo / totalizzazione / ricongiunzione**; militari e polizia (date: fatto; importi: da fare) | |
| 0.6 | Netto stimato (IRPEF, detrazione, addizionali: fatto); integrazione al minimo con i redditi (fatto); familiari a carico, maggiorazioni | in corso |
| 1.0 | GUI PySide6, prospetto PDF, installer | |

## Qualità

- Casi di prova calcolati a mano e spiegati nei commenti (`tests/`).
- Casi reali **anonimizzati** confrontati con i servizi INPS (PensAMi, La mia pensione futura, CARPE PC).
- Test automatici su Windows e Linux a ogni modifica (GitHub Actions).
- Ogni risultato mostra le ipotesi usate e la data delle tabelle.

## Comunità e controllo

- Il responsabile del progetto è indicato in `AUTORI.md` e nei file di copyright.
- Su GitHub il ramo principale è protetto: nessuna modifica entra senza approvazione
  del responsabile (file `.github/CODEOWNERS`).
- Modelli di issue: errore di calcolo (con norma), tabella da aggiornare, nuova funzione,
  uso del programma (chi lo usa lo segnala volontariamente).
- `publiccode.yml` per il catalogo di Developers Italia.

## Privacy e aspetti legali

- Nessun dato inviato in rete, neppure statistiche d'uso; archivio solo locale.
- Nel repository solo dati inventati o anonimizzati.
- Nessun materiale di prodotti commerciali (manuali, schermate, tabelle).
- Nessun dato di assistiti, nessuna conversazione o corrispondenza: un test automatico
  (`tests/test_privacy.py`) blocca codici fiscali, indirizzi email e documenti nel repository.
