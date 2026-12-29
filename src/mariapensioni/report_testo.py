"""Resoconto della simulazione in testo semplice e in JSON."""

from __future__ import annotations

import json
import textwrap
from dataclasses import asdict
from datetime import date

from . import __version__
from .date_utils import (
    formatta_data, formatta_euro, formatta_mese, formatta_mesi, formatta_settimane,
    servizio_equivalente, settimane_in_anni_mesi,
)
from .grafici import grafici_situazione
from .import_estratto import CASSE_PUBBLICHE, NOMI_FONDI
from .netto import fisco
from .opzioni import alternative, avvertenza_opzioni, netto_di, righe_opzioni, senza_decorrenza
from .simulazione import Risultato

LARGHEZZA_RIGA = 110  # le righe più lunghe vanno a capo, così si leggono in ogni finestra


def _a_capo(riga: str) -> list[str]:
    """Spezza una riga lunga mantenendo il rientro (le righe a capo rientrano di 2 spazi)."""
    if len(riga) <= LARGHEZZA_RIGA:
        return [riga]
    rientro = " " * (len(riga) - len(riga.lstrip()))
    return textwrap.wrap(riga, LARGHEZZA_RIGA, initial_indent="", subsequent_indent=rientro + "  ",
                         break_on_hyphens=False) or [riga]


def _numero(valore: float, decimali: int = 2) -> str:
    testo = f"{valore:,.{decimali}f}"
    return testo.replace(",", "X").replace(".", ",").replace("X", ".")


# Il nome del programma compare in testa e in fondo a ogni resoconto (e nel JSON):
# è il segno di riconoscimento di mariaPensioni, da non togliere.
NOME_PROGRAMMA = "mariaPensioni"
DEDICA = "dedicato a Maria Linciano"
# Donazioni: solo nell'aiuto del programma e nel README, MAI nei resoconti o nel JSON,
# che vanno agli assistiti (un test lo controlla).
LINK_DONAZIONI = "https://www.paypal.me/dentexita"


def firma() -> str:
    return f"{NOME_PROGRAMMA} {__version__} — {DEDICA}"


def _scrivi_esiti(a, esiti, r: Risultato, dettaglio: bool) -> None:
    """Scrive gli esiti delle prestazioni (requisiti, date, importo, quote, note)."""
    for e in esiti:
        a(f"  {e.nome} — {e.esito.upper()}")
        a(f"    Norma: {e.norma}")
        if not e.applicabile:
            for n in e.note:
                a(f"    {n}")
            a("")
            continue
        a(f"    Requisiti: età {e.requisito_eta}; contributi {e.requisito_contributi}")
        if e.fonte_requisiti:
            a(f"    Fonte requisiti: {e.fonte_requisiti}")
        if e.data_maturazione:
            # nel resoconto anonimo solo mese e anno: il giorno farebbe risalire alla nascita
            maturazione = formatta_mese(e.data_maturazione) if r.anonimo else formatta_data(e.data_maturazione)
            a(f"    Maturazione: {maturazione}    Decorrenza: {formatta_data(e.decorrenza)}")
        if e.importo_mensile is not None:
            a(f"    Importo lordo mensile (13 mensilità): {formatta_euro(e.importo_mensile)}")
        if e.soglia_importo is not None:
            a(f"    Soglia di importo richiesta: {formatta_euro(e.soglia_importo)}")
        for q in e.quote_retributive or []:
            a(f"    Quota {q.nome}: {_numero(q.anni, 1)} anni, media rivalutata "
              f"{formatta_euro(q.retribuzione_media)} -> {formatta_euro(q.importo_annuo)} l'anno "
              f"({formatta_euro(q.importo_annuo / 13)} al mese)")
        if e.calcolo is not None:
            k = e.calcolo
            if e.quote_retributive:
                a(f"    Quota C (contributiva): {formatta_euro(k.importo_mensile)} al mese")
            a(f"    Montante: {formatta_euro(k.montante)}    Età alla decorrenza: {k.eta_testo}"
              f"    Coefficiente: {_numero(k.coefficiente, 3)}%")
        for n in e.note:
            a(f"    - {n}")
        if dettaglio and e.calcolo is not None:
            a("    Montante anno per anno:")
            a("      Anno   Imponibile     Aliq.   Contributi   Fattore    Rivalutati")
            for x in e.calcolo.righe:
                a(f"      {x.anno}{'*' if x.stimato else ' '} {_numero(x.imponibile):>12} {_numero(x.aliquota):>7}"
                  f" {_numero(x.contributi):>12} {x.fattore:9.6f} {_numero(x.rivalutati):>13}"
                  # con il computo si indica la gestione degli anni che vengono da un'altra
                  f"{'  ' + x.gestione if x.gestione != r.caso.gestione else ''}")
            a("      (* anno con retribuzione futura ipotizzata)")
        a("")


def _scrivi_esiti_cumulo(a, r: Risultato) -> None:
    titolo = ("GESTIONE AUTONOMA" if any(e.codice.startswith("autonoma") for e in r.esiti_cumulo)
              else "CUMULO") + " E TOTALIZZAZIONE"
    a(titolo if any(e.importo for e in r.esiti_cumulo) else f"{titolo} (solo diritto, senza importi)")
    for e in r.esiti_cumulo:
        stato = e.stato.replace("all_ente", "all'ente").replace("_", " ").upper()
        a(f"  {e.nome} — {stato}")
        if e.codice == "ricongiunzione":
            a("    Per conoscere l'onere, chiedere il costo all'ente competente.")
            a("")
            continue
        a(f"    Mesi utili: {formatta_mesi(e.mesi_utili)}")
        if e.mesi_richiesti is not None:
            a(f"    Mesi richiesti: {formatta_mesi(e.mesi_richiesti)}")
        if e.mesi_sovrapposti:
            a(f"    Mesi sovrapposti conteggiati una sola volta: {e.mesi_sovrapposti}")
        if e.data_maturazione:
            maturazione = formatta_mese(e.data_maturazione) if r.anonimo else formatta_data(e.data_maturazione)
            a(f"    Maturazione: {maturazione}    Decorrenza: {formatta_data(e.decorrenza)}")
        if e.importo:
            i = e.importo
            for q in i.quote:
                sistema = "retributivo fino al 2011, poi contributivo" if q.sistema == "retributivo" else q.sistema
                a(f"    Quota {q.nome} ({sistema}) — {formatta_euro(q.annua)} lordi annui")
            dove = {"totalizzazione": "in totalizzazione", "autonoma": "nella gestione autonoma"}.get(
                e.codice.split("_")[0], "in cumulo")
            a(f"    Totale lordo {dove} — {formatta_euro(i.lordo_annuo)} annui, "
              f"{formatta_euro(i.lordo_mensile_13)} mensili su 13 mensilità")
            for avviso in i.avvisi:
                a(f"    - {avviso}")
        elif e.motivo_senza_importo:
            a(f"    Importo non calcolato. {e.motivo_senza_importo}")
        a(f"    Norma: {e.norma}")
        for nota in e.note:
            a(f"    - {nota}")
        for fonte in e.fonti:
            a(f"    Fonte: {fonte}")
        a("")


def _quadro_opzioni(r: Risultato) -> list[str]:
    righe = ["OPZIONI DI PENSIONAMENTO"]
    voci = alternative(r)
    if voci:
        righe.append("  Importi su 13 mensilità. Il netto è una stima.")
        righe.append("  Decorrenza    Lordo al mese    Lordo annuo  Netto al mese    Prestazione e gestione")
    for voce, gruppo, mensile in righe_opzioni(voci):
        if mensile is None:
            importi = f"{'Non calcolato':>14}  {'-':>13}  {'-':>13}"
        else:
            annuo = voce.lordo_annuo(mensile)
            netto = netto_di(r, voce, mensile)
            importi = f"{formatta_euro(mensile):>14}  {formatta_euro(annuo):>13}  {formatta_euro(netto.mensile) if netto else '-':>13}"
        nome = voce.nome.removeprefix("Pensione di ").removeprefix("Pensione ")
        nome = nome[:1].upper() + nome[1:]
        if gruppo != "Periodi di più gestioni":
            nome += " • " + gruppo.removesuffix(", confronto")
        prefisso = f"  {formatta_data(voce.decorrenza)}  {importi}    "
        righe.extend(textwrap.wrap(nome, LARGHEZZA_RIGA, initial_indent=prefisso,
                                   subsequent_indent=" " * len(prefisso)))
        if mensile is None:
            righe.append(f"    {voce.motivo}")
        for avviso in voce.avvisi:
            righe.append(f"    {avviso}")
    if r.anni_fpld_da_verificare:
        righe.append("  " + r.avviso_stima_ordinaria())
    righe.append("  " + avvertenza_opzioni(voci, r))
    if any(mensile is not None for _, _, mensile in righe_opzioni(voci)):
        righe.append("  " + r.ipotesi.spiega_netto(completo=True))
    sospese = list(senza_decorrenza(r))
    if sospese:
        righe.append("  Senza decorrenza")
        for nome, stato, motivo in sospese:
            righe.append(f"    {nome} — {stato}")
            if motivo:
                righe.append(f"      {motivo}")
    return righe


def resoconto_testo(r: Risultato, dettaglio: bool = False) -> str:
    c = r.caso
    righe: list[str] = []
    a = righe.append

    a("=" * 72)
    a(f"  {NOME_PROGRAMMA} {__version__}  ·  {DEDICA}")
    a("=" * 72)
    a("SIMULAZIONE PENSIONE" + (" — resoconto senza dati anagrafici" if r.anonimo else ""))
    a(f"Data di elaborazione: {formatta_data(r.ipotesi.data_elaborazione)}")
    a("")
    righe.extend(_quadro_opzioni(r))
    a("")
    a("POSIZIONE")
    sesso = "uomo" if c.sesso == "M" else "donna"
    eta = formatta_mesi(r.eta_alla_elaborazione_mesi)
    if r.anonimo:
        a(f"  Assistito: dati anagrafici omessi ({sesso}), {eta} alla data di elaborazione")
    else:
        a(f"  Assistito: {c.nome} ({sesso}), nato/a il {formatta_data(c.data_nascita)}, {eta}")
    nome_gestione = c.gestione if c.gestione == "FPLD" else f"{NOMI_FONDI.get(c.gestione, c.gestione)} ({c.gestione})"
    a(f"  Gestione: {nome_gestione}    Primo contributo: {formatta_data(c.primo_contributo)}"
      f"    Sistema: {c.sistema}")
    durata = (servizio_equivalente(c.settimane_totali) if c.gestione in CASSE_PUBBLICHE.values()
              else settimane_in_anni_mesi(c.settimane_totali))
    a(f"  Settimane al {formatta_data(c.data_riferimento)}: {formatta_settimane(c.settimane_totali)} "
      f"({durata}), di cui figurative {formatta_settimane(c.settimane_figurative)}")
    if c.data_cessazione:
        a(f"  Cessazione dell'attività ipotizzata: {formatta_data(c.data_cessazione)}")
    elif c.settimane_annue_future <= 0:
        a("  Nessun contributo ipotizzato dopo la data dell'estratto")
    else:
        a("  Attività lavorativa ipotizzata fino alla decorrenza della pensione")
    a("")
    # Prima dell'analisi, i grafici della situazione attuale (gestioni, requisiti, anni).
    righe.extend(grafici_situazione(r))
    a("VERIFICA DEL DIRITTO")
    _scrivi_esiti(a, r.esiti, r, dettaglio)
    if r.esiti_cumulo:
        _scrivi_esiti_cumulo(a, r)
    if r.esiti_computo:
        a("CON IL COMPUTO NELLA GESTIONE SEPARATA (confronto)")
        a("  Tutti i contributi, anche delle altre gestioni, calcolati con il contributivo nella Gestione "
          "Separata (art. 3 DM 282/1996). Scelta irrevocabile.")
        if r.esiti_cumulo:
            a("  Per il confronto con le quote del cumulo consultare la sezione precedente.")
        else:
            a(f"  Attenzione: il calcolo qui sopra comprende solo la gestione {r.caso.gestione}. Senza computo i "
              "contributi delle altre gestioni darebbero in più una quota con il cumulo o una pensione "
              "supplementare, non ancora calcolate (versione 0.5): il confronto degli importi va fatto con cautela.")
        a("")
        _scrivi_esiti(a, r.esiti_computo, r, dettaglio)
    if r.verifiche:
        a("VERIFICHE DA FARE")
        for v in r.verifiche:
            prefisso = "DOMANDA — " if v.domanda else ""
            a(f"  - {prefisso}{v.titolo}: {v.testo}")
            if v.norma:
                a(f"    Norma: {v.norma}")
        a("")
    a("IPOTESI E LIMITI DEL CALCOLO")
    a(f"  - {r.ipotesi.riepilogo()}")
    for v in r.avvisi:
        a(f"  - {v}")
    a("")
    a("TABELLE NORMATIVE AGGIORNATE AL")
    for nome, d in r.aggiornamenti_tabelle.items():
        a(f"  {nome}: {formatta_data(d)}")
    a(f"  imposte per il netto stimato: {formatta_data(fisco()['aggiornato'])}")
    a("")
    a(r.avvertenza)
    a("")
    a(f"— {firma()} —")
    return "\n".join(pezzo for riga in righe for pezzo in _a_capo(riga))


def _serializza(valore):
    if isinstance(valore, date):
        return valore.isoformat()
    raise TypeError(f"Tipo non serializzabile: {type(valore)}")


def resoconto_json(r: Risultato) -> str:
    dati = {"programma": {"nome": NOME_PROGRAMMA, "versione": __version__, "dedica": DEDICA}}
    dati.update(asdict(r))
    # Il JSON completo resta uguale se residenza e redditi non sono indicati.
    residenza = r.ipotesi.residenza
    dati["ipotesi"].pop("residenza")
    redditi = dati["ipotesi"].pop("redditi")
    if redditi:
        # Nel risultato anonimo si dice solo che i redditi sono stati usati.
        dati["ipotesi"]["redditi"] = "indicati" if r.anonimo else redditi
    if residenza:
        dati["ipotesi"]["residenza"] = {"regione": residenza.regione,
                                        "comune": residenza.comune.etichetta if residenza.comune else None}
    if not r.anni_fpld_da_verificare:
        dati.pop("anni_fpld_da_verificare")
    for campo in ("anni_incompleti_cumulo", "anni_disoccupazione_fpld", "anni_incompleti_gs",
                  "anni_incompleti_autonomi"):
        if not dati["caso"][campo]:
            dati["caso"].pop(campo)
    for esito in dati.get("esiti_cumulo", []):
        for campo in ("importo", "motivo_senza_importo"):
            if esito[campo] is None:
                del esito[campo]
    # Mantiene invariato il JSON storico quando il caso non contiene periodi di cumulo.
    if not r.esiti_cumulo:
        dati.pop("esiti_cumulo", None)
    if not r.caso.periodi:
        for campo in ("periodi", "pensione_diretta", "ricongiunzione_accettata", "data_domanda_ricongiunzione"):
            dati["caso"].pop(campo, None)
    if r.anonimo:
        # solo anno e mese della maturazione: il giorno farebbe risalire alla data di nascita
        for e in dati["esiti"] + dati["esiti_computo"]:
            if e["data_maturazione"]:
                e["data_maturazione"] = e["data_maturazione"].strftime("%Y-%m")
        for e in dati.get("esiti_cumulo", []):
            if e["data_maturazione"]:
                e["data_maturazione"] = e["data_maturazione"].strftime("%Y-%m")
    return json.dumps(dati, default=_serializza, ensure_ascii=False, indent=2)
