"""Prospetto A4 del risultato già calcolato. Nessuna finestra o risorsa di rete."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path

from . import __version__
from .date_utils import formatta_settimane, servizio_equivalente
from .import_estratto import CASSE_PUBBLICHE
from .simulazione import Risultato

BLU, TESTO, GRIGIO = "#1F3A5F", "#222222", "#5A5A5A"
LINEA, CHIARO = "#C8CDD3", "#F3F5F7"
NORMALE, GRASSETTO = "Helvetica", "Helvetica-Bold"
SOLO_DIRITTO = "Il programma verifica solo il diritto."


def numero(valore, decimali=2):
    return f"{valore:,.{decimali}f}".translate(str.maketrans(",.", ".,"))


def euro(valore):
    return numero(valore) + " €"


@dataclass
class Alternativa:
    nome: str
    gruppo: str
    decorrenza: date
    maturazione: date | None
    mensile: float | None
    motivo: str
    calcoli: tuple
    quote: tuple
    annuo: float | None = None
    opzione: float | None = None
    integrato: float | None = None


def alternative(r):
    voci = []
    for e in r.esiti_cumulo:
        if not e.diritto or not e.decorrenza:
            continue
        i = e.importo
        motivo = e.motivo_senza_importo or SOLO_DIRITTO
        voci.append(Alternativa(
            e.nome, "Periodi di più gestioni", e.decorrenza, e.data_maturazione,
            i.lordo_mensile_13 if i else None, motivo,
            i.dettaglio_contributivo if i else (),
            (("FPLD", i.quota_fpld_annua), ("GS", i.quota_gs_annua)) if i else (),
            i.lordo_annuo if i else None))
    for esiti, computo in ((r.esiti, r.caso.computo_gs), (r.esiti_computo, True)):
        for e in esiti:
            if not e.applicabile or not e.decorrenza or e.esito not in ("maturabile", "già maturato"):
                continue
            gruppo = "Computo GS, confronto" if computo else r.caso.gestione
            quote = [(f"Quota {q.nome}", q.importo_annuo) for q in e.quote_retributive or () if q.settimane]
            if e.calcolo:
                quote.append(("Contributiva", e.calcolo.importo_annuo))
            voci.append(Alternativa(
                e.nome, gruppo, e.decorrenza, e.data_maturazione, e.importo_mensile,
                "Controllare i requisiti e gli avvisi.", (e.calcolo,) if e.calcolo else (), tuple(quote),
                opzione=e.importo_opzione, integrato=e.importo_integrato))
    return sorted(voci, key=lambda a: a.decorrenza)


class Prospetto:
    """Coordinate in punti dal bordo superiore. Ogni sezione gestisce il salto pagina."""

    def __init__(self, r, uscita):
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen.canvas import Canvas

        self.colore = HexColor
        self.larghezza, self.h = A4
        self.c = Canvas(uscita, pagesize=A4)
        self.c.setTitle("mariaPensioni | Prospetto previdenziale")
        self.c.setAuthor("mariaPensioni")
        self.r = r
        self.voci = alternative(r)
        self.n = 0

    def testo(self, x, y, s, pt=10, colore=TESTO, font=NORMALE, destra=False, limite=None):
        c = self.c
        c.setFillColor(self.colore(colore))
        if limite:
            pt = min(pt, pt * limite / max(1, c.stringWidth(s, font, pt)))
        c.setFont(font, pt)
        (c.drawRightString if destra else c.drawString)(x, self.h - y, s)

    def fondo(self, x, y, w, h, colore, raggio=0):
        self.c.setFillColor(self.colore(colore))
        self.c.roundRect(x, self.h - y - h, w, h, raggio, fill=1, stroke=0)

    def pagina(self, sezione, titolo):
        """Intestazione e piè di pagina sobri, uguali su tutti i fogli."""
        if self.n:
            self.c.showPage()
        self.n += 1
        t = self.testo
        t(40, 40, "mariaPensioni", 12, BLU, GRASSETTO)
        t(40, 53, "Dedicato a Maria Linciano", 8.5, GRIGIO)
        t(555, 40, "Prospetto anonimo" if self.r.anonimo else "Simulazione previdenziale", 9, GRIGIO, NORMALE, True)
        t(555, 53, f"Elaborazione del {self.r.ipotesi.data_elaborazione:%d/%m/%Y}", 8.5, GRIGIO, NORMALE, True)
        self.fondo(40, 62, 515, .8, BLU)
        t(40, 92, titolo, 18, BLU, GRASSETTO, limite=515)
        self.fondo(40, 792, 515, .5, LINEA)
        t(40, 808, "mariaPensioni " + __version__, 8.5, GRIGIO)
        t(555, 808, f"Simulazione indicativa - Pagina {self.n}", 8.5, GRIGIO, NORMALE, True)
        self.y = 116
        self.sezione = sezione
        self.titolo = titolo

    def spazio(self, punti):
        if self.y + punti > 781:
            titolo = self.titolo.removesuffix(" (segue)")
            self.pagina(self.sezione, titolo + " (segue)")

    def sezione_breve(self, s, minimo=62):
        self.spazio(minimo)
        self.testo(40, self.y + 10, s, 12, BLU, GRASSETTO, limite=515)
        self.y += 29

    def paragrafo(self, s, colore=GRIGIO, font=NORMALE):
        from reportlab.lib.utils import simpleSplit
        righe = simpleSplit(str(s), font, 10.5, 510)
        if len(righe) <= 6:
            self.spazio(14 * len(righe) + 1)
        for riga in righe:
            self.spazio(16)
            self.testo(40, self.y, riga, 10.5, colore, font, limite=512)
            self.y += 14
        self.y += 3

    def maturazione(self, data):
        if not data:
            return "Da verificare"
        return data.strftime("%m/%Y" if self.r.anonimo else "%d/%m/%Y")

    def intestazione_opzioni(self):
        self.pagina("Quadro comparativo", "Opzioni di pensionamento")
        self.testo(40, 116, "Importi lordi stimati su 13 mensilità, in ordine di decorrenza.", 10.5, GRIGIO)
        self.fondo(40, 136, 515, 28, CHIARO)
        for x, titolo in [(48, "Prestazione e gestione"), (245, "Maturazione"), (319, "Decorrenza"),
                          (459, "Lordo mensile"), (547, "Lordo annuo")]:
            self.testo(x, 154, titolo, 9.5, BLU, GRASSETTO, x > 380)
        self.y = 164

    def riga_opzione(self, a, gruppo, mensile):
        if self.y + 46 > 760:
            self.intestazione_opzioni()
        t, y = self.testo, self.y
        nome = a.nome.removeprefix("Pensione di ").removeprefix("Pensione ")
        t(48, y+19, nome[:1].upper() + nome[1:], 10.5, TESTO, GRASSETTO, limite=188)
        t(48, y+34, gruppo, 9.5, GRIGIO, limite=188)
        t(245, y+19, self.maturazione(a.maturazione), 10, GRIGIO, limite=68)
        t(319, y+19, a.decorrenza.strftime("%d/%m/%Y"), 10.5)
        if mensile is None:
            t(547, y+19, "Non calcolato", 10, GRIGIO, NORMALE, True)
            motivo = SOLO_DIRITTO if a.motivo == SOLO_DIRITTO else "Vedi nota sotto la tabella"
            t(547, y+34, motivo, 9, GRIGIO, NORMALE, True)
        else:
            annuo = a.annuo if a.annuo is not None else mensile * 13
            t(459, y+19, euro(mensile), 10.5, TESTO, NORMALE, True, 76)
            t(547, y+19, euro(annuo), 10.5, TESTO, NORMALE, True, 81)
        self.y += 46
        self.fondo(40, self.y, 515, .55, LINEA)

    def sintesi(self):
        r, t = self.r, self.testo
        self.intestazione_opzioni()
        for a in self.voci:
            self.riga_opzione(a, a.gruppo, a.mensile)
            if a.opzione is not None:
                self.riga_opzione(a, a.gruppo + " • Opzione contributiva", a.opzione)
            if a.integrato is not None:
                self.riga_opzione(a, "Con integrazione se spettante per reddito", a.integrato)
        self.y += 22
        for a in self.voci:
            if a.mensile is None and a.motivo != SOLO_DIRITTO:
                self.paragrafo(f"{a.nome} ({a.gruppo}) — {a.motivo}")
        if self.voci:
            self.paragrafo("Gli importi delle diverse opzioni non si sommano.")
        else:
            self.paragrafo("Da verificare. I dati disponibili non consentono di indicare una decorrenza.")
        # Riportare anche gli esiti senza data, separati dalle decorrenze effettive.
        sospese = []
        for esiti, gruppo in ((r.esiti, r.caso.gestione), (r.esiti_computo, "Computo GS")):
            for e in esiti:
                if e.applicabile and not e.decorrenza and e.esito != "non applicabile":
                    sospese.append((e.nome + " • " + gruppo, e.esito))
        for e in r.esiti_cumulo:
            if not e.decorrenza:
                stato = "Preventivo da richiedere" if e.codice == "ricongiunzione" else e.stato.replace("_", " ")
                sospese.append((e.nome, stato))
        if sospese:
            self.y += 12
            self.sezione_breve("Opzioni senza decorrenza", 55)
            for nome, stato in sospese:
                self.spazio(23)
                t(40, self.y, nome, 10, TESTO, limite=307)
                t(555, self.y, stato[:1].upper() + stato[1:], 10, GRIGIO, NORMALE, True, 198)
                self.y += 21
        self.y += 19
        controlli = [v.titolo for v in r.verifiche if v.domanda]
        if r.esiti_computo or r.caso.computo_gs:
            controlli.insert(0, "Verificare il computo nella Gestione Separata. La scelta è irrevocabile.")
        if r.esiti_cumulo:
            controlli.insert(0, "Confermare la data della domanda e i periodi nelle singole gestioni.")
        controlli += [f"Controllare eventuali periodi mancanti nell'estratto al {r.caso.data_riferimento:%d/%m/%Y}.",
                      "Confermare con l'INPS i requisiti e le ipotesi prima di decidere."]
        controlli = list(dict.fromkeys(controlli))[:5]
        self.sezione_breve("Verifiche prima della domanda", 83 + 17 * len(controlli))
        for j, s in enumerate(controlli, 1):
            self.spazio(18)
            t(40, self.y, f"{j}.", 10, GRIGIO)
            t(56, self.y, s, 10, limite=497)
            self.y += 17
        self.y = max(self.y + 12, 740)
        self.paragrafo(r.avvertenza)

    def dettaglio(self):
        r, t = self.r, self.testo
        self.pagina("Periodi e quote", "Quote e requisiti")
        self.paragrafo(f"Gestione principale {r.caso.gestione}   •   {formatta_settimane(r.caso.settimane_totali)} settimane"
                       f"   •   Estratto al {r.caso.data_riferimento:%d/%m/%Y}", BLU, GRASSETTO)
        if r.caso.gestione in CASSE_PUBBLICHE.values():
            self.paragrafo(f"Servizio equivalente per il diritto: {servizio_equivalente(r.caso.settimane_totali)}.")
        if not self.voci:
            self.paragrafo("Nessuna decorrenza disponibile. Verificare i requisiti e gli avvisi seguenti.")
        if r.esiti_cumulo:
            e = r.esiti_cumulo[0]
            self.paragrafo(f"Periodi distinti in cumulo: {e.mesi_utili} mesi. Mesi sovrapposti: {e.mesi_sovrapposti}.")
            periodi = r.caso.periodi
            if len(periodi) == 2 and not e.mesi_sovrapposti:
                # La barra rappresenta i mesi di calendario dei due intervalli.
                mesi = [(p.al.year-p.dal.year)*12 + p.al.month-p.dal.month+1 for p in periodi]
                self.spazio(55)
                x = 40
                for j, p in enumerate(periodi):
                    w = 512 * mesi[j] / sum(mesi)
                    self.fondo(x, self.y-7, w, 9, "#74869B" if j else BLU, 1)
                    x += w+3
                    t(40+260*j, self.y+19, f"{p.gestione}, {p.dal:%m/%Y} - {p.al:%m/%Y}, {mesi[j]} mesi",
                      10, BLU, GRASSETTO, limite=250)
                self.y += 39
            else:
                for p in periodi:
                    self.paragrafo(f"{p.dal:%m/%Y} - {p.al:%m/%Y}     {p.gestione}, {p.tipo}")
        if self.voci:
            a = self.voci[0]
            self.sezione_breve("Calcolo della prima decorrenza — " + a.nome, 98)
            self.paragrafo(f"Maturazione   {self.maturazione(a.maturazione)}     •     Decorrenza   {a.decorrenza:%d/%m/%Y}")
            if a.mensile is not None:
                for nome, importo in a.quote:
                    self.spazio(25)
                    t(40, self.y, nome, 11, TESTO, GRASSETTO)
                    t(545, self.y, euro(importo) + " annui", 11, BLU, GRASSETTO, True)
                    self.fondo(40, self.y+6, 515, .65, LINEA)
                    self.y += 24
                self.spazio(45)
                self.fondo(40, self.y-10, 515, 38, CHIARO)
                annuo = a.annuo if a.annuo is not None else a.mensile * 13
                t(51, self.y+14, "Totale lordo su 13 mensilità", 11, BLU, GRASSETTO)
                t(543, self.y+14, euro(annuo) + "  /  13  =  " + euro(a.mensile),
                  11, BLU, GRASSETTO, True, 295)
                self.y += 45
                self.paragrafo("Totale calcolato prima di arrotondare le singole quote ai centesimi.")
        self.sezione_breve("Requisiti e alternative")
        for e in r.esiti_cumulo:
            if e.codice == "ricongiunzione":
                self.paragrafo("Per la ricongiunzione chiedere il preventivo all'ente competente.")
                continue
            mesi = f" Mesi utili: {e.mesi_utili} su {e.mesi_richiesti}." if e.mesi_richiesti else ""
            self.paragrafo(f"{e.nome} — {e.stato.replace('_', ' ')}.{mesi}")
            if e.importo:
                for avviso in e.importo.avvisi:
                    self.paragrafo(avviso)
            elif e.diritto is None:
                for nota in e.note:
                    self.paragrafo(nota)
        for esiti, gruppo in ((r.esiti, r.caso.gestione), (r.esiti_computo, "Computo GS")):
            for e in esiti:
                if not e.applicabile or (r.esiti_cumulo and not e.decorrenza and e.esito == "non maturabile"):
                    continue
                requisiti = ", ".join(str(x) for x in (e.requisito_eta, e.requisito_contributi) if x)
                dettaglio = f" Requisiti: {requisiti}." if requisiti else ""
                self.paragrafo(f"{e.nome} ({gruppo}) — {e.esito}.{dettaglio}")
                if not e.decorrenza and e.note:
                    self.paragrafo(e.note[0])
        if r.esiti_computo or r.caso.computo_gs:
            self.paragrafo("Il computo nella Gestione Separata è una scelta irrevocabile.", BLU, GRASSETTO)
        self.sezione_breve("Ipotesi e verifiche")
        self.paragrafo(r.ipotesi.riepilogo())
        gia_mostrati = set()
        for v in r.verifiche:
            if v.domanda or "sospeso" in v.testo:
                self.paragrafo(v.titolo + ", " + v.testo)
                gia_mostrati.add(v.testo)
        for s in r.avvisi:
            if s not in gia_mostrati:
                self.paragrafo(s)

    def intestazione_anni(self):
        self.pagina("Dettaglio annuale", "Contributi anno per anno")
        a = self.voci[0]
        self.paragrafo(f"Quota contributiva della prima decorrenza ({a.decorrenza:%d/%m/%Y}). Importi in euro.")
        for x, nome in [(45, "ANNO"), (96, "FONDO"), (238, "IMPONIBILE"), (304, "ALIQUOTA"),
                        (386, "CONTRIBUTI"), (464, "FATTORE"), (549, "RIVALUTATI")]:
            self.testo(x, 151, nome, 8.5, BLU, GRASSETTO, x > 100)
        self.y = 160

    def anni(self):
        self.intestazione_anni()
        stimati = False
        calcoli = self.voci[0].calcoli
        n = sum(len(q.righe) for q in calcoli)
        # Riservare lo spazio per le fonti quando la carriera occupa quasi una pagina.
        passo = 14 if 25 <= n <= 32 else 16
        for q in calcoli:
            for j, riga in enumerate(q.righe):
                rimaste = len(q.righe) - j
                # Evita di lasciare una o due righe con il totale su una pagina vuota.
                necessari = passo * rimaste + 35 if rimaste <= 8 else passo
                if q is calcoli[-1] and rimaste <= 8:
                    necessari += 135
                if self.y + necessari > 780:
                    self.intestazione_anni()
                if j % 2 == 0:
                    self.fondo(40, self.y, 515, passo, CHIARO)
                stimati |= riga.stimato
                aliquota = numero(riga.aliquota, 4).rstrip("0").rstrip(",") + "%"
                for x, s, w in [(45, str(riga.anno) + (" *" if riga.stimato else ""), 48),
                                (96, riga.gestione, 60), (238, numero(riga.imponibile), 80),
                                (304, aliquota, 61), (386, numero(riga.contributi), 78),
                                (464, numero(riga.fattore, 6), 74), (549, numero(riga.rivalutati), 81)]:
                    self.testo(x, self.y+passo-4, s, 9.5, TESTO, NORMALE, x > 100, w)
                self.y += passo
            if self.y+35 > 780:
                self.intestazione_anni()
            self.fondo(40, self.y, 515, 25, "#E4E9EF")
            self.testo(46, self.y+17, "Montante   " + euro(q.montante), 10, BLU, GRASSETTO)
            self.testo(549, self.y+17, "Coefficiente   " + numero(q.coefficiente, 4) +
                       "%     •     Quota annua   " + euro(q.importo_annuo), 10, BLU, GRASSETTO, True)
            self.y += 30
        self.y += 14
        if stimati:
            self.paragrafo("* Anno con retribuzione futura ipotizzata.")
        self.paragrafo("Il fattore rivaluta i contributi di ogni anno. Gli arrotondamenti della tabella sono solo di lettura.")

    def fonti(self):
        r = self.r
        self.sezione_breve("Norme e fonti", 75)
        norme = dict.fromkeys(e.norma for e in [*r.esiti_cumulo, *r.esiti, *r.esiti_computo]
                              if e.decorrenza and e.norma)
        if norme:
            self.paragrafo("   •   ".join(norme))
        link = {}
        for e in r.esiti_cumulo:
            if e.decorrenza:
                for url in e.fonti:
                    link.setdefault(url, e.nome)
        for e in r.esiti + r.esiti_computo:
            if e.decorrenza and e.fonte_requisiti:
                link.setdefault(e.fonte_requisiti, e.nome)
        collegamenti = []
        for url, nome in link.items():
            if not url.startswith("https://"):
                self.paragrafo(url)
                continue
            collegamenti.append((url, nome))
        for i in range(0, len(collegamenti), 2):
            self.spazio(14)
            for j, (url, nome) in enumerate(collegamenti[i:i+2]):
                x = 40 + j*260
                s = f"{i+j+1}.   {nome} — fonte"
                self.testo(x, self.y, s, 9.5, BLU, GRASSETTO, limite=250)
                w = min(250, self.c.stringWidth(s, GRASSETTO, 9.5))
                self.fondo(x, self.y+2, w, .5, BLU)
                self.c.linkURL(url, (x, self.h-self.y-4, x+w, self.h-self.y+11))
            self.y += 18

    def genera(self):
        self.sintesi()
        self.dettaglio()
        if self.voci and self.voci[0].mensile is not None and self.voci[0].calcoli:
            self.anni()
        self.fonti()
        self.c.save()


def salva_pdf(risultato: Risultato, percorso: str | Path) -> Path:
    """Scrive solo a generazione riuscita. Creazione esclusiva anche con due agenti simultanei."""
    destinazione = Path(percorso).absolute()
    if destinazione.suffix.lower() != ".pdf":
        raise ValueError("Indicare un nuovo file con estensione .pdf.")
    memoria = BytesIO()
    try:
        Prospetto(risultato, memoria).genera()
    except ImportError as errore:
        raise ImportError('Installare le dipendenze PDF con pip install -e ".[pdf]".') from errore
    try:
        fd = os.open(destinazione, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError as errore:
        raise FileExistsError("Il PDF esiste già. Scegliere un altro nome.") from errore
    with os.fdopen(fd, "wb") as file:
        file.write(memoria.getbuffer())
    return destinazione
