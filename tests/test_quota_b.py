"""Quota B. Posizioni inventate e coefficienti di rivalutazione per il 2026."""

from datetime import date
from pathlib import Path

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.input_caso import leggi_caso
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.retributivo import _esclusioni_b, calcola_quote


def quota_b(anni, gestione="FPLD", avvisi=None):
    """Dati inventati: {anno: (retribuzione, settimane)}, pensione dal 1° luglio 2026."""
    al = lambda fine: sum(s for a, (_, s) in anni.items() if a <= fine)
    caso = Caso(sesso="M", data_nascita=date(1959, 5, 1), gestione=gestione, data_riferimento=date(2026, 1, 31),
                primo_contributo=date(min(anni), 1, 1), settimane_totali=al(2026), settimane_al_1992=al(1992),
                settimane_al_1995=al(1995), settimane_annue_future=0,
                retribuzioni=[AnnoRetributivo(anno=a, imponibile=r, settimane=s) for a, (r, s) in anni.items()])
    return calcola_quote(caso, date(2026, 7, 1), Normativa(), Ipotesi(data_elaborazione=date(2026, 6, 1)),
                         avvisi if avvisi is not None else Avvisi())[1]


def test_260_settimane_piu_quelle_dal_1993():
    # Dal 1993: 104 settimane. Si prendono le ultime 104 + 260 = 364: tutto 1988-1994, non il 1987.
    # Coefficienti di quota B 2026 (msg. INPS 707/2026) per 10.000 € l'anno:
    # 3,5591 + 3,3141 + 3,1006 + 2,8923 + 2,7234 + 2,5939 + 2,4768 = 20,6602 -> media 206602 / 7 = 29514,57.
    q = quota_b({a: (10000, 52) for a in range(1987, 1995)})
    assert q.settimane_media == 364
    assert q.retribuzione_media == pytest.approx(206602 / 7)
    assert q.importo_annuo == pytest.approx(206602 / 7 * 2 * 0.02)


def test_dell_ultimo_anno_solo_la_parte_che_serve():
    # Dal 1993: 26 settimane, quindi ne servono 286.
    # 26 (1993) + 26 (1992) + 156 (1989-1991) + 52 (1988) = 260, e metà del 1987 (26 su 52).
    anni = {a: (10000, 52) for a in range(1986, 1992)} | {1992: (5000, 26), 1993: (5000, 26)}
    q = quota_b(anni)
    somma = 5000 * (2.5939 + 2.7234 + 3.7627) + 10000 * (2.8923 + 3.1006 + 3.3141 + 3.5591)
    assert q.settimane_media == 286
    assert q.retribuzione_media == pytest.approx(somma / 286 * 52)


def test_nessun_contributo_prima_del_1993():
    q = quota_b({a: (10000, 52) for a in (1993, 1994)})
    assert q.settimane_media == 104
    assert q.retribuzione_media == pytest.approx(10000 * (2.5939 + 2.4768) / 2)


@pytest.mark.parametrize("gestione", ["ART", "COM"])
def test_autonomi_520_piu_dal_1993_senza_esclusioni(gestione):
    # 1982 fuori finestra. Restano 1983-1992 e 1993-94. I due ultimi redditi
    # rivalutati (25939 e 24768) superano entrambi l'80% di 25353,50.
    avvisi = Avvisi()
    b = quota_b({a: (10000, 52) for a in range(1982, 1995)}, gestione, avvisi)
    coefficienti = (5.1610 + 4.6344 + 4.2372 + 3.9650 + 3.7627 + 3.5591 +
                    3.3141 + 3.1006 + 2.8923 + 2.7234 + 2.5939 + 2.4768)
    assert b.settimane_media == 624
    assert b.retribuzione_media == pytest.approx(10000 * coefficienti / 12)
    assert not any("escluse" in a or "780 settimane" in a for a in avvisi)


@pytest.mark.parametrize("gestione", ["FPLD", "ART", "COM"])
def test_esclusione_parziale_prima_le_piu_basse(gestione):
    # Medie settimanali rivalutate 1993-95: 259,39 / 247,68 / 699,90.
    # Soglia = 0,8 × (2593,90 + 1238,40 + 13998) / 35 = 407,5497...
    # Limite = ceil(35/4) = 9: via tutte le 5 del 1994 e solo 4 del 1993.
    # Il 1992 entra nella media finale, mai nella soglia o nelle esclusioni.
    anni = {1992: (5200, 52), 1993: (1000, 10), 1994: (500, 5), 1995: (6000, 20)}
    avvisi = Avvisi()
    b = quota_b(anni, gestione, avvisi)
    media = (5200 * 2.7234 + 6 * 259.39 + 13998) / 78 * 52
    assert b.settimane_media == 78
    assert b.settimane == 35
    assert b.retribuzione_media == pytest.approx(media)
    assert b.importo_annuo == pytest.approx(media * 0.02 * 35 / 52)
    assert any("9 settimane escluse" in s for s in avvisi)


def test_stesso_anno_con_due_aliquote_e_altra_gestione():
    # Nel FPLD 1993 le due righe insieme valgono 10000 per 52 settimane.
    # La prima, valutata da sola, sarebbe esclusa. I redditi COM non entrano.
    c = Caso(sesso="F", data_nascita=date(1959, 1, 1), primo_contributo=date(1993, 1, 1),
             data_riferimento=date(2026, 1, 1), settimane_totali=104,
             settimane_al_1992=0, settimane_al_1995=104, retribuzioni=[
                 AnnoRetributivo(anno=1993, settimane=26, imponibile=1000, aliquota=25),
                 AnnoRetributivo(anno=1993, settimane=26, imponibile=9000, aliquota=26),
                 AnnoRetributivo(anno=1994, imponibile=10000),
                 AnnoRetributivo(anno=1994, imponibile=90000, gestione="COM"),
             ])
    b = calcola_quote(c, date(2026, 7, 1), Normativa(), Ipotesi(), Avvisi())[1]
    assert b.settimane_media == 104
    assert b.retribuzione_media == pytest.approx((25939 + 24768) / 2)


def test_soglia_inclusiva_e_media_ponderata():
    # 4 settimane a 80 e 6 a 113,333... producono una media di 100.
    assert _esclusioni_b({1993: (320, 4), 1994: (680, 6)}) == (240, 3)
    assert _esclusioni_b({1993: (320.01, 4), 1994: (679.99, 6)}) == (0, 0)


def test_nessun_recupero_di_settimane_piu_vecchie():
    # Finestra piena: non si ripesca il 1987 dopo aver tolto le settimane basse.
    anni = {a: (10000, 52) for a in range(1987, 1993)} | {1993: (1000, 52), 1994: (10000, 52)}
    b = quota_b(anni)
    assert b.settimane_media == 260 + 104 - 26
    assert b.settimane == 104
    assert quota_b(anni | {1987: (99000, 52)}) == b


@pytest.mark.parametrize("gestione,periodo", [("FPLD", 520), ("ART", 780), ("COM", 780)])
def test_esattamente_15_anni_regola_precedente(gestione, periodo):
    anni = {a: (10000, 52) for a in range(1978, 1995)} | {1993: (10, 52)}
    avvisi = Avvisi()
    b = quota_b(anni, gestione, avvisi)
    assert b.settimane_media == periodo
    assert not any("escluse" in s for s in avvisi)
    assert any("780 settimane" in s for s in avvisi) == (gestione != "FPLD")


@pytest.mark.parametrize("esempio,importo", [("enti_locali", 1298.853550873239), ("stato", 2761.1684009692112)])
def test_pubblici_immutati(esempio, importo):
    # Valori di controllo rilevati prima di QB2, 468 settimane al 1992.
    c = leggi_caso(Path(__file__).resolve().parents[1] / "esempi" / (esempio + ".toml"))
    b = calcola_quote(c, date(2026, 7, 1), Normativa(), Ipotesi(data_elaborazione=date(2026, 4, 1)), Avvisi())[1]
    assert b.settimane_media == 568
    assert b.importo_annuo == pytest.approx(importo)
