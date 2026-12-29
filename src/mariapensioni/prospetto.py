"""Prospetto A4 del risultato già calcolato. Nessuna finestra o risorsa di rete."""
from __future__ import annotations

import os
import unicodedata
from io import BytesIO
from pathlib import Path

from . import __version__
from .date_utils import formatta_settimane, servizio_equivalente
from .import_estratto import CASSE_PUBBLICHE
from .netto import fisco, limiti_netto
from .opzioni import (
    SOLO_DIRITTO, alternative, avvertenza_opzioni, gruppo_principale, netto_di, righe_opzioni, senza_decorrenza,
)
from .simulazione import Risultato

BLU, TESTO, GRIGIO = "#1F3A5F", "#222222", "#5A5A5A"
LINEA, CHIARO = "#C8CDD3", "#F3F5F7"
NORMALE, GRASSETTO = "Helvetica", "Helvetica-Bold"


def numero(valore, decimali=2):
    return f"{valore:,.{decimali}f}".translate(str.maketrans(",.", ".,"))


def euro(valore):
    return numero(valore) + " €"


def nome_stampabile(nome):
    """I caratteri del PDF coprono l'alfabeto occidentale. Una č diventa c, una è resta è."""
    def lettera(x):
        try:
            x.encode("cp1252")
            return x
        except UnicodeEncodeError:
            semplice = unicodedata.normalize("NFKD", x)[0]
            if semplice == x or not semplice.isascii():
                raise ValueError("Il nome contiene caratteri non disponibili nel PDF. "
                                 "Scriverlo in caratteri latini.") from None
            return semplice

    # NFC unisce lettera e accento quando arrivano separati.
    nome = " ".join(unicodedata.normalize("NFC", nome or "").split()) or "Non indicato"
    return "".join(lettera(x) for x in nome)


class Prospetto:
    """Coordinate in punti dal bordo superiore. Ogni sezione gestisce il salto pagina."""

    def __init__(self, r, uscita, dati_anagrafici=False):
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen.canvas import Canvas

        self.colore = HexColor
        self.larghezza, self.h = A4
        self.c = Canvas(uscita, pagesize=A4)
        self.c.setTitle("mariaPensioni | Prospetto previdenziale")
        self.c.setAuthor("mariaPensioni")
        self.r = r
        self.dati_anagrafici = dati_anagrafici
        self.voci = alternative(r)
        # La prima decorrenza può avere solo il diritto, senza un importo calcolato.
        self.voce_dettaglio = next((v for v in self.voci if v.mensile is not None), None)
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
        y = 116
        if self.dati_anagrafici and self.n == 1:
            self.riquadro_anagrafico()
            y += 58
        self.testo(40, y, "Importi stimati su 13 mensilità, in ordine di decorrenza.", 10.5, GRIGIO)
        self.fondo(40, y+20, 515, 28, CHIARO)
        for x, titolo in [(48, "Prestazione e gestione"), (216, "Maturazione"), (284, "Decorrenza"),
                          (416, "Lordo mese"), (484, "Lordo annuo"), (549, "Netto mese")]:
            self.testo(x, y+38, titolo, 9.5, BLU, GRASSETTO, x > 380)
        self.y = y + 48

    def riquadro_anagrafico(self):
        """Solo su richiesta e solo nella prima pagina."""
        from reportlab.lib.utils import simpleSplit

        self.c.setStrokeColor(self.colore(LINEA))
        self.c.setLineWidth(.8)
        self.c.rect(40, self.h - 148, 515, 42, fill=0, stroke=1)
        self.testo(52, 121, "Nominativo", 8.5, GRIGIO)
        self.testo(424, 121, "Data di nascita", 8.5, GRIGIO)
        self.testo(424, 138, f"{self.r.caso.data_nascita:%d/%m/%Y}", 11.5, TESTO, GRASSETTO)
        # Un nome molto lungo va su due righe, senza scendere a caratteri illeggibili.
        nome = nome_stampabile(self.r.caso.nome)
        righe, corpo = [nome], 11.5
        if self.c.stringWidth(nome, GRASSETTO, 9) > 350:
            righe, corpo = simpleSplit(nome, GRASSETTO, 8.5, 350), 8.5
        if len(righe) > 2 or any(self.c.stringWidth(s, GRASSETTO, 8.5) > 350 for s in righe):
            raise ValueError("Il nome è troppo lungo per il riquadro del PDF.")
        for y, riga in zip([138] if len(righe) == 1 else [132.5, 143], righe):
            self.testo(52, y, riga, corpo, TESTO, GRASSETTO, limite=350)

    def riga_opzione(self, a, gruppo, mensile):
        if self.y + 46 > 760:
            self.intestazione_opzioni()
        t, y = self.testo, self.y
        nome = a.nome.removeprefix("Pensione di ").removeprefix("Pensione ")
        t(48, y+19, nome[:1].upper() + nome[1:], 10.5, TESTO, GRASSETTO, limite=162)
        t(48, y+34, gruppo, 9.5, GRIGIO, limite=162)
        t(216, y+19, self.maturazione(a.maturazione), 10, GRIGIO, limite=62)
        t(284, y+19, a.decorrenza.strftime("%d/%m/%Y"), 10.5)
        if mensile is None:
            t(547, y+19, "Non calcolato", 10, GRIGIO, NORMALE, True)
            motivo = SOLO_DIRITTO if a.motivo == SOLO_DIRITTO else "Vedi nota sotto la tabella"
            t(547, y+34, motivo, 9, GRIGIO, NORMALE, True)
        else:
            annuo = a.lordo_annuo(mensile)
            t(416, y+19, euro(mensile), 10.5, TESTO, NORMALE, True, 70)
            t(484, y+19, euro(annuo), 10.5, TESTO, NORMALE, True, 62)
            netto = netto_di(self.r, a, mensile)
            t(549, y+19, euro(netto.mensile) if netto else "-", 10.5, TESTO, GRASSETTO, True, 58)
            if a.da_verificare:
                t(547, y+34, "Stima da verificare", 9, BLU, GRASSETTO, True)
        self.y += 46
        self.fondo(40, self.y, 515, .55, LINEA)

    def sintesi(self):
        r, t = self.r, self.testo
        self.intestazione_opzioni()
        for voce, gruppo, mensile in righe_opzioni(self.voci):
            self.riga_opzione(voce, gruppo, mensile)
        self.y += 16
        if r.anni_fpld_da_verificare:
            self.paragrafo(r.avviso_stima_ordinaria(), BLU, GRASSETTO)
        for a in self.voci:
            if a.mensile is None and a.motivo != SOLO_DIRITTO:
                self.paragrafo(f"{a.nome} ({a.gruppo}) — {a.motivo}")
            if a.avvisi:
                self.paragrafo(f"{a.nome} — " + " ".join(a.avvisi))
        self.paragrafo(avvertenza_opzioni(self.voci, r))
        if any(mensile is not None for _, _, mensile in righe_opzioni(self.voci)):
            self.paragrafo(r.ipotesi.spiega_netto())
        # Riportare anche gli esiti senza data, separati dalle decorrenze effettive.
        sospese = list(senza_decorrenza(r))
        if sospese:
            self.y += 6
            self.sezione_breve("Opzioni senza decorrenza", 55)
            for nome, stato, motivo in sospese:
                self.spazio(62 if motivo else 23)
                t(40, self.y, nome, 10, TESTO, limite=307)
                t(555, self.y, stato[:1].upper() + stato[1:], 10, GRIGIO, NORMALE, True, 198)
                self.y += 19
                if motivo:
                    self.paragrafo(motivo)
        self.y += 10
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
            self.paragrafo(f"Periodi distinti di tutte le gestioni: {e.mesi_utili} mesi. Mesi sovrapposti: {e.mesi_sovrapposti}.")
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
        a = self.voce_dettaglio
        if a is not None:
            self.sezione_breve("Prima opzione con importo — " + a.nome, 118 + 24 * len(a.quote))
            self.paragrafo(f"{a.gruppo}   •   Maturazione {self.maturazione(a.maturazione)}"
                           f"   •   Decorrenza {a.decorrenza:%d/%m/%Y}")
            if a.da_verificare:
                self.paragrafo(r.avviso_stima_ordinaria(), BLU, GRASSETTO)
            for nome, importo in a.quote:
                self.spazio(25)
                t(40, self.y, nome, 11, TESTO, GRASSETTO)
                t(545, self.y, euro(importo) + " annui", 11, BLU, GRASSETTO, True)
                self.fondo(40, self.y+6, 515, .65, LINEA)
                self.y += 24
            self.spazio(65)
            self.fondo(40, self.y-10, 515, 38, CHIARO)
            annuo = a.lordo_annuo(a.mensile)
            t(51, self.y+14, "Totale lordo su 13 mensilità", 11, BLU, GRASSETTO)
            t(543, self.y+14, euro(annuo) + "  /  13  =  " + euro(a.mensile),
              11, BLU, GRASSETTO, True, 295)
            self.y += 45
            self.paragrafo("Totale calcolato prima di arrotondare le singole quote ai centesimi.")
            n = netto_di(r, a, a.mensile)
            if n:
                self.paragrafo(f"Netto stimato: {euro(annuo)} meno IRPEF {euro(n.irpef)}, addizionale regionale "
                               f"{euro(n.regionale)} e comunale {euro(n.comunale)} = {euro(n.annuo)} l'anno, "
                               f"{euro(n.mensile)} al mese per 13 mensilità. {limiti_netto()}")
        self.sezione_breve("Requisiti e alternative")
        for e in r.esiti_cumulo:
            if e.codice == "ricongiunzione":
                self.paragrafo("Per la ricongiunzione chiedere il preventivo all'ente competente.")
                continue
            mesi = f" Mesi utili: {e.mesi_utili} su {e.mesi_richiesti}." if e.mesi_richiesti else ""
            self.paragrafo(f"{e.nome} — {e.stato.replace('_', ' ')}.{mesi}")
            if e.diritto is None:
                for nota in e.note:
                    self.paragrafo(nota)
        for esiti, gruppo in ((r.esiti, gruppo_principale(r)), (r.esiti_computo, "Computo GS")):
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
        self.aggiornamenti()

    def aggiornamenti(self):
        from reportlab.lib.utils import simpleSplit

        per_data = {}
        for nome, data in self.r.aggiornamenti_tabelle.items():
            per_data.setdefault(data, []).append(nome)
        per_data.setdefault(fisco()["aggiornato"], []).append("imposte per il netto")
        if not per_data:
            return
        righe = [(data, simpleSplit("  •  ".join(nomi), NORMALE, 9.5, 429))
                 for data, nomi in sorted(per_data.items())]
        self.sezione_breve("Aggiornamento delle tabelle", 29 + sum(14 * len(v) + 4 for _, v in righe))
        for data, nomi in righe:
            self.spazio(14)
            self.testo(40, self.y, data.strftime("%d/%m/%Y"), 9.5, BLU, GRASSETTO)
            for riga in nomi:
                self.spazio(14)
                self.testo(122, self.y, riga, 9.5, GRIGIO, limite=430)
                self.y += 14
            self.y += 4

    def intestazione_anni(self):
        self.pagina("Dettaglio annuale", "Contributi anno per anno")
        a = self.voce_dettaglio
        self.testo(40, 116, f"{a.nome}   •   {a.gruppo}   •   {a.decorrenza:%d/%m/%Y}   •   Importi in euro",
                   10, GRIGIO, limite=515)
        for x, nome in [(45, "ANNO"), (96, "FONDO"), (238, "IMPONIBILE"), (304, "ALIQUOTA"),
                        (386, "CONTRIBUTI"), (464, "FATTORE"), (549, "RIVALUTATI")]:
            self.testo(x, 151, nome, 8.5, BLU, GRASSETTO, x > 100)
        self.y = 160

    def anni(self):
        self.intestazione_anni()
        stimati = False
        calcoli = self.voce_dettaglio.calcoli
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
        if self.voce_dettaglio and self.voce_dettaglio.calcoli:
            self.anni()
        self.fonti()
        self.c.save()


def salva_pdf(risultato: Risultato, percorso: str | Path, dati_anagrafici: bool = False) -> Path:
    """Scrive solo a generazione riuscita. Creazione esclusiva anche con due agenti simultanei.

    `dati_anagrafici`: aggiunge nome e data di nascita alla prima pagina.
    """
    if dati_anagrafici and risultato.anonimo:
        raise ValueError("Il prospetto anonimo non può contenere nome e data di nascita.")
    destinazione = Path(percorso).absolute()
    if destinazione.suffix.lower() != ".pdf":
        raise ValueError("Indicare un nuovo file con estensione .pdf.")
    memoria = BytesIO()
    try:
        Prospetto(risultato, memoria, dati_anagrafici).genera()
    except ImportError as errore:
        raise ImportError('Installare le dipendenze PDF con pip install -e ".[pdf]".') from errore
    try:
        fd = os.open(destinazione, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError as errore:
        raise FileExistsError("Il PDF esiste già. Scegliere un altro nome.") from errore
    with os.fdopen(fd, "wb") as file:
        file.write(memoria.getbuffer())
    return destinazione
