"""Prospetto A4 del risultato già calcolato. Nessuna finestra o risorsa di rete."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path

from . import __version__
from .simulazione import Risultato

BLU, PETROLIO, MENTA, ORO = "#112B48", "#126571", "#97E7E3", "#FFD377"
TESTO, GRIGIO, LINEA, CHIARO, BIANCO = "#193451", "#466075", "#CFDFE4", "#F0F7F7", "#FFFFFF"
NORMALE, GRASSETTO = "Helvetica", "Helvetica-Bold"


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


def alternative(r):
    voci = []
    for e in r.esiti_cumulo:
        if not e.diritto or not e.decorrenza:
            continue
        i = e.importo
        motivo = e.motivo_senza_importo or "Il programma verifica solo il diritto."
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
            gruppo = "Computo GS • confronto" if computo else r.caso.gestione
            quote = [(f"Quota {q.nome}", q.importo_annuo) for q in e.quote_retributive or () if q.settimane]
            if e.calcolo:
                quote.append(("Contributiva", e.calcolo.importo_annuo))
            voci.append(Alternativa(
                e.nome, gruppo, e.decorrenza, e.data_maturazione, e.importo_mensile,
                "Controllare i requisiti e gli avvisi.", (e.calcolo,) if e.calcolo else (), tuple(quote)))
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

    def logo(self):
        c = self.c
        c.setFillColor(self.colore(ORO))
        c.circle(54, self.h - 26, 8, fill=1, stroke=0)
        c.setLineCap(1)
        for colore, spessore in ((BLU, 7), (MENTA, 3.8)):
            c.setStrokeColor(self.colore(colore))
            c.setLineWidth(spessore)
            for x in (40, 54):
                p = c.beginPath()
                p.moveTo(x, self.h - 40)
                p.lineTo(x, self.h - 33)
                p.curveTo(x, self.h - 23, x + 14, self.h - 23, x + 14, self.h - 33)
                p.lineTo(x + 14, self.h - 40)
                c.drawPath(p)
        self.fondo(40, 44, 28, 1.6, ORO)
        self.testo(81, 32, "maria", 17, BIANCO, GRASSETTO)
        self.testo(126, 32, "Pensioni", 17, ORO, GRASSETTO)
        self.testo(81, 47, "Dedicato a Maria Linciano", 9, BIANCO)

    def pagina(self, sezione, titolo):
        if self.n:
            self.c.showPage()
        self.n += 1
        self.fondo(0, 0, self.larghezza, 68, BLU)
        self.logo()
        t = self.testo
        t(555, 30, "PROSPETTO ANONIMO" if self.r.anonimo else "SIMULAZIONE PREVIDENZIALE",
          9, MENTA, GRASSETTO, True)
        t(555, 46, f"Elaborazione del {self.r.ipotesi.data_elaborazione:%d/%m/%Y}", 10, BIANCO, NORMALE, True)
        t(40, 102, f"{self.n:02}    /    {sezione.upper()}", 9, PETROLIO, GRASSETTO)
        t(40, 139, titolo, 26, BLU, "Times-Bold", limite=515)
        self.fondo(40, 792, 515, .65, LINEA)
        t(40, 811, "mariaPensioni    /    " + __version__, 9, PETROLIO, GRASSETTO)
        t(555, 811, f"Simulazione indicativa     •     Pagina {self.n}", 9, GRIGIO, NORMALE, True)
        self.y = 165
        self.sezione = sezione
        self.titolo = titolo

    def spazio(self, punti):
        if self.y + punti > 781:
            titolo = self.titolo.removesuffix(" (segue)")
            self.pagina(self.sezione, titolo + " (segue)")

    def sezione_breve(self, s, minimo=62):
        self.spazio(minimo)
        self.testo(40, self.y + 10, s, 15, BLU, GRASSETTO, limite=515)
        self.y += 33

    def paragrafo(self, s, colore=GRIGIO, font=NORMALE):
        from reportlab.lib.utils import simpleSplit
        righe = simpleSplit(str(s), font, 10.5, 510)
        if len(righe) <= 6:
            self.spazio(15 * len(righe) + 1)
        for riga in righe:
            self.spazio(16)
            self.testo(40, self.y, riga, 10.5, colore, font, limite=512)
            self.y += 15
        self.y += 3

    def maturazione(self, data):
        if not data:
            return "Da verificare"
        return data.strftime("%m/%Y" if self.r.anonimo else "%d/%m/%Y")

    def sintesi(self):
        r, t = self.r, self.testo
        self.pagina("Sintesi", "Quando può iniziare la pensione?")
        prima = self.voci[0] if self.voci else None
        if prima:
            t(40, 165, prima.nome + "   /   " + prima.gruppo, 12, GRIGIO, limite=515)
        else:
            t(40, 165, "I dati disponibili non consentono di indicare una decorrenza.", 12, GRIGIO)
        self.fondo(40, 186, 515, 122, BLU, 12)
        t(59, 213, "PRIMA DECORRENZA", 9, MENTA, GRASSETTO)
        t(59, 250, prima.decorrenza.strftime("%d/%m/%Y") if prima else "Da verificare", 25, BIANCO, GRASSETTO)
        if prima:
            t(59, 278, "Maturazione   " + self.maturazione(prima.maturazione), 10, BIANCO)
        self.fondo(291, 206, 1, 84, "#456279")
        t(313, 213, "LORDO MENSILE STIMATO", 9, MENTA, GRASSETTO)
        if prima and prima.mensile is not None:
            t(313, 250, euro(prima.mensile), 28, ORO, GRASSETTO, limite=225)
            annuo = prima.annuo if prima.annuo is not None else prima.mensile * 13
            t(313, 278, "13 mensilità   /   " + euro(annuo) + " lordi annui", 10, BIANCO, limite=225)
        else:
            t(313, 250, "Non calcolato", 20, ORO, GRASSETTO)
            t(313, 278, "Vedi i motivi nelle pagine successive.", 10, BIANCO)
        self.y = 336
        if prima:
            self.sezione_breve("Alternative in ordine di decorrenza")
            self.paragrafo("Ogni riga descrive una scelta distinta. Gli importi non si sommano.")
            for x, s in [(50, "PRESTAZIONE"), (276, "DECORRENZA"), (382, "LORDO SU 13 MENSILITÀ")]:
                t(x, 401, s, 9, PETROLIO, GRASSETTO)
            self.y = 411
            for j, a in enumerate(self.voci[:5]):
                y = self.y
                if not j:
                    self.fondo(40, y, 515, 43, CHIARO)
                    self.fondo(40, y, 3, 43, PETROLIO)
                nome = a.nome.removeprefix("Pensione di ")
                t(50, y+17, nome[0].upper() + nome[1:], 10.5, BLU, GRASSETTO, limite=216)
                t(50, y+32, a.gruppo, 9, GRIGIO)
                t(276, y+25, a.decorrenza.strftime("%d/%m/%Y"), 11)
                importo = euro(a.mensile) if a.mensile is not None else "Vedi motivo nel dettaglio"
                t(382, y+25, importo, 11, PETROLIO if not j else BLU, GRASSETTO)
                self.y += 43
                self.fondo(40, self.y, 515, .65, LINEA)
            self.y += 24
            if len(self.voci) > 5:
                self.paragrafo("Le altre decorrenze sono indicate nel dettaglio delle alternative.")
        self.sezione_breve("Prima di presentare la domanda")
        controlli = [v.titolo for v in r.verifiche if v.domanda]
        if r.esiti_computo or r.caso.computo_gs:
            controlli.insert(0, "Verificare il computo nella Gestione Separata. La scelta è irrevocabile.")
        if r.esiti_cumulo:
            controlli.insert(0, "Confermare la data della domanda e i periodi nelle singole gestioni.")
        controlli += [f"Controllare eventuali periodi mancanti nell'estratto al {r.caso.data_riferimento:%d/%m/%Y}.",
                      "Confermare con l'INPS i requisiti e le ipotesi prima di decidere."]
        for j, s in enumerate(dict.fromkeys(controlli)):
            if j == 5 or self.y > 718:
                break
            t(40, self.y, f"{j+1:02}", 10, PETROLIO, GRASSETTO)
            t(67, self.y, s, 10.5, TESTO, limite=485)
            self.y += 23
        self.y = 750
        self.paragrafo(r.avvertenza, PETROLIO, GRASSETTO)

    def dettaglio(self):
        r, t = self.r, self.testo
        self.pagina("Periodi e quote", "Dai contributi alla pensione")
        self.paragrafo(f"Gestione principale   {r.caso.gestione}     /     {r.caso.settimane_totali:g} settimane"
                       f"     /     Estratto al {r.caso.data_riferimento:%d/%m/%Y}", PETROLIO, GRASSETTO)
        for a in self.voci:
            if a.mensile is None:
                self.paragrafo(a.nome + " • " + a.motivo, BLU, GRASSETTO)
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
                    self.fondo(x, self.y-7, w, 9, PETROLIO if j else BLU, 2)
                    x += w+3
                    t(40+260*j, self.y+19, f"{p.gestione}   /   {p.dal:%m/%Y} - {p.al:%m/%Y}   /   {mesi[j]} mesi",
                      10, PETROLIO if j else BLU, GRASSETTO, limite=250)
                self.y += 39
            else:
                for p in periodi:
                    self.paragrafo(f"{p.dal:%m/%Y} - {p.al:%m/%Y}     {p.gestione}   /   {p.tipo}")
        if self.voci:
            a = self.voci[0]
            self.sezione_breve("Prima decorrenza   /   " + a.nome, 98)
            self.paragrafo(f"Maturazione   {self.maturazione(a.maturazione)}      /      Decorrenza   {a.decorrenza:%d/%m/%Y}")
            if a.mensile is not None:
                for nome, importo in a.quote:
                    self.spazio(25)
                    t(40, self.y, nome, 11, TESTO, GRASSETTO)
                    t(545, self.y, euro(importo) + " annui", 11, BLU, GRASSETTO, True)
                    self.fondo(40, self.y+6, 515, .65, LINEA)
                    self.y += 24
                self.spazio(45)
                self.fondo(40, self.y-10, 515, 38, CHIARO, 6)
                annuo = a.annuo if a.annuo is not None else a.mensile * 13
                t(51, self.y+14, "Totale lordo su 13 mensilità", 11, PETROLIO, GRASSETTO)
                t(543, self.y+14, euro(annuo) + "  /  13  =  " + euro(a.mensile),
                  14, BLU, GRASSETTO, True, 295)
                self.y += 45
                self.paragrafo("Totale calcolato prima di arrotondare le singole quote ai centesimi.")
        for a in self.voci[5:]:
            valore = euro(a.mensile) if a.mensile is not None else a.motivo
            self.paragrafo(f"{a.nome} • {a.gruppo} • {a.decorrenza:%d/%m/%Y} • {valore}")
        self.sezione_breve("Requisiti e alternative")
        for e in r.esiti_cumulo:
            if e.codice == "ricongiunzione":
                self.paragrafo("Ricongiunzione • Chiedere il preventivo all'ente competente.")
                continue
            mesi = f"{e.mesi_utili} mesi su {e.mesi_richiesti}" if e.mesi_richiesti else e.stato.replace("_", " ")
            self.paragrafo(f"{e.nome}   /   {mesi}   /   {e.stato.replace('_', ' ')}")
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
                requisiti = " • ".join(str(x) for x in (e.requisito_eta, e.requisito_contributi) if x)
                self.paragrafo(f"{gruppo}   /   {e.nome}   /   {e.esito}   /   {requisiti}")
                if not e.decorrenza and e.note:
                    self.paragrafo(e.note[0])
        if r.esiti_computo or r.caso.computo_gs:
            self.paragrafo("Il computo nella Gestione Separata è una scelta irrevocabile.", PETROLIO, GRASSETTO)
        self.sezione_breve("Ipotesi e verifiche")
        for v in r.verifiche:
            if v.domanda or "sospeso" in v.testo:
                self.paragrafo(v.titolo + " • " + v.testo)
        for s in r.avvisi:
            self.paragrafo(s)

    def intestazione_anni(self):
        self.pagina("Dettaglio annuale", "I contributi anno per anno")
        a = self.voci[0]
        self.paragrafo(f"Quota contributiva della prima decorrenza ({a.decorrenza:%d/%m/%Y}). Importi in euro.")
        for x, nome in [(45, "ANNO"), (96, "FONDO"), (238, "IMPONIBILE"), (304, "ALIQUOTA"),
                        (386, "CONTRIBUTI"), (464, "FATTORE"), (549, "RIVALUTATI")]:
            self.testo(x, 193, nome, 8.5, PETROLIO, GRASSETTO, x > 100)
        self.y = 201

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
            self.fondo(40, self.y, 515, 25, PETROLIO)
            self.testo(46, self.y+17, "Montante   " + euro(q.montante), 10, BIANCO, GRASSETTO)
            self.testo(549, self.y+17, "Coefficiente   " + numero(q.coefficiente, 4) +
                       "%     /     Quota annua   " + euro(q.importo_annuo), 10, BIANCO, GRASSETTO, True)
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
                s = f"{i+j+1}.   {nome}   /   Apri la fonte"
                self.testo(x, self.y, s, 9.5, PETROLIO, GRASSETTO, limite=250)
                w = min(250, self.c.stringWidth(s, GRASSETTO, 9.5))
                self.fondo(x, self.y+2, w, .5, PETROLIO)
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
