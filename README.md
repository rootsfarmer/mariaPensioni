# mariaPensioni

![mariaPensioni](docs/copertina.svg)

Programma libero e gratuito per la **verifica del diritto a pensione** e la **simulazione dell'importo**
(gestioni INPS), per Windows e Linux. Pensato per patronati, CAF, consulenti e cittadini.

> Questa stima non ha valore legale.

## Cosa fa (versione 0.4)

- Verifica il diritto per vecchiaia, vecchiaia contributiva (71 anni), anticipata ordinaria e
  anticipata contributiva (64 anni), con i requisiti 2026, 2027 e 2028.
- Calcola data di maturazione, finestra e decorrenza.
- Mostra la situazione contributiva con grafici in testo: settimane per gestione, quanto manca
  ai requisiti di ogni pensione e contributi anno per anno, con gli anni vuoti in evidenza.
- Calcola l'importo per chi ha il primo contributo dopo il 1995 (sistema contributivo),
  con il montante anno per anno.
- Calcola l'importo anche per chi ha contributi prima del 1996: sistema misto (meno di 18 anni
  al 31/12/1995) o retributivo (almeno 18 anni), con le quote retributive A e B e la quota
  contributiva C. La parte di retribuzione sopra il tetto pensionabile rende meno.
- Per chi ha contributi prima del 1996 confronta l'importo con quello dell'opzione per il
  calcolo contributivo (circ. INPS 181/2001), se i contributi sono tutti da dipendente privato.
- Gestioni: lavoratori dipendenti (FPLD), artigiani, commercianti e Gestione Separata.
  Nella Gestione Separata l'aliquota si copia dall'estratto, anno per anno.
- Per la quota B con meno di 15 anni al 31/12/1992 nella singola gestione, alle settimane
  dal 1993 si aggiungono fino a 260 settimane precedenti per il FPLD e 520 per artigiani
  e commercianti ([circolare INPS 50/1993, § 4.1](https://servizi2.inps.it/servizi/Bussola/VisualizzaDoc.aspx?sVirtualURL=/Circolari/Circolare+numero+50+del+23-2-1993.htm)).
  Per ogni anno dal 1993 si confronta il valore settimanale rivalutato con l'80% della
  media settimanale dello stesso periodo. Si escludono dalla sola media della quota B i
  valori pari o inferiori alla soglia, iniziando dai più bassi, fino al 25% delle settimane
  dal 1993 arrotondato per eccesso. L'anzianità resta invariata.
  Il periodo vale anche nel sistema misto
  ([circolare INPS 80/1996, §§ 10.1.3 e 10.2.3](https://www.inps.it/bussola/VisualizzaDoc.aspx?sVirtualURL=/Circolari/Circolare%20numero%2080%20del%2010-4-1996.htm)).
  **L'esclusione dei valori bassi nel sistema misto è dedotta** perché la
  [circolare INPS 86/1994, § 2.2](https://servizi2.inps.it/servizi/Bussola/VisualizzaDoc.aspx?sVirtualURL=/Circolari/Circolare+numero+86+del+14-3-1994.htm)
  precede la riforma del 1995. Per gli autonomi con almeno 15 anni al 1992 si usano le
  ultime 780 settimane (art. 1, commi 17 e 18, L. 335/1995, stessa circolare, § 10.2).
- Dipendenti civili dello Stato (CTPS, scuola e ministeri; bozza, vedi `esempi/stato.toml`): quote A e B con il
  DPR 1092/1973, ancora da confrontare con un atto INPS di un dipendente civile.
- Militari, forze di polizia e vigili del fuoco operativi: per ora **solo le date** (anzianità con soli contributi, con età
  e 35 anni, limite di età), non l'importo. Vedi `esempi/polizia.toml` e la sezione [dedicata](#militari-polizia-e-vigili-del-fuoco).
- Casse pubbliche CPDEL, CPS, CPI e CPUG (bozza, vedi `esempi/enti_locali.toml`): quote A e B con le tabelle
  L. 965/1965 e L. 16/1986, riduzione della L. 213/2023 per le anticipate, finestre per anno; molti punti da verificare.
  Con meno di 15 anni al 31/12/1992 la media della quota B usa gli anni dal 1993 ed esclude le retribuzioni
  rivalutate inferiori all'80% della media, dalle più basse e fino al 25% dei mesi, senza ridurre l'anzianità
  (artt. 1 e 2 D.Lgs. 373/1993, [circolare INPDAP 1/1994, a.3 ed esempio 5](https://www.normattiva.it/atto/caricaDettaglioAtto?atto.dataPubblicazioneGazzetta=1994-01-25&atto.codiceRedazionale=094A0344)).
  **Nel sistema misto l'applicazione è dedotta**. La regola vale per tutte le casse pubbliche, compresa la CTPS.
  Con almeno 15 anni si usano gli ultimi dieci anni (art. 7, c. 2, D.Lgs. 503/1992).
- Per chi ha contributi prima del 1996 e anche nella Gestione Separata controlla le
  condizioni del **computo** (DM 282/1996) e, se ci sono, rifà tutto il calcolo con il
  computo, che apre anche le pensioni a 64 e 71 anni, per confrontarlo.
- Nella versione 0.5, se il caso contiene periodi mensili `[[periodi]]`, verifica il diritto in cumulo e
  totalizzazione, o nella gestione autonoma, per FPLD, artigiani, commercianti e Gestione Separata. Se ci sono diritto e decorrenza,
  mostra il sistema e la quota annua di ogni gestione, il totale lordo annuo e il mensile su 13 rate.
  In totalizzazione la quota di ogni gestione è tutta contributiva, anche per gli anni prima del 1996
  ([art. 4 D.Lgs. 42/2006](https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2006-02-02;42~art4),
  D.Lgs. 180/1997). Se i soli contributi di una gestione danno già una pensione autonoma, la sua quota segue invece il sistema di quella gestione
  ([circolare INPS 69/2006, § 9.1](https://www.inps.it/content/dam/inps-site/it/scorporati/circolari-e-messaggi/2006/05/Circolare_7174/Allegati/9500_Circolare-numero-69-del-9-5-2006.pdf)):
  l'avvertenza riporta anche la cifra contributiva, che si può chiedere se più favorevole.
  **La rivalutazione si ferma al 31/12 prima della decorrenza** (D.Lgs. 180/1997), mentre il D.Lgs. 42/2006
  indica la data della domanda: se cadono in anni diversi un'avvertenza chiede di confermare con l'INPS.
  L'integrazione al minimo e i versamenti futuri restano esclusi. Le altre gestioni sono da verificare.
  Con l'estratto XML i periodi si ricavano da soli. In una carriera mista con lavoro privato
  i contributi da dipendente pubblico sono elencati a parte.
- Per le casse pubbliche il prospetto riporta il servizio utile al diritto anche
  in anni, mesi e giorni equivalenti. La sintesi per le IA conserva le frazioni
  di settimana e aggiunge `posizione.servizio_equivalente`. La durata è ricavata
  dal totale utile, quindi può differire dal tempo trascorso fra due date.
- Per le madri con calcolo contributivo calcola i due benefici alternativi: anticipo dell'età
  di 4 mesi per figlio oppure coefficiente di trasformazione di un'età superiore.
- Segnala quando l'importo è sotto il trattamento minimo, per verificare l'integrazione al
  minimo in base ai redditi, e quando il vincolo dei 35 anni di contribuzione effettiva
  sposta la data dell'anticipata (mostra anche la data senza quel vincolo).
- Legge l'estratto conto contributivo INPS in formato XML, per creare il file del caso o
  per calcolare direttamente.
- Legge il riepilogo dell'**ECOCERT** (estratto conto certificativo) in PDF: le settimane
  certificate dall'INPS controllano quelle ricavate dall'XML. Il riepilogo si usa solo se la
  somma delle voci è uguale al totale stampato; le scansioni vengono rifiutate, mai indovinate.
- Per le madri controlla gli anni intorno a ogni nascita (2 mesi prima e 3 dopo il parto):
  se nell'estratto mancano settimane, segnala il periodo di maternità da accreditare come
  figurativo (art. 25 D.Lgs. 151/2001). Delle nascite mostra solo mese e anno.
- Elenca le **verifiche da fare** e le domande da porre all'assistito (figli e maternità,
  servizio militare, altre gestioni, convenienza del sistema di calcolo).
- Mostra sempre le ipotesi usate e la data di aggiornamento delle tabelle normative.

Le prossime versioni: [docs/PIANO.md](docs/PIANO.md).

## Installazione

Serve Python 3.11 o successivo. Su Windows, dalla cartella del progetto, usare

```
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -e .
pip install -e ".[gui,pdf]"     # finestra grafica, lettura dell'ECOCERT e prospetto PDF
```

### La finestra

Per chi la usa la prima volta c'è una [guida semplice](docs/GUIDA.md), con domande frequenti e glossario.

Con l'extra `gui` un doppio clic su `avvia_mariapensioni.bat` apre la finestra (oppure `mariapensioni finestra`). Trascinare
dentro l'estratto conto in XML. Niente viene inviato in rete.

- **Pensioni possibili**: tutte le opzioni in ordine di decorrenza, con età, importo lordo, netto stimato e un confronto a barre. Sotto, le
  quote, il passaggio dal lordo al netto e gli avvisi della pensione scelta. **Confronta con** dice dopo quanti anni si recupera l'attesa di una pensione più alta,
  con importi lordi e fermi nel tempo.
- **Residenza, per il netto**: Regione e Comune servono per le addizionali. Senza, il netto comprende solo l'IRPEF e lo dice.
- **Redditi, per l'integrazione al minimo**: con gli altri redditi annui e quelli del coniuge calcola quanto spetta.
- **Scrivi a mano…**: per chi non ha il file XML. Si copiano le righe dell'estratto conto e si possono salvare e correggere.
- **Prova un'ipotesi**: lavoro futuro, data di fine, retribuzione, inflazione. Il file non cambia; per ogni pensione si vede la
  differenza rispetto ai dati del file. Cumulo e totalizzazione usano solo i contributi già presenti.
- **Da chiedere**: le domande per l'assistito, da spuntare. **Controlli**: verifiche, ipotesi e limiti del calcolo.
- **Contributi**: le settimane anno per anno, con gli anni scoperti in evidenza.
- **Salva PDF** e **Copia messaggio**, un riepilogo semplice e sempre senza nome.

Nome e data di nascita sono nascosti, sullo schermo e nel PDF, finché non si toglie la spunta a «Nascondi nome e nascita».
Per usare ancora il terminale: `avvia_mariapensioni.bat testo`, o `MARIAPENSIONI_TESTO=1` su Linux.

### L'integrazione al minimo

Riguarda le pensioni con una quota retributiva, più basse del trattamento minimo. Da terminale:
`mariapensioni calcola caso.toml --altri-redditi 3000 --redditi-coniuge 12000` (0 se non ce ne sono; per chi è solo o
separato non scrivere `--redditi-coniuge`).

- Regola: art. 6 del D.L. 463/1983. Limiti 2026 dalla circolare INPS 153/2025, allegato 2, tabella D: persona sola
  15.908,10 euro, coppia 31.816,20 euro.
- Non vanno contati la pensione, la casa di abitazione, il TFR e gli arretrati a tassazione separata.
- Senza redditi indicati il programma scrive solo «se spetta per reddito».
- Con altri redditi propri il netto non viene mostrato: le imposte dipenderebbero dal totale.
- Nel cumulo si calcola sul totale delle quote, se la pensione non è tutta contributiva (circ. INPS 140/2017, punto 5.2).
- Vale anche per la pensione nella gestione degli autonomi (art. 16 L. 233/1990).
- Restano fuori totalizzazione, casse pubbliche, assegno di invalidità e maggiorazioni.

### L'importo minimo per chi ha solo contributi dal 1996

La vecchiaia con 20 anni di contributi richiede una pensione pari almeno all'assegno sociale (art. 24, c. 7, DL 201/2011).
Il programma lo controlla anche nel cumulo e nella gestione degli autonomi, sul totale delle quote (circ. INPS 140/2017,
punto 3). Se l'importo non basta cerca la prima data utile nei dieci anni successivi. Se non la trova l'esito è
`importo_minimo_mancante`. Per la totalizzazione questo controllo non è fatto: chiedere conferma all'INPS.

### Il netto stimato

Accanto al lordo compare il netto, anche da terminale: `mariapensioni calcola caso.toml --comune Lecce` (se due Comuni hanno lo
stesso nome, scrivere anche la provincia: `--comune "Castro (LE)"`; per la sola Regione, `--regione Puglia`).

- Comprende IRPEF, detrazione per redditi da pensione, addizionale regionale e addizionale comunale con la soglia di esenzione.
- Vale per un anno intero, per chi ha solo la pensione. Non considera familiari a carico, disabilità, altri redditi,
  cessioni del quinto e altre trattenute.
- Usa le regole 2026 anche per le pensioni degli anni successivi, finché le tabelle non vengono aggiornate.
- Le addizionali si calcolano fascia per fascia; l'INPS le trattiene per la maggior parte nell'anno successivo, quindi nel
  primo anno di pensione la rata può essere più alta.
- Le aliquote sono quelle pubblicate dal Dipartimento delle Finanze (28/12/2026). Per tre Comuni con dati non leggibili
  (Castegnero Nanto, Moretta, Roburent) l'addizionale comunale non è compresa e il programma lo segnala.
- Le tabelle sono in `dati/fisco.toml` e `dati/addizionali_comunali.csv`; ogni anno si rifanno con
  `strumenti/aggiorna_addizionali.py`.
- Nei risultati anonimi il nome del Comune non compare.

Su Linux, anche con WSL, eseguire dalla cartella del progetto i comandi seguenti.
L'ambiente resta nella cartella personale e può convivere con quello Windows.
Su Ubuntu serve il pacchetto `python3-venv`.

```bash
python3 -m venv ~/venv-mariapensioni
source ~/venv-mariapensioni/bin/activate
python -m pip install -e ".[test,pdf,mcp]"
bash avvia_mariapensioni.sh
```

Ai successivi avvii basta `bash avvia_mariapensioni.sh`. Con **E** si prova
un esempio e con **P** si crea un PDF. Digitare il percorso Linux
del file, anche con spazi. In WSL il disco G si trova sotto `/mnt/g`.
Per usare i comandi direttamente, senza menu, si può scrivere ad esempio
`bash avvia_mariapensioni.sh calcola esempi/cumulo.toml --anonimo --sintesi`.
Il server per le IA si avvia con `~/venv-mariapensioni/bin/mariapensioni-mcp`.
I formati accettati sono `sintesi`, `opzioni`, `testo` e `json`. In modalità anonima gli errori
di accesso ai file omettono il percorso. Dopo un salvataggio riuscito il server
restituisce il percorso del PDF richiesto, quindi scegliere cartella e nome
senza riferimenti personali.

## Uso

Su Windows basta un doppio clic su `avvia_mariapensioni.bat`: nella finestra che si apre si
trascina l'estratto conto INPS in XML (o il file .toml di un caso) e si preme Invio.
Scrivendo E si vede un caso di esempio.

Dalla riga di comando:

```
mariapensioni calcola esempi/contributivo_puro.toml
mariapensioni calcola esempi/contributivo_puro.toml --dettaglio   # montante anno per anno
mariapensioni calcola esempi/sistema_misto.toml --json            # risultato in JSON
mariapensioni calcola esempi/cumulo.toml                         # esempio di periodi in più gestioni
mariapensioni calcola esempi/cumulo.toml --anonimo --opzioni    # confronto in JSON per le IA
mariapensioni importa estratto.xml -o caso.toml                   # dall'estratto conto INPS in XML
mariapensioni importa estratto.xml --ecocert ecocert.pdf -o caso.toml  # con il controllo dell'ECOCERT
mariapensioni ecocert ecocert.pdf                                 # solo il riepilogo dell'ECOCERT
mariapensioni calcola estratto.xml                                # calcolo diretto dall'estratto XML
mariapensioni calcola estratto.xml --json --anonimo               # senza nome né date di nascita
```

Per ripetere una simulazione con le stesse ipotesi indicare anche la data e i tassi.
Ad esempio, `--data-elaborazione 2026-12-17 --tasso-futuro 2.75 --inflazione -0.25`.
Il terminale e il server MCP ricevono percentuali finite superiori a -100%.
Nel testo e nel PDF i tassi sono percentuali. Nel campo `ipotesi` di JSON e sintesi
sono frazioni, quindi 2,75% corrisponde a `0.0275`.

Nei casi TOML scrivere importi e settimane come numeri senza virgolette,
usando il punto per i decimali. Per le scelte usare `true` o `false` senza
virgolette. Gli anni sono interi. Il programma segnala anche i nomi di campo
sconosciuti, per evitare di ignorare una riga scritta male.

Con `importa -o` scegliere un nome nuovo per il caso. Se il file esiste già,
il programma lo lascia intatto e chiede un altro nome. Il TOML contiene dati
anagrafici e va custodito fuori dalla cartella del progetto.

Negli estratti privati sono leggibili sia `10000.25` sia `10.000,25` euro.
Per intervalli invertiti o valori non leggibili controllare la riga indicata
tra quelle con data. Eventuali rettifiche negative richiedono un controllo
manuale. Per il cumulo, quando i periodi sono validi ma i dati economici
sono incompleti, resta possibile verificare il diritto.

Se nell'XML il sesso o la data di nascita mancano, sono discordanti o non sono
riconoscibili, il calcolo si ferma. Usare `mariapensioni importa estratto.xml -o caso.toml`,
completare in `[assistito]` i campi indicati nelle note e rilanciare `mariapensioni calcola caso.toml`.
Per il sesso indicare `sesso = "F"` o `sesso = "M"`, per la nascita una data senza virgolette
come `data_nascita = 1960-02-18`.

Con `--anonimo` il risultato non contiene nome, data di nascita e date di nascita dei figli,
e le date di maturazione compaiono solo come mese e anno (dal giorno si risalirebbe al
compleanno). Le descrizioni libere delle gestioni vengono sostituite da indicazioni
generiche anche nelle verifiche. I fondi sconosciuti con contributi annuali restano
separati nel grafico e nel riepilogo. La numerazione «Fondo ignoto 1», «Fondo ignoto 2»
vale solo per quel caso. La stessa protezione è attiva per impostazione
predefinita nell'interfaccia MCP per le IA. Restano età, periodi, contributi e importi.
Prima di condividere il risultato controllare le note e il nome del file. Anche
un prospetto anonimo può contenere informazioni che rendono riconoscibile la persona.

### Importi del cumulo

Il cumulo calcola una quota per ogni gestione: FPLD, artigiani (`ART`), commercianti (`COM`) e Gestione
Separata (`GS`). Ognuna usa le proprie regole e i propri redditi, su tutti i suoi periodi, anche se coincidono
con quelli di un'altra (art. 1, c. 245, L. 228/2012;
[circolare INPS 120/2013, § 3](https://servizi2.inps.it/servizi/Bussola/VisualizzaDoc.aspx?sVirtualURL=/Circolari/Circolare+numero+120+del+06-08-2013.htm)).

- I 18 anni al 31/12/1995 si contano su tutte le gestioni insieme, senza ripetere i mesi sovrapposti (c. 246).
  Esempio: 12 anni da dipendente e 8 da artigiano, tutti prima del 1996, fanno 20 anni e tutte e due le quote
  sono retributive fino al 2011.
- I 15 anni al 31/12/1992, che decidono la media della quota B, si contano nella singola gestione. **Per il cumulo è dedotto**
  dal c. 245: quando incide, un avviso chiede di confermare con l'INPS.

I requisiti sono quelli dell'anno in cui si maturano, anche per la totalizzazione: 2026, 2027 e 2028
(circolare INPS 28/2026, Allegato 2). Dopo il 2028 il programma usa gli ultimi disponibili e lo segnala.

### Pensione nella gestione di artigiani o commercianti

Chi ha solo lavoro dipendente e autonomo, **senza Gestione Separata**, di regola non chiede il cumulo: la legge somma i
periodi e la pensione è liquidata nell'ultima gestione autonoma (artt. 20 e 21 L. 613/1966, art. 16 L. 233/1990;
[messaggio INPS 1867/2020](https://servizi2.inps.it/servizi/Bussola/VisualizzaDoc.aspx?sVirtualURL=/Messaggi/Messaggio+numero+1867+del+05-05-2020.htm)).
In questo caso il programma mostra «Pensione di vecchiaia (o anticipata) nella gestione artigiani (o commercianti)» al posto del
cumulo, nel JSON con i codici `autonoma_vecchiaia` e `autonoma_anticipata`. Requisiti e quote sono gli stessi del cumulo.

- Se i soli contributi da dipendente danno già diritto, di regola si liquida la pensione da dipendente: un avviso lo dice.
- **Da confermare con l'INPS**: se per l'anticipata servono anche 35 anni al netto di malattia e disoccupazione, e se si può
  scegliere comunque il cumulo. Quando i 35 anni incidono, un avviso lo segnala.

In totalizzazione gli anni di artigiani e commercianti prima del 1996 si valutano con le loro aliquote: 12% fino al 1990,
poi fino al 15% del 1994 e 1995 ([circolare INPS 181/2001, § 2.1 e allegati 9 e 12](https://servizi2.inps.it/servizi/Bussola/VisualizzaDoc.aspx?sVirtualURL=/Circolari/Circolare+numero+181+del+11-10-2001.htm)).
Tre punti non hanno una regola scritta. Scelte fatte: i redditi fino al 30/6/1990 sono quelli dell'estratto;
**la media delle aliquote** che pesa gli anni più vecchi dei dieci usa i dieci anni prima della decorrenza, come per i dipendenti;
la pensione autonoma si verifica con i soli contributi della singola gestione, senza sommare lavoro dipendente e autonomo.

Nel JSON l'elenco completo è in `importo.quote` (`gestione`, `sistema`, `annua`). I campi `quota_fpld_annua` e
`quota_gs_annua` restano per compatibilità e valgono `null` se la gestione non c'è.

Se i periodi FPLD dichiarati non coincidono con le settimane delle retribuzioni,
oppure mancano dati per un anno, verificare gli anni indicati prima di usare
la stima ordinaria. Il prospetto lo segnala accanto alle cifre interessate.
Il JSON completo e la sintesi per le IA aggiungono `anni_fpld_da_verificare`
solo quando c'è una segnalazione. Il controllo riguarda i casi con periodi
espliciti. Un problema limitato alla Gestione Separata non rende incompleta
la stima della sola gestione FPLD.

L'[esempio di cumulo](esempi/cumulo.toml) usa dati inventati. Indicare in `[[periodi]]` i mesi di ogni
gestione e in `[[retribuzioni]]` anno, gestione, imponibile e settimane. Per la GS serve anche
`aliquota` di computo in percentuale per ogni riga. I mesi comuni contano una volta per il diritto,
ma ciascuna gestione considera i propri imponibili. Le settimane delle righe dello stesso anno e
gestione si sommano e devono corrispondere ai mesi, con arrotondamento all'intero adiacente.

Dall'estratto XML l'aliquota GS si ricava dal riepilogo annuale, `Contributi` diviso `RedditoImponibile`:
quei contributi sono già quelli validi per la pensione. Il montante dell'INPS serve solo da controllo e, se
è diverso da quello del programma, una nota riporta le due cifre. Il programma controlla
le singole righe GS prima di sommarle per anno. Dal primo anno incompleto sospende il
confronto dei montanti progressivi e conserva le segnalazioni precedenti.
Se mancano dati, completare il TOML e
togliere gli anni corretti da `anni_incompleti_cumulo`, `anni_disoccupazione_fpld`, `anni_incompleti_gs` e
`anni_incompleti_autonomi` (artigiani e commercianti).
Se una quota resta incerta, ci sono altre gestioni o periodi GS prima del 1996, controllare il motivo nel resoconto.
Non viene presentata una somma parziale, né in cumulo né in totalizzazione.

Nei casi con periodi espliciti, anche il computo in Gestione Separata
controlla gli anni, le retribuzioni e le settimane di tutte le gestioni.
Se manca un dato o due periodi della stessa gestione si sovrappongono, il resoconto
spiega perché il computo è sospeso. I periodi coincidenti in gestioni diverse sono ammessi.

Per la sola «Disoccupazione» FPLD senza importo fino al 2012 si stima la media settimanale del lavoro nell'anno o nell'ultimo anno utile precedente (art. 8 L. 155/1981).
La tredicesima può alzare la stima. Con il dato INPS correggere l'imponibile annuo nel TOML.

Nel JSON completo consultare `esiti_cumulo`, nella sintesi `esiti_cumulo_totalizzazione`.
Lo stato è `diritto_maturato` se la data è già passata, `diritto_maturabile` se è futura.
Gli esiti con diritto e decorrenza contengono `importo` oppure `motivo_senza_importo`.

### Prospetto PDF su Windows e Linux

Installare l'opzione `pdf` indicata sopra. Su Windows si può scegliere **P** in
`avvia_mariapensioni.bat` per salvare un PDF. Per provare il cumulo scegliere poi **E**.
Su entrambi i sistemi, da terminale, con una cartella di destinazione già esistente:

```sh
mariapensioni calcola esempi/cumulo.toml --data-elaborazione 2026-04-01 --anonimo --pdf "../prospetto.pdf" --sintesi
```

Il PDF si apre con tutte le opzioni in ordine di decorrenza, con maturazione, lordo
mensile, lordo annuo e netto stimato. Le opzioni senza data sono elencate a parte. Seguono le
verifiche e il dettaglio della prima opzione per cui è disponibile un importo.
La tabella iniziale conserva l'ordine delle decorrenze anche quando la prima
prestazione consente di verificare solo il diritto. Il prospetto e la sintesi
per le IA riportano le date di aggiornamento delle tabelle del programma.
Le quote si arrotondano solo per la lettura. Il totale usa
i valori completi. Le pagine aumentano per carriere lunghe o con molti avvisi.
Il programma conserva il formato di risposta scelto anche con `--pdf`. Non sovrascrive
file esistenti. Usare un nome neutro e salvare fuori dal progetto. Anche il prospetto
anonimo contiene retribuzioni e contributi, da custodire con cura.

Per consegnare il prospetto alla persona interessata si possono riportare nome e data
di nascita nella prima pagina. Nel menu rispondere **S** alla domanda, con il solo Invio
il PDF resta anonimo. Da terminale:

```sh
mariapensioni calcola esempi/cumulo.toml --pdf "../prospetto-nominativo.pdf" --dati-anagrafici
```

L'opzione non si può usare con `--anonimo`. Senza `--dati-anagrafici` il PDF non riporta
nome e data di nascita. Per un'IA lo stesso parametro è `dati_anagrafici`, da usare con
`"anonimo": false` e solo se richiesto, perché anche la risposta conterrà i dati della persona.

### Uso da parte di un'IA

Il resoconto a video si apre con le opzioni in ordine di decorrenza, come il PDF.
Per ottenere solo il confronto in JSON usare `--opzioni` o chiedere al server MCP
`"formato": "opzioni"`. Ogni riga riporta la prestazione, la gestione o variante,
la maturazione, la decorrenza e gli importi lordi. Un importo non calcolabile è
`null` con un motivo. La lista `senza_decorrenza` raccoglie gli esiti senza una data.
Una riga con `da_verificare` richiede il controllo degli anni FPLD indicati.
Gli importi sono alternativi. Il totale annuo usa i valori prima dell'arrotondamento
e può quindi differire di qualche centesimo da tredici volte il mensile esposto.

- `--sintesi`: JSON compatto con solo l'essenziale (circa 9 volte più corto del JSON completo),
  così un'IA spende pochi token. Da usare insieme ad `--anonimo`.
- Server MCP: un'IA collegata (Claude o altre) chiama lo strumento `calcola_pensione` con il
  percorso di un caso o di un estratto XML. Il calcolo avviene sul computer; il risultato è
  **anonimo in modo predefinito**. Installazione e avvio:

```
pip install -e ".[mcp,pdf]"
claude mcp add mariapensioni -- mariapensioni-mcp   # esempio per Claude Code
```

Per generare il PDF direttamente, avviare o riavviare il server MCP e passare allo
strumento `calcola_pensione` anche il parametro facoltativo `pdf`. Esempio di argomenti:

```json
{"percorso":"esempi/cumulo.toml","data_elaborazione":"2026-04-01","formato":"sintesi","anonimo":true,"pdf":"../prospetto-ia.pdf"}
```

I percorsi sono locali al server. Se la cartella di avvio è incerta, usare percorsi
assoluti. La risposta JSON include il campo `pdf` con il percorso salvato. Anche le IA
locali senza MCP possono chiamare il comando precedente e leggere il JSON su stdout.
Nel JSON completo il campo `esiti_cumulo[].importo.dettaglio_contributivo` contiene le
righe annuali già calcolate per ogni gestione. La sintesi omette questo dettaglio.

Il caso si descrive in un file di testo: vedi i modelli commentati nella cartella [esempi](esempi).
In alternativa si parte dall'estratto conto contributivo in XML scaricato dal sito INPS:
`importa` crea il file del caso, da controllare e completare (figli, servizio militare, lavoro futuro).
Gli estratti dei propri assistiti vanno tenuti fuori dalla cartella del progetto.

### Estratti XML di dipendenti pubblici

Per una sola cassa civile (CPDEL, CPS, CPI, CPUG o CTPS) il programma legge
`GestioneOFondo` e distingue i periodi utili al diritto da quelli utili alla misura.
Conserva anche i giorni frazionari. Quando un periodo attraversa più anni,
ripartisce il servizio in proporzione ai mesi di calendario, incluse le frazioni di mese.
Controllare la ripartizione se il servizio è discontinuo.

Se mancano dati, usare `importa` e completare il TOML seguendo le note iniziali e gli esempi
[enti locali](esempi/enti_locali.toml) e [Stato](esempi/stato.toml).
L'imponibile di più anni non viene diviso in stipendi presunti. Per la quota A verificare
la base annua dell'ultimo giorno di servizio e le voci accessorie. Se mancano gli imponibili
necessari il programma lascia l'importo vuoto e segnala le soglie che non può verificare.
I casi con più casse pubbliche o cassa sconosciuta richiedono una verifica separata.

### Tipo di simulazione

Le regole cambiano fra privati e autonomi, dipendenti pubblici, militari e polizia. Il programma riconosce il tipo
dall'estratto XML; si può anche sceglierlo, nella finestra (pagina iniziale o colonna di sinistra) o nel terminale:

```
mariapensioni calcola estratto.xml --tipo privato      # oppure pubblico, sicurezza
```

La scelta serve soprattutto a chi ha contributi sia pubblici sia privati: indica quale gestione liquida la pensione.
Le altre gestioni sono elencate a parte. Per un'IA il parametro è `tipo`.

### Militari, polizia e vigili del fuoco

Il programma calcola le date con i requisiti del D.Lgs. 165/1997 (tabella `dati/sicurezza.toml`, con le fonti) e somma
gli aumenti di servizio (un quinto, imbarco e simili) registrati nell'estratto, fino a cinque anni. Se in alcuni anni
l'aumento non è registrato, una nota riporta la data che si avrebbe se spettasse anche per quegli anni.
Il riconoscimento usa le maggiorazioni di servizio: va sempre confermato, insieme al limite di età del grado.
La polizia locale è iscritta alla cassa degli enti locali e segue le regole ordinarie.
Non sono compresi importi, ausiliaria, pensione privilegiata, inidoneità e TFS.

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
