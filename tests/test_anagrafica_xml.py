"""Estratti inventati. Un campo anagrafico assente va completato prima della stima."""

import tomllib

import pytest

from mariapensioni.cli import main
from mariapensioni.import_estratto import caso_da_estratto, dati_in_toml
from mariapensioni.input_caso import leggi_caso


@pytest.fixture
def privato(tmp_path):
    def crea(sesso, giorno="18"):
        xml = f"""<EstrattoConto><DatiAnagrafici>{sesso}
        <DataNascita><Anno>1960</Anno><Mese>02</Mese><Giorno>{giorno}</Giorno></DataNascita>
        </DatiAnagrafici><RegimeGenerale><Contributi><RigaContributi>
        <Dal><Anno>2010</Anno><Mese>1</Mese><Giorno>1</Giorno></Dal>
        <Al><Anno>2010</Anno><Mese>12</Mese><Giorno>31</Giorno></Al>
        <CodiceFondo>FPLD</CodiceFondo><TipoContributo>Settimane</TipoContributo>
        <ContributiUtiliDiritto>52</ContributiUtiliDiritto>
        <ContributiUtiliCalcolo>52</ContributiUtiliCalcolo><RetribuzioneEuro>20000</RetribuzioneEuro>
        </RigaContributi></Contributi></RegimeGenerale></EstrattoConto>"""
        percorso = tmp_path / "privato.xml"
        percorso.write_text(xml, encoding="utf-8")
        return percorso
    return crea


@pytest.mark.parametrize("sesso", ["", "<Sesso/>", "<Sesso>ignoto</Sesso>", "<Sesso>forse</Sesso>",
                                  "<Sesso>F</Sesso><Sesso>M</Sesso>"])
def test_sesso_da_verificare(privato, sesso, tmp_path, capsys):
    percorso = privato(sesso)
    dati, note = caso_da_estratto(percorso)
    assert dati["assistito"]["sesso"] is None
    assert any("sesso" in n for n in note)
    testo = dati_in_toml(dati, note)
    assert "sesso" not in tomllib.loads(testo)["assistito"]
    pdf = tmp_path / "non_creare.pdf"
    assert main(["calcola", str(percorso), "--pdf", str(pdf), "--json"]) == 2
    risultato = capsys.readouterr()
    assert "sesso" in risultato.err and not risultato.out and not pdf.exists()
    corretto = tmp_path / "corretto.toml"
    corretto.write_text(testo.replace("[assistito]", '[assistito]\nsesso = "F"'), encoding="utf-8")
    assert leggi_caso(corretto).settimane_totali == 52


@pytest.mark.parametrize("valore,atteso", [(" femminile ", "F"), ("F", "F"), ("Maschio", "M"),
                                          ("maschile", "M"), ("m", "M")])
def test_sesso_valido(privato, valore, atteso):
    assert leggi_caso(privato(f"<Sesso>{valore}</Sesso>")).sesso == atteso


def test_piu_anagrafiche(privato):
    percorso = privato("<Sesso>M</Sesso>")
    xml = percorso.read_text(encoding="utf-8").replace("</EstrattoConto>", "<DatiAnagrafici/></EstrattoConto>")
    percorso.write_text(xml, encoding="utf-8")
    with pytest.raises(ValueError, match="Più sezioni DatiAnagrafici"):
        leggi_caso(percorso)


@pytest.mark.parametrize("giorno", ["", "31", "testo"])
def test_nascita_incompleta(privato, giorno):
    percorso = privato("<Sesso>M</Sesso>", giorno)
    dati, note = caso_da_estratto(percorso)
    assert any("data_nascita" in n for n in note)
    assert "data_nascita" not in tomllib.loads(dati_in_toml(dati, note))["assistito"]
    with pytest.raises(ValueError, match="data_nascita"):
        leggi_caso(percorso)
