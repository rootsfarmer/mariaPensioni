"""Media della quota B per i dipendenti con meno di 15 anni al 1992 (art. 3, c. 1, D.Lgs. 503/1992)."""

from datetime import date

import pytest

from mariapensioni.avvisi import Avvisi
from mariapensioni.modelli import AnnoRetributivo, Caso, Ipotesi
from mariapensioni.normativa import Normativa
from mariapensioni.retributivo import calcola_quote


def quota_b(anni, gestione="FPLD"):
    """Dati inventati: {anno: (retribuzione, settimane)}, pensione dal 1° luglio 2026."""
    al = lambda fine: sum(s for a, (_, s) in anni.items() if a <= fine)
    caso = Caso(sesso="M", data_nascita=date(1959, 5, 1), gestione=gestione, data_riferimento=date(2026, 1, 31),
                primo_contributo=date(min(anni), 1, 1), settimane_totali=al(2026), settimane_al_1992=al(1992),
                settimane_al_1995=al(1995), settimane_annue_future=0,
                retribuzioni=[AnnoRetributivo(anno=a, imponibile=r, settimane=s) for a, (r, s) in anni.items()])
    return calcola_quote(caso, date(2026, 7, 1), Normativa(), Ipotesi(data_elaborazione=date(2026, 6, 1)), Avvisi())[1]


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


def test_autonomi_invariati():
    # Per gli artigiani la regola è da verificare: la media resta sui soli anni dal 1993.
    assert quota_b({a: (10000, 52) for a in range(1987, 1995)}, "ART").settimane_media == 104
