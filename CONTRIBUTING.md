# Come contribuire a mariaPensioni

Grazie dell'interesse. Il progetto accetta contributi da tutti, ma **ogni modifica viene verificata
e approvata dal responsabile del progetto** (vedi [AUTORI.md](AUTORI.md)) prima di entrare nel
programma. Un calcolo pensionistico sbagliato danneggia persone reali: la verifica è la regola,
non un segno di sfiducia.

## Modi per contribuire

1. **Segnalare un errore di calcolo**: aprire una issue con il modello "Errore di calcolo".
   Indicare il caso (con dati anonimi), il risultato atteso e la norma o circolare di riferimento.
2. **Aggiornare una tabella normativa** (requisiti, coefficienti, tassi, importi): modificare il file
   in `src/mariapensioni/dati/` indicando **sempre la fonte** (legge, decreto, circolare o messaggio INPS).
3. **Scrivere codice**: prima aprire una issue per concordare la modifica, poi la pull request.

## Regole per le pull request

- Una modifica per pull request, piccola e leggibile.
- Ogni valore normativo con la sua fonte; nessun numero "magico" nel codice.
- Ogni nuova regola di calcolo con almeno un test in `tests/`, calcolato a mano e spiegato nei commenti.
- Codice semplice e commentato in italiano: deve poterlo capire chi conosce la previdenza,
  anche senza essere un programmatore.
- **Mai dati reali di assistiti**: niente nomi, codici fiscali, estratti conto. Solo dati inventati.
- Niente materiale di software commerciali (manuali, schermate, tabelle copiate).
- I test devono passare: `python -m pytest`.

## Come vengono verificate

1. I test automatici girano su Windows e Linux a ogni pull request.
2. Il responsabile controlla la norma citata e ricalcola a campione il risultato.
3. Solo dopo la sua approvazione la modifica viene unita. Può chiedere correzioni o rifiutarla.

Chi contribuisce con una modifica accettata viene aggiunto in [AUTORI.md](AUTORI.md).
Contribuendo si accetta che il proprio contributo sia distribuito con licenza EUPL-1.2.

## Preparare l'ambiente

```
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux: source .venv/bin/activate)
pip install -e ".[test]"
python -m pytest
```
