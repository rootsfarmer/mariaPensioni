"""Finestra di mariaPensioni (PySide6). Mostra i risultati del motore, non contiene regole di calcolo.

Com'è fatta: in alto il nome e i pulsanti; a sinistra l'assistito e le ipotesi; a destra le schede.
Tutto resta sul computer: la finestra non usa la rete.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date
from html import escape
from pathlib import Path
from xml.etree.ElementTree import ParseError

from PySide6.QtCore import QDate, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QGuiApplication, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QCompleter, QDateEdit, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QPlainTextEdit, QPushButton, QRadioButton,
    QScrollArea, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from . import __version__
from .anonimo import anonimizza
from .confronti import VALORE_STIMA, messaggio_per_assistito, spiega_confronto
from .date_utils import eta_in_mesi, formatta_data, formatta_euro, formatta_mesi, settimane_in_anni_mesi
from .finestra_manuale import FinestraManuale
from .grafici import NOMI_FONDI
from .import_estratto import CASSE_PUBBLICHE, TIPI_SIMULAZIONE
from .input_caso import caso_da_dizionario, leggi_caso
from .manuale import rileggi
from .minimo import leggi_redditi
from .modelli import Caso, Ipotesi
from .netto import Residenza, comuni_della_regione, fisco, limiti_netto
from .opzioni import alternative, avvertenza_opzioni, netto_di, senza_decorrenza
from .report_testo import resoconto_testo
from .simulazione import Risultato, simula

# Gli stessi colori del prospetto PDF.
BLU, TESTO, GRIGIO, LINEA, CHIARO = "#1F3A5F", "#222222", "#5A5A5A", "#C8CDD3", "#F3F5F7"
COLORI_GESTIONI = {"FPLD": "#1F3A5F", "ART": "#C9822B", "COM": "#8A5A9E", "GS": "#2F8F83", "EXT": "#8C9299"}
ALTRO_COLORE = "#6F87A6"

STILE = f"""
QWidget {{ background: white; color: {TESTO}; font-size: 11pt; }}
#testata, #testata QLabel {{ background: {BLU}; color: white; }}
#testata #nome {{ font-size: 18pt; font-weight: 600; }}
#lato, #lato QLabel, #lato QCheckBox {{ background: {CHIARO}; }}
#titolo {{ font-size: 12pt; font-weight: 600; color: {BLU}; }}
#grigio {{ color: {GRIGIO}; font-size: 10pt; }}
#errore {{ color: #9A2A1F; }}
#vuota {{ border: 2px dashed {LINEA}; border-radius: 10px; }}
#invito {{ font-size: 17pt; color: {BLU}; }}
#riquadro {{ border: 1px solid {LINEA}; border-radius: 6px; }}
#riquadro QLabel {{ border: none; }}
QPushButton {{ background: white; color: {BLU}; border: 1px solid {BLU}; border-radius: 5px; padding: 6px 14px; }}
QPushButton:hover {{ background: #E4EAF1; }}
QPushButton:disabled {{ color: #8C9299; border-color: {LINEA}; }}
QPushButton#principale {{ background: {BLU}; color: white; }}
QPushButton#principale:hover {{ background: #2C4F7E; }}
QTableWidget {{ border: 1px solid {LINEA}; gridline-color: transparent; outline: 0; }}
QTableWidget::item {{ padding: 2px 6px; border-bottom: 1px solid #E6E9ED; }}
QTableWidget::item:selected {{ background: #E4EAF1; color: {TESTO}; }}
QHeaderView::section {{ background: {CHIARO}; color: {GRIGIO}; border: none; padding: 7px; font-size: 10pt; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINEA}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 8px 16px; color: {GRIGIO}; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ color: {BLU}; font-weight: 600; border-bottom: 3px solid {BLU}; }}
QTextBrowser, QPlainTextEdit, QListWidget {{ border: 1px solid {LINEA}; padding: 6px; }}
"""


def etichetta(testo="", nome="") -> QLabel:
    e = QLabel(testo)
    e.setObjectName(nome)
    e.setWordWrap(True)
    e.setTextFormat(Qt.TextFormat.PlainText)  # i dati del file non diventano mai codice HTML
    return e


class Barra(QWidget):
    """Barra orizzontale: confronta a colpo d'occhio gli importi delle pensioni."""

    def __init__(self, parte: float):
        super().__init__()
        self.parte = parte

    def paintEvent(self, _evento):
        p = QPainter(self)
        larga, alta = self.width() - 16, 12
        y = (self.height() - alta) / 2
        p.fillRect(QRectF(8, y, larga, alta), QColor("#E6E9ED"))
        p.fillRect(QRectF(8, y, larga * self.parte, alta), QColor(BLU))


class GraficoContributi(QWidget):
    """Settimane anno per anno: una colonna per anno, un colore per gestione, chiaro per i figurativi."""

    def __init__(self):
        super().__init__()
        self.anni: dict[int, list] = {}
        self.setMinimumHeight(260)
        self.setMouseTracking(True)

    def imposta(self, contributi):
        self.anni = {}
        for x in contributi:
            self.anni.setdefault(x.anno, []).append(x)
        self.update()

    def _colonna(self) -> float:
        return (self.width() - 50) / (max(self.anni) - min(self.anni) + 1)

    def descrizione(self, anno: int) -> str:
        voci = [f"{NOMI_FONDI.get(x.gestione, x.gestione)}: {x.effettive + x.figurative:.0f} settimane"
                + (f" ({x.figurative:.0f} figurative)" if x.figurative else "") for x in self.anni.get(anno, [])]
        return f"{anno}\n" + ("\n".join(voci) or "Nessun contributo")

    def mouseMoveEvent(self, evento):
        if self.anni:
            anno = min(self.anni) + int((evento.position().x() - 40) // self._colonna())
            self.setToolTip(self.descrizione(anno) if min(self.anni) <= anno <= max(self.anni) else "")

    def paintEvent(self, _evento):
        p = QPainter(self)
        if not self.anni:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nel file non ci sono i contributi anno per anno.")
            return
        base, alto = self.height() - 28, self.height() - 48
        # Con più gestioni nello stesso anno le settimane possono superare 52.
        massimo = max(52, *(sum(x.effettive + x.figurative for x in v) for v in self.anni.values()))
        p.setPen(QColor(LINEA))
        for settimane in (26, 52):
            y = base - alto * settimane / massimo
            p.drawLine(40, int(y), self.width() - 10, int(y))
            p.drawText(QRectF(0, y - 10, 34, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(settimane))
        passo, primo = self._colonna(), min(self.anni)
        for anno in range(primo, max(self.anni) + 1):
            x0, y = 40 + (anno - primo) * passo, float(base)
            if anno not in self.anni:  # anno scoperto: si deve vedere subito
                p.fillRect(QRectF(x0 + 1, base - alto * 52 / massimo, max(passo - 2, 1), alto * 52 / massimo), QColor("#F6E3E0"))
            for x in self.anni.get(anno, []):
                colore = QColor(COLORI_GESTIONI.get(x.gestione, ALTRO_COLORE))
                chiaro = QColor(*((c + 255 * 2) // 3 for c in (colore.red(), colore.green(), colore.blue())))
                for settimane, tinta in ((x.effettive, colore), (x.figurative, chiaro)):
                    h = alto * settimane / massimo
                    y -= h
                    p.fillRect(QRectF(x0 + 1, y, max(passo - 2, 1), h), tinta)
            if anno % 5 == 0:
                p.setPen(QColor(GRIGIO))
                p.drawText(QRectF(x0 - 20, base + 4, passo + 40, 20), Qt.AlignmentFlag.AlignCenter, str(anno))
        p.setPen(QColor(GRIGIO))
        p.drawLine(40, base, self.width() - 10, base)


class Finestra(QMainWindow):
    def __init__(self):
        super().__init__()
        self.caso: Caso | None = None  # com'è nel file: le ipotesi non lo modificano
        self.risultato: Risultato | None = None
        self.voci = []
        self.voci_file = []  # le stesse pensioni senza ipotesi cambiate, per dire la differenza
        self.percorso: Path | None = None
        self.manuale = None  # persona e righe, se i contributi sono stati scritti a mano
        self.tipo_scelto: str | None = None  # tipo di simulazione dell'estratto aperto; None = riconosciuto
        self.setWindowTitle("mariaPensioni - dedicato a Maria Linciano")
        self.resize(1240, 800)
        self.setAcceptDrops(True)
        centro = QWidget()
        righe = QVBoxLayout(centro)
        righe.setContentsMargins(0, 0, 0, 0)
        righe.setSpacing(0)
        righe.addWidget(self._testata())
        self.pagine = QStackedWidget()
        self.pagine.addWidget(self._pagina_vuota())
        self.pagine.addWidget(self._pagina_risultati())
        righe.addWidget(self.pagine, 1)
        self.setCentralWidget(centro)
        self.statusBar().showMessage("I dati restano su questo computer.")
        self.statusBar().addPermanentWidget(QLabel(VALORE_STIMA))  # sempre visibile

    # --- Costruzione delle parti ------------------------------------------------------

    def _pulsante(self, testo, azione, principale=False) -> QPushButton:
        b = QPushButton(testo)
        if principale:
            b.setObjectName("principale")
        b.clicked.connect(lambda: azione())
        return b

    def _testata(self) -> QWidget:
        testata = QFrame(objectName="testata")
        riga = QHBoxLayout(testata)
        riga.setContentsMargins(20, 10, 20, 10)
        titoli = QVBoxLayout()
        titoli.addWidget(etichetta("mariaPensioni", "nome"))
        titoli.addWidget(etichetta(f"dedicato a Maria Linciano  ·  versione {__version__}"))
        riga.addLayout(titoli, 1)
        self.b_ecocert = self._pulsante("Aggiungi ECOCERT…", self.scegli_ecocert)
        self.b_messaggio = self._pulsante("Copia messaggio", self.copia_messaggio)
        self.b_pdf = self._pulsante("Salva PDF…", self.scegli_pdf)
        self.b_ecocert.setToolTip("Controlla le settimane con l'ECOCERT in PDF della stessa persona.")
        self.b_messaggio.setToolTip("Copia un riepilogo semplice, senza nome, da incollare in un messaggio.")
        for b in (self.b_ecocert, self.b_messaggio, self.b_pdf):
            b.setEnabled(False)
            riga.addWidget(b)
        self.b_manuale = self._pulsante("Scrivi a mano…", self.scrivi_a_mano)
        self.b_manuale.setToolTip("Per chi non ha il file XML: si copiano le righe dell'estratto conto su carta o in PDF.")
        riga.addWidget(self.b_manuale)
        riga.addWidget(self._pulsante("Apri estratto…", self.scegli_file))
        return testata

    def _pagina_vuota(self) -> QWidget:
        pagina = QWidget()
        fuori = QVBoxLayout(pagina)
        fuori.setContentsMargins(60, 50, 60, 50)
        zona = QFrame(objectName="vuota")
        dentro = QVBoxLayout(zona)
        dentro.addStretch()
        for testo, nome in (("Trascinare qui l'estratto conto INPS in formato XML", "invito"),
                            ("Il file resta su questo computer: niente viene inviato in rete.", "grigio")):
            e = etichetta(testo, nome)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dentro.addWidget(e)
        dentro.addSpacing(18)
        titolo = etichetta("Che simulazione serve?", "titolo")
        titolo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dentro.addWidget(titolo)
        scelte = QHBoxLayout()
        scelte.addStretch()
        self.scelte_tipo = {}
        for tipo, nome in ((None, "Riconosci dall'estratto (consigliato)"), *TIPI_SIMULAZIONE.items()):
            self.scelte_tipo[tipo] = QRadioButton(nome)
            scelte.addWidget(self.scelte_tipo[tipo])
        self.scelte_tipo[None].setChecked(True)
        scelte.addStretch()
        dentro.addLayout(scelte)
        self.errore = etichetta("", "errore")
        self.errore.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bottoni = QHBoxLayout()
        bottoni.addStretch()
        bottoni.addWidget(self._pulsante("Apri estratto…", self.scegli_file, principale=True))
        bottoni.addWidget(self._pulsante("Scrivi a mano…", self.scrivi_a_mano))
        esempio = Path(__file__).resolve().parents[2] / "esempi" / "sistema_misto.toml"
        if esempio.exists():
            bottoni.addWidget(self._pulsante("Vedi un esempio", lambda: self.apri(esempio)))
        bottoni.addStretch()
        dentro.addSpacing(14)
        dentro.addLayout(bottoni)
        dentro.addWidget(self.errore)
        dentro.addStretch()
        fuori.addWidget(zona)
        return pagina

    def _pagina_risultati(self) -> QWidget:
        pagina = QWidget()
        riga = QHBoxLayout(pagina)
        riga.setContentsMargins(0, 0, 0, 0)
        riga.setSpacing(0)
        riga.addWidget(self._lato())
        self.schede = QTabWidget()
        self.schede.addTab(self._scheda_opzioni(), "Pensioni possibili")
        self.domande = QListWidget()
        self.domande.setWordWrap(True)
        self.schede.addTab(self.domande, "Da chiedere")
        self.controlli = QTextBrowser()
        self.schede.addTab(self.controlli, "Controlli")
        self.schede.addTab(self._scheda_contributi(), "Contributi")
        self.resoconto = QPlainTextEdit(readOnly=True)
        self.resoconto.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.resoconto.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.schede.addTab(self.resoconto, "Resoconto completo")
        contenitore = QVBoxLayout()
        contenitore.setContentsMargins(18, 10, 18, 10)
        contenitore.addWidget(self.schede)
        riga.addLayout(contenitore, 1)
        return pagina

    def _lato(self) -> QWidget:
        lato = QFrame(objectName="lato")
        col = QVBoxLayout(lato)
        col.setContentsMargins(16, 16, 16, 16)
        col.addWidget(etichetta("Assistito", "titolo"))
        self.assistito = etichetta()
        col.addWidget(self.assistito)
        self.nascondi = QCheckBox("Nascondi nome e nascita")
        self.nascondi.setToolTip("Vale per lo schermo e per il PDF.")
        self.nascondi.setChecked(True)
        self.nascondi.toggled.connect(lambda: self.mostra())
        col.addWidget(self.nascondi)
        col.addSpacing(10)

        col.addWidget(etichetta("Tipo di simulazione", "titolo"))
        self.tipo = QComboBox()
        for codice, nome in TIPI_SIMULAZIONE.items():
            self.tipo.addItem(nome, codice)
        self.tipo.setToolTip("Riconosciuto dall'estratto. Cambiarlo se non è quello giusto o se ci sono contributi pubblici e privati.")
        self.tipo.activated.connect(lambda: self._tipo_cambiato())
        col.addWidget(self.tipo)
        self.limite_eta = QSpinBox(minimum=50, maximum=70, prefix="Limite di età del grado: ", suffix=" anni")
        self.limite_eta.setToolTip("Di regola 60 anni, di più per alcuni gradi.")
        self.limite_eta.editingFinished.connect(self._limite_cambiato)
        col.addWidget(self.limite_eta)
        col.addSpacing(10)

        col.addWidget(etichetta("Residenza, per il netto", "titolo"))
        self.regione = QComboBox()
        self.regione.addItem("Regione non indicata", None)
        for nome in fisco()["regionale"]["regioni"]:
            self.regione.addItem(nome, nome)
        self.comune = QComboBox(editable=True, insertPolicy=QComboBox.InsertPolicy.NoInsert)
        # Si può scrivere una parte del nome: l'elenco mostra i Comuni che la contengono.
        self.comune.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.comune.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.comune.lineEdit().editingFinished.connect(self._comune_scritto)
        self.regione.currentIndexChanged.connect(lambda: self._riempi_comuni())
        self.comune.currentIndexChanged.connect(lambda: self._residenza_cambiata())
        col.addWidget(self.regione)
        col.addWidget(self.comune)
        self._riempi_comuni()
        col.addSpacing(14)

        col.addWidget(etichetta("Redditi, per l'integrazione al minimo", "titolo"))
        redditi = QFormLayout()
        redditi.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        # Il valore più basso vuol dire «non indicati», che è diverso da zero.
        self.altri_redditi, self.redditi_coniuge = (self._numero(-500, 10_000_000, 2, " €", 500) for _ in range(2))
        for campo, nome, vuoto in ((self.altri_redditi, "Altri redditi annui", "non indicati"),
                                   (self.redditi_coniuge, "Redditi del coniuge", "senza coniuge o separato")):
            campo.setSpecialValueText(vuoto)
            campo.setValue(campo.minimum())
            campo.setToolTip("Senza la pensione, la casa di abitazione, il TFR e gli arretrati. Scrivere 0 se non ce ne sono.")
            campo.editingFinished.connect(self._redditi_cambiati)
            redditi.addRow(nome, campo)
        col.addLayout(redditi)
        col.addSpacing(14)

        col.addWidget(etichetta("Prova un'ipotesi", "titolo"))
        col.addWidget(etichetta("Non cambia il file: serve a vedere come cambiano date e importi.", "grigio"))
        modulo = QFormLayout()
        modulo.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.lavoro = QComboBox()
        self.lavoro.addItems(["Come nel file", "Lavora fino alla pensione", "Lavora fino al", "Non lavora più"])
        self.fine_lavoro = QDateEdit(calendarPopup=True, displayFormat="dd/MM/yyyy")
        self.lavoro.currentIndexChanged.connect(lambda i: self.fine_lavoro.setEnabled(i == 2))
        self.retribuzione = self._numero(0, 1_000_000, 0, " €", 500)
        self.retribuzione.setToolTip("Lordo annuo previsto per gli anni di lavoro futuri.")
        self.elaborazione = QDateEdit(calendarPopup=True, displayFormat="dd/MM/yyyy")
        self.elaborazione.setToolTip("Data a cui si fa la verifica. Di solito è oggi.")
        self.inflazione = self._numero(-5, 20, 1, " %", 0.1)
        self.inflazione.setToolTip("Aumento annuo dei prezzi usato per gli anni futuri.")
        self.capitalizzazione = self._numero(-5, 20, 1, " %", 0.1)
        self.capitalizzazione.setToolTip("Rivalutazione annua dei contributi per gli anni non ancora pubblicati.")
        for nome, campo in (("Lavoro futuro", self.lavoro), ("Data di fine lavoro", self.fine_lavoro),
                            ("Retribuzione annua futura", self.retribuzione), ("Data della verifica", self.elaborazione),
                            ("Inflazione prevista", self.inflazione), ("Rivalutazione dei contributi", self.capitalizzazione)):
            modulo.addRow(QLabel(nome, objectName="grigio"), campo)
        col.addLayout(modulo)
        bottoni = QHBoxLayout()
        bottoni.addWidget(self._pulsante("Ricalcola", self.calcola, principale=True))
        bottoni.addWidget(self._pulsante("Ripristina", self.ripristina))
        col.addLayout(bottoni)
        self.errore_ipotesi = etichetta("", "errore")
        col.addWidget(self.errore_ipotesi)
        col.addStretch()
        scorrevole = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scorrevole.setWidget(lato)
        scorrevole.setFixedWidth(300)
        return scorrevole

    # --- Residenza --------------------------------------------------------------------

    def _riempi_comuni(self):
        """Cambiata la Regione, l'elenco riparte dai suoi Comuni."""
        self.comune.blockSignals(True)
        self.comune.clear()
        self.comune.addItem("Comune non indicato", None)
        for c in comuni_della_regione(self.regione.currentData()) if self.regione.currentData() else []:
            self.comune.addItem(c.etichetta, c)
        self.comune.setEnabled(self.comune.count() > 1)
        self.comune.blockSignals(False)
        self._residenza_cambiata()

    def _comune_scritto(self):
        """Un testo che non è nell'elenco non vale: si torna all'ultima scelta."""
        i = self.comune.findText(self.comune.currentText().strip(), Qt.MatchFlag.MatchFixedString)
        if i >= 0:
            self.comune.setCurrentIndex(i)
        self.comune.setEditText(self.comune.itemText(self.comune.currentIndex()))

    def residenza(self) -> Residenza | None:
        regione = self.regione.currentData()
        return Residenza(regione, self.comune.currentData()) if regione else None

    def _residenza_cambiata(self):
        """Il lordo non cambia: basta rifare il netto."""
        if self.risultato is not None:
            self.risultato = replace(self.risultato, ipotesi=replace(self.risultato.ipotesi, residenza=self.residenza()))
            self.mostra()

    def redditi(self):
        return leggi_redditi(*(c.value() if c.value() >= 0 else None for c in (self.altri_redditi, self.redditi_coniuge)))

    def _redditi_cambiati(self):
        try:
            cambiati = self.risultato is not None and self.redditi() != self.risultato.ipotesi.redditi
        except ValueError as errore:
            return self.errore_ipotesi.setText(str(errore))
        if cambiati:
            self.calcola()

    def _numero(self, minimo, massimo, decimali, suffisso, passo) -> QDoubleSpinBox:
        n = QDoubleSpinBox(minimum=minimo, maximum=massimo, decimals=decimali, suffix=suffisso, singleStep=passo)
        n.setGroupSeparatorShown(True)
        return n

    def _scheda_opzioni(self) -> QWidget:
        scheda = QWidget()
        col = QVBoxLayout(scheda)
        col.setContentsMargins(0, 10, 0, 0)
        self.avvertenza = etichetta("", "grigio")
        col.addWidget(self.avvertenza)
        self.tabella = QTableWidget(0, 7)
        self.tabella.setHorizontalHeaderLabels(["Pensione", "Decorrenza", "Età", "Lordo al mese", "Lordo annuo", "Netto al mese", ""])
        for n, testo in ((3, "Per 13 mensilità."), (5, "Stima per 13 mensilità. Le condizioni sono scritte sopra la tabella.")):
            self.tabella.horizontalHeaderItem(n).setToolTip(testo)
        self.tabella.verticalHeader().hide()
        self.tabella.setShowGrid(False)
        self.tabella.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabella.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tabella.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        testa = self.tabella.horizontalHeader()
        testa.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        testa.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        testa.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.tabella.setColumnWidth(6, 100)
        self.tabella.horizontalHeaderItem(0).setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for n in (3, 4, 5):
            self.tabella.horizontalHeaderItem(n).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # Un nome lungo va a capo: l'altezza delle righe segue la larghezza della colonna.
        testa.sectionResized.connect(lambda *_: self._altezza_righe())
        self.tabella.itemSelectionChanged.connect(self.mostra_dettaglio)
        col.addWidget(self.tabella, 3)

        riquadro = QFrame(objectName="riquadro")
        sotto = QVBoxLayout(riquadro)
        self.nome_dettaglio = etichetta("", "titolo")
        sotto.addWidget(self.nome_dettaglio)
        self.dettaglio = QTextBrowser()
        self.dettaglio.setStyleSheet("border: none;")
        sotto.addWidget(self.dettaglio, 1)
        riga = QHBoxLayout()
        riga.addWidget(QLabel("Confronta con"))
        self.confronta = QComboBox()
        self.confronta.currentIndexChanged.connect(lambda: self.mostra_confronto())
        riga.addWidget(self.confronta, 1)
        sotto.addLayout(riga)
        self.esito_confronto = etichetta()
        sotto.addWidget(self.esito_confronto)
        col.addWidget(riquadro, 2)
        return scheda

    def _scheda_contributi(self) -> QWidget:
        scheda = QWidget()
        col = QVBoxLayout(scheda)
        col.addWidget(etichetta("Settimane di contributi per anno", "titolo"))
        self.legenda = QLabel()
        self.legenda.setWordWrap(True)
        col.addWidget(self.legenda)
        self.grafico = GraficoContributi()
        col.addWidget(self.grafico, 1)
        self.scoperti = etichetta("", "grigio")
        col.addWidget(self.scoperti)
        return scheda

    # --- Apertura dei file ------------------------------------------------------------

    def dragEnterEvent(self, evento):
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dropEvent(self, evento):
        file = [Path(u.toLocalFile()) for u in evento.mimeData().urls() if u.isLocalFile()]
        # Prima l'estratto, poi l'eventuale ECOCERT trascinato insieme.
        for f in sorted(file[:2], key=lambda f: f.suffix.lower() == ".pdf"):
            if f.suffix.lower() == ".pdf":
                self.aggiungi_ecocert(f)
            else:
                self.apri(f)

    def scegli_file(self):
        nome, _ = QFileDialog.getOpenFileName(self, "Aprire l'estratto conto", "", "Estratto INPS o caso (*.xml *.toml)")
        if nome:
            self.apri(Path(nome))

    def apri(self, percorso: Path, tipo: str | None = None):
        """Senza un tipo vale la scelta della pagina iniziale, che per il file dopo torna su «riconosci»."""
        xml = percorso.suffix.lower() == ".xml"
        if tipo is None and xml:
            tipo = next(t for t, scelta in self.scelte_tipo.items() if scelta.isChecked())
        try:
            caso = leggi_caso(percorso, tipo)
            manuale = rileggi(percorso) if percorso.suffix.lower() == ".xml" else None
        except (OSError, ValueError, TypeError, ParseError) as errore:
            return self._errore_apertura(f"Estratto non aperto. {errore}")
        self._persona_nuova()
        self.scelte_tipo[None].setChecked(True)
        self._nuovo_caso(caso, percorso, manuale, tipo)

    def _tipo_cambiato(self):
        """Rilegge lo stesso estratto con l'altro tipo: la persona non cambia, quindi redditi e Comune restano."""
        try:
            caso = leggi_caso(self.percorso, self.tipo.currentData())
        except (OSError, ValueError, TypeError, ParseError) as errore:
            self._mostra_tipo()
            return self._errore_apertura(str(errore))
        self._nuovo_caso(caso, self.percorso, self.manuale, self.tipo.currentData())

    def _mostra_tipo(self):
        pubblico = self.caso.gestione in CASSE_PUBBLICHE.values()
        tipo = "sicurezza" if self.caso.comparto_sicurezza else "pubblico" if pubblico else "privato"
        self.tipo.setCurrentIndex(self.tipo.findData(tipo))
        # Un caso TOML o scritto a mano ha già il suo tipo.
        self.tipo.setEnabled(self.percorso.suffix.lower() == ".xml" and self.manuale is None)
        self.limite_eta.setVisible(self.caso.comparto_sicurezza)

    def _limite_cambiato(self):
        if self.risultato is not None and self.limite_eta.value() != self.risultato.caso.limite_eta:
            self.calcola()

    def _persona_nuova(self):
        # Un altro file può essere di un'altra persona: la Regione resta, Comune e redditi si indicano di nuovo.
        self.comune.setCurrentIndex(0)
        for campo in (self.altri_redditi, self.redditi_coniuge):
            campo.setValue(campo.minimum())

    def scrivi_a_mano(self):
        """Se il caso aperto è stato scritto a mano si riparte dalle sue righe, per correggerle."""
        if self.caso is None and (self.scelte_tipo["pubblico"].isChecked() or self.scelte_tipo["sicurezza"].isChecked()):
            return self.errore.setText("Per i dipendenti pubblici serve l'estratto in XML: a mano si scrivono solo "
                                       "i contributi di privati, autonomi e Gestione Separata.")
        scheda = FinestraManuale(self, self.manuale)
        if scheda.exec():
            self.usa_dati_manuali(scheda)

    def usa_dati_manuali(self, scheda: FinestraManuale):
        if self.manuale is None:
            self._persona_nuova()
        # Il percorso senza .xml tiene spento l'ECOCERT, che ha bisogno del file salvato.
        self._nuovo_caso(scheda.caso, Path("contributi scritti a mano"), scheda.dati)

    def _errore_apertura(self, testo):
        # Il caso già aperto resta al suo posto.
        (self.errore_ipotesi if self.caso else self.errore).setText(testo)

    def _nuovo_caso(self, caso: Caso, percorso: Path, manuale=None, tipo: str | None = None):
        precedente = self.caso, self.percorso, self.risultato, self.manuale, self.tipo_scelto
        self.caso, self.percorso, self.manuale, self.tipo_scelto = caso, percorso, manuale, tipo
        self.b_manuale.setText("Correggi i dati…" if manuale else "Scrivi a mano…")
        self._campi_iniziali()
        if self.calcola():
            self.voci_file = alternative(self.risultato)
            self.errore.setText("")
            self.b_ecocert.setEnabled(percorso.suffix.lower() == ".xml")
            self.b_messaggio.setEnabled(True)
            self.b_pdf.setEnabled(True)
            self.pagine.setCurrentIndex(1)
            self.schede.setCurrentIndex(0)
        else:
            testo = self.errore_ipotesi.text()
            self.caso, self.percorso, self.risultato, self.manuale, self.tipo_scelto = precedente
            self.b_manuale.setText("Correggi i dati…" if self.manuale else "Scrivi a mano…")
            if self.caso:
                self._campi_iniziali()
            self._errore_apertura(testo)

    def scegli_ecocert(self):
        nome, _ = QFileDialog.getOpenFileName(self, "Aprire l'ECOCERT della stessa persona", "", "ECOCERT (*.pdf)")
        if nome:
            self.aggiungi_ecocert(Path(nome))

    def aggiungi_ecocert(self, pdf: Path):
        if self.percorso is None or self.percorso.suffix.lower() != ".xml":
            return self._errore_apertura("Aprire prima l'estratto conto in XML della stessa persona.")
        from .ecocert import applica_ecocert, leggi_ecocert
        from .import_estratto import caso_da_estratto
        try:
            dati, note = caso_da_estratto(self.percorso, self.tipo_scelto)
            applica_ecocert(dati, note, leggi_ecocert(pdf))
            caso = caso_da_dizionario(dati)
        except (OSError, ValueError, TypeError, ParseError, ImportError) as errore:
            return self._errore_apertura(f"ECOCERT non usato: {errore}")
        caso.note_importazione = note
        self._nuovo_caso(caso, self.percorso, self.manuale, self.tipo_scelto)
        self.statusBar().showMessage("ECOCERT letto: controllare le note nella scheda Controlli.")

    # --- Ipotesi e calcolo ------------------------------------------------------------

    def _campi_iniziali(self):
        """Riporta i campi a sinistra ai valori del file."""
        oggi = QDate.currentDate()
        self._mostra_tipo()
        self.limite_eta.setValue(self.caso.limite_eta)
        self.lavoro.setCurrentIndex(0)
        fine = self.caso.data_cessazione
        self.fine_lavoro.setDate(QDate(fine.year, fine.month, fine.day) if fine else oggi)
        self.fine_lavoro.setEnabled(False)
        self.retribuzione.setValue(self.caso.retribuzione_annua_futura)
        self.elaborazione.setDate(oggi)
        self.inflazione.setValue(100 * Ipotesi.inflazione_futura)
        self.capitalizzazione.setValue(100 * Ipotesi.tasso_capitalizzazione_futuro)

    def ripristina(self):
        self._campi_iniziali()
        self.calcola()

    def _caso_ipotizzato(self) -> Caso:
        cambi = {}
        # Il campo mostra l'importo senza centesimi: si usa solo se l'operatore lo ha cambiato davvero.
        if round(self.caso.retribuzione_annua_futura) != self.retribuzione.value():
            cambi["retribuzione_annua_futura"] = self.retribuzione.value()
        if self.caso.comparto_sicurezza:
            cambi["limite_eta"] = self.limite_eta.value()
        scelta = self.lavoro.currentIndex()
        if scelta in (1, 2):
            cambi["data_cessazione"] = self.fine_lavoro.date().toPython() if scelta == 2 else None
            cambi["settimane_annue_future"] = self.caso.settimane_annue_future or 52.0
        elif scelta == 3:
            cambi.update(settimane_annue_future=0.0, retribuzione_annua_futura=0.0)
        return replace(self.caso, **cambi)

    def calcola(self) -> bool:
        if self.caso is None:
            return False
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ipotesi = Ipotesi.da_percentuali(self.capitalizzazione.value(), self.inflazione.value(),
                                             self.elaborazione.date().toPython())
            self.risultato = simula(self._caso_ipotizzato(), replace(ipotesi, residenza=self.residenza(), redditi=self.redditi()))
        except OverflowError:
            self.errore_ipotesi.setText("Valori fuori intervallo: controllare date, importi e percentuali.")
            return False
        except ValueError as errore:
            self.errore_ipotesi.setText(str(errore))
            return False
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.errore_ipotesi.setText("")
        self.mostra()
        return True

    # --- Risultati --------------------------------------------------------------------

    def visibile(self) -> Risultato:
        """Con la casella attiva tutto ciò che si vede o si salva passa dalla versione anonima."""
        return anonimizza(self.risultato) if self.nascondi.isChecked() else self.risultato

    def mostra(self):
        if self.risultato is None:
            return
        r, vero = self.visibile(), self.risultato
        self.voci = alternative(r)
        righe = [formatta_mesi(vero.eta_alla_elaborazione_mesi)] if r.anonimo else [
            r.caso.nome, f"nascita {formatta_data(r.caso.data_nascita)}, {formatta_mesi(vero.eta_alla_elaborazione_mesi)}"]
        righe += [f"Gestione principale: {NOMI_FONDI.get(r.caso.gestione, r.caso.gestione)}",
                  f"Contributi: {r.caso.settimane_totali:.0f} settimane ({settimane_in_anni_mesi(r.caso.settimane_totali)})"]
        self.assistito.setText("\n".join(righe))
        self._riempi_tabella(vero.caso.data_nascita)
        con_importo = any(v.mensile is not None for v in self.voci)
        self.avvertenza.setText(avvertenza_opzioni(self.voci, r) + (
            " " + r.ipotesi.spiega_netto() if con_importo else ""))
        self._riempi_domande(r)
        self._riempi_controlli(r)
        self._riempi_contributi(r)
        self.resoconto.setPlainText(resoconto_testo(r))

    def _riempi_tabella(self, nascita: date):
        massimo = max((v.mensile for v in self.voci if v.mensile is not None), default=0) or 1
        self.confronta.blockSignals(True)
        self.confronta.clear()
        self.confronta.addItem("scegliere un'altra pensione", None)
        self.tabella.setRowCount(0)
        for i, v in enumerate(self.voci):
            self.tabella.insertRow(i)
            segni = [s for s, vale in (("prima data utile", i == 0), ("importo più alto", v.mensile == massimo))
                     if vale and len(self.voci) > 1]
            annuo = v.lordo_annuo(v.mensile) if v.mensile is not None else None
            # "Computo GS, confronto" e simili distinguono due righe con lo stesso nome.
            for col, testo in enumerate(["\n".join((v.nome, "  ·  ".join([v.gruppo, *segni]))), formatta_data(v.decorrenza),
                                         f"{eta_in_mesi(nascita, v.decorrenza) // 12} anni",
                                         formatta_euro(v.mensile) if annuo is not None else "da calcolare",
                                         formatta_euro(annuo) if annuo is not None else "",
                                         self._netto_mensile(v)]):
                cella = QTableWidgetItem(testo)
                if col in (3, 5) and annuo is not None:
                    carattere = cella.font()
                    carattere.setBold(True)
                    cella.setFont(carattere)
                if col >= 3:
                    cella.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tabella.setItem(i, col, cella)
            if annuo is not None:
                self.tabella.setCellWidget(i, 6, Barra(max(v.mensile, 0) / massimo))
            self.confronta.addItem(f"{v.nome}, {v.gruppo}, dal {formatta_data(v.decorrenza)}", i)
        # Le larghezze definitive ci sono solo dopo che Qt ha disposto la tabella.
        QTimer.singleShot(0, self._altezza_righe)
        self.confronta.blockSignals(False)
        if self.voci:
            self.tabella.selectRow(0)
        self.mostra_dettaglio()

    def _netto_mensile(self, v) -> str:
        netto = self._netto(v) if v.mensile is not None else None
        return formatta_euro(netto.mensile) if netto else ""

    def _netto(self, v):
        return netto_di(self.risultato, v, v.mensile)

    def _altezza_righe(self):
        largo = self.tabella.columnWidth(0) - 24
        for i in range(self.tabella.rowCount()):
            cella = self.tabella.item(i, 0)
            if cella:
                testo = self.tabella.fontMetrics().boundingRect(0, 0, max(largo, 150), 1000,
                                                                Qt.TextFlag.TextWordWrap, cella.text())
                self.tabella.setRowHeight(i, testo.height() + 16)

    def mostra_dettaglio(self):
        i = self.tabella.currentRow()
        if not 0 <= i < len(self.voci):
            self.nome_dettaglio.setText("Nessuna pensione con una data" if self.risultato else "")
            self.dettaglio.setPlainText("Vedere la scheda Controlli: spiega che cosa manca.")
            return self.mostra_confronto()
        v = self.voci[i]
        self.nome_dettaglio.setText(v.nome)
        righe = [f"Decorrenza <b>{formatta_data(v.decorrenza)}</b>"]
        for testo, valore in (("Con l'opzione per il calcolo contributivo", v.opzione),
                              ("Con l'integrazione al minimo" + ("" if v.redditi_noti else ", se spetta per reddito"), v.integrato)):
            if valore is not None:
                righe.append(f"{testo}: <b>{formatta_euro(valore)}</b> al mese")
        if v.mensile is None:
            righe.append("Importo non calcolato. " + escape(v.motivo))
        elif v.quote:
            righe.append("Da dove viene l'importo annuo:<table cellpadding='3'>" + "".join(
                f"<tr><td>{escape(nome)}</td><td align='right'><b>{formatta_euro(valore)}</b></td></tr>"
                for nome, valore in v.quote) + "</table>")
        if v.mensile is not None and (n := self._netto(v)):
            righe.append(f"Dal lordo al netto stimato: {formatta_euro(n.lordo_annuo)} meno IRPEF {formatta_euro(n.irpef)}, "
                         f"regionale {formatta_euro(n.regionale)}, comunale {formatta_euro(n.comunale)} = "
                         f"<b>{formatta_euro(n.annuo)}</b> l'anno, <b>{formatta_euro(n.mensile)}</b> al mese. {limiti_netto()}")
        if differenza := self._differenza_dal_file(v):
            righe.append(escape(differenza))
        if v.da_verificare:
            righe.append(escape(self.risultato.avviso_stima_ordinaria()))
        if v.avvisi:
            righe.append("Da sapere:<ul>" + "".join(f"<li>{escape(a)}</li>" for a in v.avvisi) + "</ul>")
        self.dettaglio.setHtml("<br>".join(righe))
        self.mostra_confronto()

    def _differenza_dal_file(self, v) -> str:
        """Effetto dell'ipotesi provata a sinistra. Vuoto se non cambia niente."""
        prima = next((x for x in self.voci_file if (x.nome, x.gruppo) == (v.nome, v.gruppo)), None)
        if prima is None:
            return "Con i dati del file questa pensione non aveva una data." if self.voci_file else ""
        parti = []
        if v.decorrenza != prima.decorrenza:
            parti.append(f"decorrenza dal {formatta_data(prima.decorrenza)} al {formatta_data(v.decorrenza)}")
        if None not in (v.mensile, prima.mensile) and abs(v.mensile - prima.mensile) >= 0.01:
            segno = "+" if v.mensile > prima.mensile else "-"
            parti.append(f"{segno}{formatta_euro(abs(v.mensile - prima.mensile))} al mese")
        return "Rispetto ai dati del file: " + ", ".join(parti) + "." if parti else ""

    def mostra_confronto(self):
        i, j = self.tabella.currentRow(), self.confronta.currentData()
        testo = ""
        if j is not None and 0 <= i < len(self.voci):
            testo = ("È la pensione già selezionata: sceglierne un'altra." if i == j else
                     spiega_confronto(self.voci[i], self.voci[j], self.risultato.caso.data_nascita))
        self.esito_confronto.setText(testo)

    def _riempi_domande(self, r: Risultato):
        """Le domande diventano un elenco da spuntare mentre si parla con l'assistito."""
        self.domande.clear()
        for v in (v for v in r.verifiche if v.domanda):
            voce = QListWidgetItem(f"{v.titolo}\n{v.testo}" + (f"\n{v.norma}" if v.norma else ""))
            voce.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            voce.setCheckState(Qt.CheckState.Unchecked)
            self.domande.addItem(voce)
        self.schede.setTabText(1, f"Da chiedere ({self.domande.count()})")

    def _riempi_controlli(self, r: Risultato):
        def sezione(titolo, voci):
            voci = list(voci)
            return f"<h3 style='color:{BLU}'>{titolo}</h3><ul>" + "".join(
                f"<li style='margin-bottom:7px'>{v}</li>" for v in voci) + "</ul>" if voci else ""

        self.schede.setTabText(2, f"Controlli ({sum(not v.domanda for v in r.verifiche) + len(r.avvisi)})")
        self.controlli.setHtml(
            sezione("Controlli da fare", (f"<b>{escape(v.titolo)}</b><br>{escape(v.testo)}"
                                         + (f"<br><span style='color:{GRIGIO}'>{escape(v.norma)}</span>" if v.norma else "")
                                         for v in r.verifiche if not v.domanda))
            + sezione("Pensioni senza una data", (f"<b>{escape(nome)}</b>: {escape(stato)}"
                                                  + (f". {escape(motivo)}" if motivo else "")
                                                  for nome, stato, motivo in senza_decorrenza(r)))
            + sezione("Ipotesi e limiti del calcolo", map(escape, r.avvisi)) + f"<p>{escape(r.avvertenza)}</p>")

    def _riempi_contributi(self, r: Risultato):
        contributi = r.caso.contributi_per_anno
        self.grafico.imposta(contributi)
        gestioni = list(dict.fromkeys(x.gestione for x in contributi))
        voci = [(COLORI_GESTIONI.get(g, ALTRO_COLORE), NOMI_FONDI.get(g, g)) for g in gestioni]
        if contributi:
            voci += [("#F6E3E0", "anno senza contributi")]
        self.legenda.setText(" &nbsp; ".join(f"<span style='color:{c}'>■</span> {escape(n)}" for c, n in voci)
                             + (" &nbsp; (tinta chiara: figurativi)" if contributi else ""))
        anni = {x.anno for x in contributi}
        vuoti = [str(a) for a in range(min(anni), max(anni) + 1) if a not in anni] if anni else []
        self.scoperti.setText(f"Anni senza contributi: {', '.join(vuoti)}. Chiedere di servizio militare, maternità, "
                              "lavoro all'estero o periodi non registrati." if vuoti else "")

    # --- Uscite -----------------------------------------------------------------------

    def copia_messaggio(self):
        QGuiApplication.clipboard().setText(messaggio_per_assistito(
            alternative(anonimizza(self.risultato)),
            # Con altri redditi il netto della sola pensione non sarebbe vero.
            None if self.altri_redditi.value() > 0 else self.residenza()))
        self.statusBar().showMessage("Messaggio copiato, senza nome: incollarlo e rileggerlo prima di inviarlo.")

    def scegli_pdf(self):
        nome, _ = QFileDialog.getSaveFileName(self, "Salvare il prospetto", "prospetto pensione.pdf", "PDF (*.pdf)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if nome:
            self.salva(Path(nome))

    def salva(self, percorso: Path) -> bool:
        from .prospetto import salva_pdf
        r = self.visibile()
        try:
            salva_pdf(r, percorso, dati_anagrafici=not r.anonimo)
        except (OSError, ValueError, ImportError) as errore:
            self.statusBar().showMessage(f"PDF non salvato. {errore}")
            return False
        self.statusBar().showMessage(f"PDF {'senza' if r.anonimo else 'con'} nome e nascita salvato in {percorso}")
        return True


def avvia(percorso: str | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    prepara(app)
    finestra = Finestra()
    finestra.show()
    if percorso:
        finestra.apri(Path(percorso))
    return app.exec()


def prepara(app: QApplication):
    """Stesso aspetto su Windows e Linux, sempre chiaro: i colori sono scelti per lo sfondo bianco."""
    app.setStyle("Fusion")
    chiara = QPalette(QColor("#D5DAE0"))  # da qui Fusion ricava i bordi delle caselle
    chiara.setColor(QPalette.ColorRole.Base, QColor("white"))
    chiara.setColor(QPalette.ColorRole.Highlight, QColor(BLU))
    app.setPalette(chiara)
    app.setStyleSheet(STILE)
    app.setApplicationName("mariaPensioni")
    logo = Path(__file__).resolve().parents[2] / "docs" / "logo.svg"
    if logo.exists():
        app.setWindowIcon(QIcon(str(logo)))


def main() -> int:
    """Avvio senza la finestra nera del terminale (comando mariapensioni-finestra)."""
    return avvia(sys.argv[1] if len(sys.argv) > 1 else None)


if __name__ == "__main__":
    raise SystemExit(main())
