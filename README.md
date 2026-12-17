# mariaPensioni

Programma libero e gratuito per la **verifica del diritto a pensione** e la **simulazione dell'importo**
(gestioni INPS), per Windows e Linux. Pensato per patronati, CAF, consulenti e cittadini.

> Le simulazioni sono indicative. Requisiti e importi definitivi sono stabiliti dall'INPS.

## Cosa fa (versione 0.1)

- Verifica il diritto per vecchiaia, vecchiaia contributiva (71 anni), anticipata ordinaria e
  anticipata contributiva (64 anni), con i requisiti 2026, 2027 e 2028.
- Calcola data di maturazione, finestra e decorrenza.
- Calcola l'importo per chi ha il primo contributo dopo il 1995 (sistema contributivo),
  con il montante anno per anno.
- Elenca le **verifiche da fare** e le domande da porre all'assistito (figli e maternità,
  servizio militare, altre gestioni, convenienza del sistema di calcolo).
- Mostra sempre le ipotesi usate e la data di aggiornamento delle tabelle normative.

Le prossime versioni: [docs/PIANO.md](docs/PIANO.md).

## Installazione

Serve Python 3.11 o successivo.

```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux
pip install -e .
```

## Uso

Su Windows basta un doppio clic su `avvia_mariapensioni.bat`: nella finestra che si apre si
trascina l'estratto conto INPS in XML (o il file .toml di un caso) e si preme Invio.
Scrivendo E si vede un caso di esempio.

Dalla riga di comando:

```
mariapensioni calcola esempi/contributivo_puro.toml
mariapensioni calcola esempi/contributivo_puro.toml --dettaglio   # montante anno per anno
mariapensioni calcola esempi/sistema_misto.toml --json            # risultato in JSON
mariapensioni importa estratto.xml -o caso.toml                   # dall'estratto conto INPS in XML
mariapensioni calcola estratto.xml                                # calcolo diretto dall'estratto XML
mariapensioni calcola estratto.xml --json --anonimo               # senza nome né date di nascita
```

Con `--anonimo` il risultato non contiene nome, data di nascita e date di nascita dei figli,
e le date di maturazione compaiono solo come mese e anno (dal giorno si risalirebbe al
compleanno). Restano età, contributi e importi. È la forma da usare quando il risultato
va dato a un'IA o a chi non deve sapere chi è l'assistito.

Il caso si descrive in un file di testo: vedi i modelli commentati nella cartella [esempi](esempi).
In alternativa si parte dall'estratto conto contributivo in XML scaricato dal sito INPS:
`importa` crea il file del caso, da controllare e completare (figli, servizio militare, lavoro futuro).
Gli estratti dei propri assistiti vanno tenuti fuori dalla cartella del progetto.

## Come è fatto

| Cartella | Contenuto |
|---|---|
| `src/mariapensioni/dati/` | Tabelle normative (requisiti, coefficienti, tassi, importi), ognuna con la sua fonte |
| `src/mariapensioni/` | Motore di calcolo, commentato in italiano |
| `tests/` | Casi di prova calcolati a mano |
| `esempi/` | Casi di esempio con dati inventati |

Le norme non sono scritte nel codice ma nelle tabelle: per aggiornare un requisito o un coefficiente
basta modificare un file di testo e indicare la fonte.

## Chi usa mariaPensioni

Il programma non raccoglie dati e non si collega a internet: chi lo usa si sa solo se lo dice.
Patronati, CAF, studi e privati che lo usano possono segnalarlo con il modulo
[Uso mariaPensioni](https://github.com/rootsfarmer/mariaPensioni/issues/new?template=uso_mariapensioni.yml):
serve a capire a chi è utile e cosa migliorare per primo.

## Sostieni mariaPensioni

mariaPensioni è gratuito e resta gratuito. Chi vuole aiutarne lo sviluppo può fare una
donazione libera con PayPal: [paypal.me/dentexita](https://www.paypal.me/dentexita).

## Contribuire

Segnalazioni e proposte sono benvenute: leggere [CONTRIBUTING.md](CONTRIBUTING.md).
Ogni modifica viene verificata e approvata dal responsabile del progetto prima di entrare.

## Autori e licenza

Ideazione e direzione: Riccardo Centonze (vedi [AUTORI.md](AUTORI.md)).
Il programma porta il nome di Maria Linciano, a cui è dedicato.
Licenza: [GNU GPL-3.0](LICENSE).
