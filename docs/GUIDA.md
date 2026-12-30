# Guida a mariaPensioni

*Dedicato a Maria Linciano*

> Questa stima non ha valore legale.

## La prima volta

1. Fare doppio clic su `avvia_mariapensioni.bat`: si apre la finestra.
2. Trascinare nella finestra l'estratto conto INPS in formato XML. Nessun dato viene inviato in rete.
   Il tipo di simulazione (privati e autonomi, dipendenti pubblici, militari e polizia) è riconosciuto dall'estratto:
   si può sceglierlo prima di aprire il file o cambiarlo dopo, a sinistra. Per militari e polizia ci sono solo le date.
3. Nome e data di nascita restano nascosti, sullo schermo e nel PDF, finché non si toglie la spunta a
   «Nascondi nome e nascita».
4. **Pensioni possibili** mostra tutte le opzioni in ordine di decorrenza, con età, importo lordo e netto stimato.
   Sotto ci sono le quote, il passaggio dal lordo al netto e gli avvisi della pensione scelta.
5. **Confronta con** dice dopo quanti anni si recupera l'attesa di una pensione più alta, con importi lordi e fermi nel tempo.
6. In **Residenza, per il netto** scegliere Regione e Comune. Senza, il netto comprende solo l'IRPEF.
7. **Prova un'ipotesi** simula lavoro futuro, data di fine, retribuzione e inflazione. Il file non cambia.
   Cumulo e totalizzazione usano solo i contributi già presenti.
8. **Da chiedere** elenca le domande per l'assistito, da spuntare. **Controlli** riporta verifiche, ipotesi e limiti.
9. **Contributi** mostra le settimane anno per anno, con gli anni scoperti in evidenza.
10. **Salva PDF** crea il prospetto. **Copia messaggio** prepara un riepilogo semplice, sempre senza nome.

## Senza il file XML

1. Premere **Scrivi a mano…** e indicare sesso, data di nascita e data a cui arrivano i contributi.
2. Copiare le righe dell'estratto conto: periodo, gestione, tipo, settimane e retribuzione. Per un periodo di anni interi
   basta scrivere l'anno, per esempio dal 2005 al 2010.
3. La retribuzione è il totale lordo di tutta la riga. Se le righe sono di più anni, si divide in parti uguali per giorno:
   una riga per ogni anno dà un importo più preciso.
4. Le settimane vuote si contano dalle date. Per part-time e lavoro agricolo scrivere quelle dell'estratto.
5. **Salva dati…** crea un file che si riapre con «Apri estratto…». Contiene i dati della persona: va custodito.

Si possono scrivere contributi da dipendente privato, artigiano, commerciante e Gestione Separata. Per la sola Gestione
Separata e per i dipendenti pubblici da qui non è ancora possibile.

## L'integrazione al minimo

Se la pensione è bassa, l'INPS può aggiungere una somma fino al trattamento minimo. Dipende dai redditi della persona e,
per chi è sposato, anche da quelli del coniuge. Scrivere gli altri redditi annui nella finestra, oppure 0 se non ce ne sono.
Non vanno contati la pensione, la casa in cui si abita, il TFR e gli arretrati.

## Il netto spiegato

Il netto è ciò che resta della pensione dopo le imposte: IRPEF, addizionale regionale e addizionale comunale. Il calcolo
tiene conto della detrazione per redditi da pensione e della soglia di esenzione del Comune.

Vale per un anno intero e per chi ha solo la pensione. Non considera familiari a carico, disabilità, altri redditi,
cessioni del quinto e altre trattenute.

Le addizionali vengono trattenute per la maggior parte nell'anno successivo: nel primo anno di pensione la rata può
essere più alta che negli anni seguenti.

## Domande frequenti

**Il netto è preciso?**
È una stima con le regole 2026, usate anche per le pensioni degli anni successivi finché le tabelle non vengono aggiornate.

**Regione e Comune sono obbligatori?**
No. Servono solo per le addizionali; se mancano, il programma lo scrive accanto al netto.

**Posso fare prove senza rovinare il file?**
Sì. Le ipotesi non modificano l'estratto conto e per ogni pensione si vede la differenza rispetto ai dati del file.

**Il PDF contiene il nome dell'assistito?**
No, finché resta la spunta a «Nascondi nome e nascita».

**Come si avvia su Linux?**
Dalla cartella del progetto con `bash avvia_mariapensioni.sh`. La preparazione iniziale è spiegata nel [README](../README.md).

## Glossario

- **Addizionale regionale e comunale**: imposte che si aggiungono all'IRPEF, con aliquote decise dalla Regione e dal Comune
  di residenza.
- **Coefficiente di trasformazione**: percentuale, legata all'età, che trasforma il montante in pensione annua.
- **Cumulo**: somma gratuitamente i periodi versati in gestioni diverse. La pensione è una sola e ogni gestione calcola la
  propria quota con le sue regole.
- **Decorrenza**: la data da cui la pensione inizia a essere pagata.
- **Estratto conto contributivo**: il documento INPS con i contributi registrati, anno per anno e gestione per gestione.
- **FPLD**: Fondo Pensioni Lavoratori Dipendenti, la gestione INPS dei dipendenti del settore privato.
- **Gestione Separata**: la gestione INPS dei collaboratori e dei professionisti senza una cassa propria.
- **INPS**: Istituto Nazionale della Previdenza Sociale.
- **IRPEF**: l'imposta sul reddito delle persone fisiche, che si paga anche sulle pensioni.
- **Lordo e netto**: il lordo è l'importo prima delle imposte, il netto è ciò che resta dopo averle tolte.
- **Maturazione**: il momento in cui si raggiungono i requisiti per la pensione. La decorrenza può essere successiva.
- **Montante**: la somma dei contributi accantonati e rivalutati nel tempo, su cui si calcola la quota contributiva.
- **Ricongiunzione**: trasferisce i contributi in un'unica gestione, di norma a pagamento.
- **Sistema contributivo**: calcola la pensione sui contributi versati.
- **Sistema misto**: calcola una parte della pensione sulle retribuzioni e una parte sui contributi versati.
- **Totalizzazione**: somma gratuitamente i periodi di gestioni diverse, con regole e date proprie. Ogni gestione paga
  la propria quota.
- **XML**: il formato di file in cui l'INPS permette di scaricare l'estratto conto.
