"""Finestra del programma, senza aprirla sullo schermo. Solo dati INVENTATI."""

import os
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mariapensioni import finestra as modulo  # noqa: E402
from mariapensioni.input_caso import leggi_caso  # noqa: E402
from mariapensioni.modelli import Ipotesi  # noqa: E402
from mariapensioni.opzioni import alternative  # noqa: E402
from mariapensioni.simulazione import simula  # noqa: E402

ESEMPI = Path(__file__).parents[1] / "esempi"
NOME = "Persona Inventata"


@pytest.fixture
def finestra(tmp_path):
    app = QApplication.instance() or QApplication([])
    modulo.prepara(app)
    f = modulo.Finestra()
    testo = (ESEMPI / "sistema_misto.toml").read_text(encoding="utf-8")
    righe = [f'nome = "{NOME}"' if r.startswith("nome") else r for r in testo.splitlines()]
    f.file = tmp_path / "caso.toml"
    f.file.write_text("\n".join(righe), encoding="utf-8")
    yield f
    f.close()


def tutto_il_testo(f):
    tabella = [f.tabella.item(i, j).text() for i in range(f.tabella.rowCount()) for j in range(6)]
    domande = [f.domande.item(i).text() for i in range(f.domande.count())]
    return "\n".join([f.assistito.text(), f.controlli.toPlainText(), f.resoconto.toPlainText(),
                      f.dettaglio.toPlainText(), f.esito_confronto.text(), *tabella, *domande])


def test_mostra_gli_stessi_importi_del_motore(finestra):
    finestra.apri(finestra.file)
    assert finestra.pagine.currentIndex() == 1
    oggi = finestra.elaborazione.date().toPython()
    attese = alternative(simula(leggi_caso(finestra.file), Ipotesi(data_elaborazione=oggi)))
    assert attese and finestra.tabella.rowCount() == len(attese)
    for i, v in enumerate(attese):
        assert finestra.tabella.item(i, 1).text() == v.decorrenza.strftime("%d/%m/%Y")
        assert finestra.tabella.item(i, 3).text() == modulo.formatta_euro(v.mensile)


def test_nome_nascosto_finche_non_si_sceglie(finestra):
    finestra.apri(finestra.file)
    nascita = finestra.caso.data_nascita.strftime("%d/%m/%Y")
    assert NOME not in tutto_il_testo(finestra) and nascita not in tutto_il_testo(finestra)
    finestra.copia_messaggio()
    assert NOME not in QGuiApplication.clipboard().text()
    finestra.nascondi.setChecked(False)
    assert NOME in finestra.assistito.text() and nascita in finestra.assistito.text()
    # Il messaggio resta senza nome anche con i dati visibili.
    finestra.copia_messaggio()
    assert NOME not in QGuiApplication.clipboard().text()


def test_ipotesi_di_lavoro_e_ripristino(finestra):
    finestra.apri(finestra.file)
    prima = [(v.nome, v.decorrenza, v.mensile) for v in finestra.voci]
    originale = finestra.caso
    finestra.lavoro.setCurrentIndex(3)  # non lavora più
    assert finestra.calcola()
    assert [(v.nome, v.decorrenza, v.mensile) for v in finestra.voci] != prima
    assert "Rispetto ai dati del file" in finestra.dettaglio.toPlainText() or len(finestra.voci) < len(prima)
    assert finestra.caso is originale and finestra.caso.settimane_annue_future > 0
    finestra.lavoro.setCurrentIndex(2)
    finestra.fine_lavoro.setDate(QDate(2027, 6, 30))
    assert finestra.fine_lavoro.isEnabled() and finestra.calcola()
    assert finestra.risultato.caso.data_cessazione == date(2027, 6, 30)
    finestra.ripristina()
    assert [(v.nome, v.decorrenza, v.mensile) for v in finestra.voci] == prima


def test_file_sbagliato_non_cancella_il_caso(finestra, tmp_path):
    rotto = tmp_path / "rotto.xml"
    rotto.write_text("<non chiuso", encoding="utf-8")
    finestra.apri(rotto)
    assert finestra.pagine.currentIndex() == 0 and "Estratto non aperto" in finestra.errore.text()
    assert not finestra.b_pdf.isEnabled()
    finestra.apri(finestra.file)
    righe = finestra.tabella.rowCount()
    finestra.apri(rotto)
    assert finestra.tabella.rowCount() == righe and finestra.percorso == finestra.file
    assert finestra.errore_ipotesi.text()


def test_confronto_e_domande(finestra):
    finestra.apri(finestra.file)
    finestra.tabella.selectRow(0)
    finestra.confronta.setCurrentIndex(2)
    assert "l'attesa si recupera" in finestra.esito_confronto.text()
    finestra.confronta.setCurrentIndex(1)
    assert "già selezionata" in finestra.esito_confronto.text()
    for i in range(finestra.domande.count()):
        assert finestra.domande.item(i).flags() & Qt.ItemFlag.ItemIsUserCheckable


def test_testo_del_file_mai_come_html(finestra):
    finestra.apri(finestra.file)
    finestra.nascondi.setChecked(False)
    assert finestra.assistito.textFormat() == Qt.TextFormat.PlainText


def test_pdf_con_e_senza_nome(finestra, tmp_path):
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    finestra.apri(finestra.file)

    def testo(nome):
        assert finestra.salva(tmp_path / nome)
        return " ".join(p.extract_text() for p in pypdf.PdfReader(tmp_path / nome).pages)

    assert NOME not in testo("anonimo.pdf")
    finestra.nascondi.setChecked(False)
    assert NOME in testo("nome.pdf")
    assert not finestra.salva(tmp_path / "nome.pdf")  # non sovrascrive
    assert "esiste già" in finestra.statusBar().currentMessage()


def test_grafico_con_anni_scoperti(finestra):
    from mariapensioni.modelli import ContributiAnno
    finestra.grafico.imposta([ContributiAnno(anno=2000, gestione="FPLD", effettive=52),
                              ContributiAnno(anno=2002, gestione="ART", effettive=40, figurative=12)])
    finestra.grafico.resize(600, 300)
    assert not finestra.grafico.grab().isNull()
    assert finestra.grafico.descrizione(2001).endswith("Nessun contributo")
    assert "52 settimane (12 figurative)" in finestra.grafico.descrizione(2002)


def test_residenza_cambia_solo_il_netto(finestra):
    finestra.apri(finestra.file)
    riga = next(i for i, v in enumerate(finestra.voci) if v.mensile is not None)
    lordo, netto = (finestra.tabella.item(riga, n).text() for n in (3, 5))
    finestra.regione.setCurrentText("Puglia")
    finestra.comune.setEditText("monteroni di lecce (le)")
    finestra._comune_scritto()
    assert finestra.residenza().comune.nome == "Monteroni di Lecce"
    assert finestra.tabella.item(riga, 3).text() == lordo and finestra.tabella.item(riga, 5).text() != netto
    # La scelta resta dopo un ricalcolo, ma nella vista anonima il nome del Comune non si legge.
    finestra.calcola()
    assert finestra.risultato.ipotesi.residenza == finestra.residenza()
    assert "Monteroni" not in tutto_il_testo(finestra) + finestra.avvertenza.text()
    # Un testo che non è nell'elenco non cambia la scelta.
    finestra.comune.setEditText("Paese che non esiste")
    finestra._comune_scritto()
    assert finestra.comune.currentText() == "Monteroni di Lecce (LE)"


def test_cambiando_file_il_comune_si_azzera(finestra):
    finestra.apri(finestra.file)
    finestra.regione.setCurrentText("Puglia")
    finestra.comune.setCurrentIndex(3)
    finestra.apri(finestra.file)
    assert finestra.residenza().regione == "Puglia" and finestra.residenza().comune is None


def test_redditi_per_l_integrazione_al_minimo(finestra):
    finestra.apri(finestra.file)
    finestra.regione.setCurrentText("Puglia")
    finestra.redditi_coniuge.setValue(1000)
    finestra._redditi_cambiati()
    assert "altri redditi dell'assistito" in finestra.errore_ipotesi.text()
    finestra.altri_redditi.setValue(5000)
    finestra._redditi_cambiati()
    assert finestra.errore_ipotesi.text() == "" and finestra.risultato.ipotesi.redditi.propri == 5000
    assert all(finestra.tabella.item(i, 5).text() == "" for i in range(finestra.tabella.rowCount()))
    # I centesimi restano: al limite di 15.908,10 decidono se l'integrazione spetta.
    finestra.altri_redditi.setValue(15908.10)
    finestra._redditi_cambiati()
    assert finestra.risultato.ipotesi.redditi.propri == 15908.10
    finestra.copia_messaggio()
    assert "netti" not in QGuiApplication.clipboard().text()
    # Un altro file: i redditi della persona di prima non restano.
    finestra.apri(finestra.file)
    assert finestra.risultato.ipotesi.redditi is None


def test_contributi_scritti_a_mano(finestra, tmp_path):
    scheda = modulo.FinestraManuale(finestra)
    scheda.calcola()
    assert "Data di nascita" in scheda.errore.text() and scheda.caso is None
    scheda.nome.setText(NOME)
    scheda.sesso.setCurrentIndex(1)
    scheda.nascita.setText("10/05/1962")
    scheda.aggiornato.setText("01/01/2026")
    for col, testo in ((0, "1990"), (1, "2025"), (5, "720.000")):
        scheda.tabella.setItem(0, col, modulo.QTableWidgetItem(testo))
    scheda.aggiungi()  # la riga nuova propone il 01/01/2026 e, lasciata vuota, non conta
    assert scheda.tabella.item(1, 0).text() == "01/01/2026"
    scheda.calcola()
    assert scheda.caso.settimane_totali == 36 * 52
    finestra.usa_dati_manuali(scheda)
    assert finestra.pagine.currentIndex() == 1 and finestra.voci and not finestra.b_ecocert.isEnabled()
    assert NOME not in tutto_il_testo(finestra)
    # Salvati e riaperti danno le stesse pensioni, e si possono correggere.
    prima = [(v.nome, v.decorrenza, v.mensile) for v in finestra.voci]
    assert scheda.salva(tmp_path / "scritti.xml")
    finestra.apri(tmp_path / "scritti.xml")
    assert [(v.nome, v.decorrenza, v.mensile) for v in finestra.voci] == prima
    assert finestra.b_manuale.text() == "Correggi i dati…"
    assert modulo.FinestraManuale(finestra, finestra.manuale).tabella.rowCount() == 36
    finestra.apri(finestra.file)
    assert finestra.manuale is None and finestra.b_manuale.text() == "Scrivi a mano…"


def test_scelta_del_tipo_di_simulazione(finestra, tmp_path):
    from test_import_pubblici import con_maggiorazioni, riga
    from test_sicurezza import POLIZIA
    righe = "".join(con_maggiorazioni(riga("Stato", a), POLIZIA) for a in range(1991, 2026))
    estratto = tmp_path / "polizia.xml"
    estratto.write_text(
        "<EstrattoConto><DatiAnagrafici><Nome>Prova</Nome><Sesso>Maschio</Sesso><DataNascita><Giorno>10</Giorno><Mese>01</Mese>"
        "<Anno>1970</Anno></DataNascita></DatiAnagrafici><Aggiornamento><DataEmissioneEstratto><Giorno>01</Giorno>"
        "<Mese>02</Mese><Anno>2026</Anno></DataEmissioneEstratto></Aggiornamento><GestionePubblica>"
        f"<ContributiGestionePubblica>{righe}</ContributiGestionePubblica></GestionePubblica></EstrattoConto>", encoding="utf-8")
    # Con la scelta sbagliata si resta nella pagina iniziale, con la spiegazione.
    finestra.scelte_tipo["pubblico"].setChecked(True)
    finestra.apri(estratto)
    assert finestra.pagine.currentIndex() == 0 and "Militari e polizia" in finestra.errore.text()
    # A mano si scrivono solo i contributi privati.
    finestra.scrivi_a_mano()
    assert "serve l'estratto in XML" in finestra.errore.text()
    finestra.scelte_tipo[None].setChecked(True)
    finestra.apri(estratto)
    assert finestra.tipo.currentData() == "sicurezza" and not finestra.limite_eta.isHidden()
    assert finestra.tabella.item(0, 3).text() == "da calcolare"
    finestra.limite_eta.setValue(63)
    finestra._limite_cambiato()
    assert "Limite di età (63 anni)" in tutto_il_testo(finestra)
    # Un tipo non adatto lascia il caso com'era.
    finestra.tipo.setCurrentIndex(finestra.tipo.findData("pubblico"))
    finestra._tipo_cambiato()
    assert finestra.tipo.currentData() == "sicurezza" and finestra.errore_ipotesi.text()
    # Un caso TOML ha già il suo tipo.
    finestra.apri(finestra.file)
    assert finestra.tipo.currentData() == "privato" and not finestra.tipo.isEnabled() and finestra.limite_eta.isHidden()
