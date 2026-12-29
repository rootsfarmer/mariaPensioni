"""Finestra per scrivere i contributi a mano. Le regole stanno in manuale.py."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .date_utils import formatta_data
from .manuale import GESTIONI, TIPI, Persona, Riga, caso_da_righe, in_xml, leggi_data, leggi_numero

COLONNE = ["Dal", "Al", "Gestione", "Tipo", "Settimane", "Retribuzione\ndel periodo", "Contributi versati\n(solo Gestione Separata)"]
AIUTO = ("Copiare le righe dall'estratto conto su carta o in PDF. Nelle date basta anche solo l'anno: dal 2005 al 2010. "
         "La retribuzione è il totale lordo della riga, non quella di un mese. Se le settimane restano vuote, si contano "
         "dalle date, al massimo 52 l'anno: per part-time e lavoro agricolo scrivere quelle dell'estratto.")


def _numero(valore: float) -> str:
    return f"{valore:.2f}".rstrip("0").rstrip(".").replace(".", ",") if valore else ""


class FinestraManuale(QDialog):
    def __init__(self, parent=None, dati: tuple[Persona, list[Riga]] | None = None):
        super().__init__(parent)
        self.setWindowTitle("mariaPensioni - contributi scritti a mano")
        self.resize(1080, 640)
        self.caso = self.dati = None
        tutto = QVBoxLayout(self)
        aiuto = QLabel(AIUTO, wordWrap=True)
        tutto.addWidget(aiuto)

        modulo = QFormLayout()
        self.nome = QLineEdit(placeholderText="facoltativo")
        self.sesso = QComboBox()
        for testo, valore in (("Scegliere", ""), ("Donna", "F"), ("Uomo", "M")):
            self.sesso.addItem(testo, valore)
        self.nascita = QLineEdit(placeholderText="gg/mm/aaaa")
        self.aggiornato = QLineEdit(formatta_data(date.today()))
        self.aggiornato.setToolTip("Il giorno a cui arrivano i contributi scritti, di solito la data dell'estratto.")
        for etichetta, campo in (("Nome", self.nome), ("Sesso", self.sesso), ("Data di nascita", self.nascita),
                                 ("Contributi aggiornati al", self.aggiornato)):
            modulo.addRow(etichetta, campo)
        tutto.addLayout(modulo)

        self.tabella = QTableWidget(0, len(COLONNE))
        self.tabella.setHorizontalHeaderLabels(COLONNE)
        self.tabella.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for col, largo in ((0, 105), (1, 105), (2, 190), (3, 175), (4, 95)):
            self.tabella.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.tabella.setColumnWidth(col, largo)
        tutto.addWidget(self.tabella, 1)
        self.errore = QLabel("", objectName="errore", wordWrap=True)
        tutto.addWidget(self.errore)

        bottoni = QHBoxLayout()
        for testo, azione in (("Aggiungi riga", self.aggiungi), ("Togli riga", self.togli)):
            bottoni.addWidget(self._pulsante(testo, azione))
        bottoni.addStretch()
        for testo, azione in (("Annulla", self.reject), ("Salva dati…", self.scegli_file), ("Calcola", self.calcola)):
            bottoni.addWidget(self._pulsante(testo, azione))
        bottoni.itemAt(bottoni.count() - 1).widget().setObjectName("principale")
        tutto.addLayout(bottoni)

        if dati:
            self._riempi(*dati)
        else:
            self.aggiungi()

    @staticmethod
    def _pulsante(testo, azione) -> QPushButton:
        b = QPushButton(testo, autoDefault=False)  # Invio in una cella non deve premere un pulsante
        b.clicked.connect(lambda: azione())
        return b

    def _riempi(self, persona: Persona, righe: list[Riga]):
        self.nome.setText(persona.nome)
        self.sesso.setCurrentIndex(self.sesso.findData(persona.sesso))
        self.nascita.setText(formatta_data(persona.nascita))
        self.aggiornato.setText(formatta_data(persona.aggiornato_al))
        for r in righe:
            self._scrivi_riga(r)

    def _scrivi_riga(self, r: Riga | None = None, dal: str = "", gestione: str = "FPLD"):
        i = self.tabella.rowCount()
        self.tabella.insertRow(i)
        testi = [dal, "", None, None, "", "", ""] if r is None else [
            formatta_data(r.dal), formatta_data(r.al), None, None, _numero(r.settimane or 0),
            _numero(r.retribuzione), _numero(r.contributi)]
        for col, testo in enumerate(testi):
            if testo is not None:
                self.tabella.setItem(i, col, QTableWidgetItem(testo))
        for col, voci, scelta in ((2, GESTIONI.items(), r.gestione if r else gestione),
                                  (3, ((t, t) for t in TIPI), r.tipo if r else "Lavoro")):
            combo = QComboBox()
            for valore, nome in voci:
                combo.addItem(nome, valore)
            combo.setCurrentIndex(combo.findData(scelta))
            self.tabella.setCellWidget(i, col, combo)

    def aggiungi(self):
        """La riga nuova parte dal giorno dopo la precedente, nella stessa gestione."""
        n, dal, gestione = self.tabella.rowCount(), "", "FPLD"
        if n:
            gestione = self.tabella.cellWidget(n - 1, 2).currentData()
            try:
                dal = formatta_data(leggi_data(self._testo(n - 1, 1), fine=True) + timedelta(days=1))
            except (ValueError, OverflowError):
                pass  # la riga sopra non è ancora completa
        self._scrivi_riga(dal=dal, gestione=gestione)
        self.tabella.setCurrentCell(n, 1 if dal else 0)

    def togli(self):
        if self.tabella.currentRow() >= 0:
            self.tabella.removeRow(self.tabella.currentRow())

    def _testo(self, i: int, col: int) -> str:
        cella = self.tabella.item(i, col)
        return cella.text().strip() if cella else ""

    def leggi(self) -> tuple[Persona, list[Riga]]:
        """Legge i campi. Le righe senza niente di scritto si saltano."""
        def data(testo, nome):
            try:
                return leggi_data(testo)
            except ValueError as errore:
                raise ValueError(f"{nome}: {errore}.") from None

        righe = []
        for i in range(self.tabella.rowCount()):
            testi = [self._testo(i, c) for c in (0, 1, 4, 5, 6)]
            # La data di inizio può essere stata proposta dal programma: da sola non conta.
            if not any(testi[1:]):
                continue
            try:
                righe.append(Riga(
                    leggi_data(testi[0]), leggi_data(testi[1], fine=True), self.tabella.cellWidget(i, 2).currentData(),
                    self.tabella.cellWidget(i, 3).currentData(), leggi_numero(testi[2]) if testi[2] else None,
                    *(leggi_numero(t) if t else 0.0 for t in testi[3:])))
            except ValueError as errore:
                raise ValueError(f"Riga {i + 1}: {errore}.") from None
        return Persona(self.sesso.currentData(), data(self.nascita.text(), "Data di nascita"),
                       data(self.aggiornato.text(), "Contributi aggiornati al"), self.nome.text()), righe

    def calcola(self):
        try:
            dati = self.leggi()
            self.caso = caso_da_righe(*dati)
        except (ValueError, OverflowError) as errore:
            return self.errore.setText(str(errore))
        self.dati = dati
        self.accept()

    def scegli_file(self):
        nome, _ = QFileDialog.getSaveFileName(self, "Salvare i contributi scritti", "contributi.xml", "Contributi (*.xml)")
        if nome:
            self.salva(Path(nome).with_suffix(".xml"))

    def salva(self, percorso: Path) -> bool:
        try:
            percorso.write_bytes(in_xml(*self.leggi()))
        except (OSError, ValueError, OverflowError) as errore:
            self.errore.setText(f"Dati non salvati. {errore}")
            return False
        self.errore.setText(f"Dati salvati in {percorso.name}: si riaprono con «Apri estratto…».")
        return True
