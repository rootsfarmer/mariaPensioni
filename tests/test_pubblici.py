"""Prove per mariapensioni.pubblici. Dati inventati; risultati calcolati a mano nei commenti."""
import pytest

from mariapensioni.pubblici import (
    QuotaPubblica,
    aliquota_allegato_ii,
    aliquota_tabella,
    finestra_anticipata,
    importo_retributivo,
    quote_legge_213,
    quote_pubbliche,
)

# Tabella inventata piccola: +10 punti per ogni anno (10 al anno 0, 40 al anno 3).
TABELLA_PICCOLA = {0: 10.0, 1: 20.0, 2: 30.0, 3: 40.0}
# Tabella inventata lineare: 2,5 per anno fino a 40 anni (100 per cento).
TABELLA_LINEARE = {anni: 2.5 * anni for anni in range(41)}
# Tabella inventata ripida: 3 per anno, ferma a 100 (serve a provare il tetto del 100 per cento).
TABELLA_RIPIDA = {anni: min(3.0 * anni, 100.0) for anni in range(41)}
# Valori veri della Tabella A, L. 965/1965 (CPDEL), letti in Gazzetta Ufficiale n. 204
# del 16/8/1965 su copia apensione: 8 anni = 29,865; 9 anni = 30,819; 20 anni = 45,000.
TABELLA_965 = {8: 29.865, 9: 30.819}


def test_zero_mesi_da_zero():
    # Con 0 mesi l'aliquota e' 0, anche se la riga 0 vale 10.
    assert aliquota_tabella(0, TABELLA_PICCOLA) == 0


def test_anni_interi_leggono_la_riga():
    # 24 mesi = 2 anni esatti -> riga 2 = 30.
    assert aliquota_tabella(24, TABELLA_PICCOLA) == 30.0


def test_interpolazione_lineare_tra_due_anni():
    # 18 mesi = 1 anno + 6 mesi: 20 + (30 - 20) * 6/12 = 25.
    assert aliquota_tabella(18, TABELLA_PICCOLA) == pytest.approx(25.0)
    # 1 mese dopo 1 anno: 20 + 10/12 = 20,8333...
    assert aliquota_tabella(13, TABELLA_PICCOLA) == pytest.approx(20 + 10 / 12)


def test_oltre_ultima_riga_resta_ultimo_valore():
    # Tabella finisce a 3 anni (40): con 100 mesi (oltre 3 anni) resta 40.
    assert aliquota_tabella(100, TABELLA_PICCOLA) == 40.0
    # Oltre 40 anni (500 mesi) nella tabella lineare resta 100.
    assert aliquota_tabella(500, TABELLA_LINEARE) == 100.0


def test_mesi_negativi_errore():
    with pytest.raises(ValueError):
        aliquota_tabella(-1, TABELLA_PICCOLA)


def test_valori_veri_965_anni_interi():
    # Valori veri L. 965/1965: 8 anni = 29,865 e 9 anni = 30,819 (Gazzetta Ufficiale n. 204).
    assert aliquota_tabella(96, TABELLA_965) == pytest.approx(29.865)
    assert aliquota_tabella(108, TABELLA_965) == pytest.approx(30.819)
    # 20 anni = 45,000; con tabella a una sola riga 20 anni (e oltre) restano 45.
    assert aliquota_tabella(240, {20: 45.0}) == pytest.approx(45.0)


def test_mesi_seguono_la_curva_della_tabella():
    # 8 anni e 1 mese. Retta: 29,865 + 0,954/12 = 29,9445. Curva: l'aumento dell'anno (0,954) supera di 0,045
    # quello dell'anno prima (0,909), quindi si toglie 0,045/2 * 1/12 * 11/12 = 0,0017: 29,9428.
    # La tabella mensile vera (Allegato A, GU n. 204) dice 29,943.
    assert aliquota_tabella(97, {7: 28.956, **TABELLA_965}) == pytest.approx(29.943, abs=0.0005)
    # Senza la riga dell'anno prima la curva non si conosce: resta la retta.
    assert aliquota_tabella(97, TABELLA_965) == pytest.approx(29.9445)


def test_allegato_ii():
    # 2,5 per anno: 12 mesi -> 2,5; 1 mese -> 2,5/12 = 0,20833; 13 mesi -> 2,70833.
    assert aliquota_allegato_ii(0) == 0
    assert aliquota_allegato_ii(12) == pytest.approx(2.5)
    assert aliquota_allegato_ii(1) == pytest.approx(0.20833, abs=1e-5)
    assert aliquota_allegato_ii(13) == pytest.approx(2.70833, abs=1e-5)
    # 15 anni esatti (180 mesi) = 37,5 e oltre resta 37,5.
    assert aliquota_allegato_ii(180) == pytest.approx(37.5)
    assert aliquota_allegato_ii(300) == pytest.approx(37.5)


def test_quote_pubbliche_caso_normale():
    # mesi: 120 (10 anni) al 1992, 180 (15 anni) al 1994, 240 (20 anni) alla fine.
    # Quota A: 25 per cento * 20000 = 5000.
    # Quota B: (37,5 - 25) + 2 * 60/12 = 12,5 + 10 = 22,5 per cento * 18000 = 4050.
    quota_a, quota_b = quote_pubbliche(120, 180, 240, 20000, 18000, TABELLA_LINEARE)
    assert isinstance(quota_a, QuotaPubblica)
    assert quota_a.nome == "Quota A"
    assert quota_a.aliquota == pytest.approx(25.0)
    assert quota_a.importo_annuo == pytest.approx(5000.0)
    assert quota_b.nome == "Quota B"
    assert quota_b.aliquota == pytest.approx(22.5)
    assert quota_b.base_annua == 18000
    assert quota_b.importo_annuo == pytest.approx(4050.0)


def test_quote_pubbliche_zero_mesi():
    # Tutto a 0 mesi: aliquote 0, importi 0.
    quota_a, quota_b = quote_pubbliche(0, 0, 0, 20000, 18000, TABELLA_LINEARE)
    assert quota_a.aliquota == 0 and quota_a.importo_annuo == 0
    assert quota_b.aliquota == 0 and quota_b.importo_annuo == 0


def test_quote_pubbliche_con_valori_veri_965():
    # 8 anni (96 mesi) al 1992 e al 1994, 12 mesi in piu' alla fine (108).
    # Quota A: 29,865 per cento * 30000 = 8959,5. Quota B: il 2 per cento supera il tetto della tabella
    # (L. 335/1995 art. 2 c. 19): 30,819 - 29,865 = 0,954 per cento * 10000 = 95,40.
    quota_a, quota_b = quote_pubbliche(96, 96, 108, 30000, 10000, TABELLA_965)
    assert quota_a.importo_annuo == pytest.approx(8959.5)
    assert quota_b.aliquota == pytest.approx(0.954)
    assert quota_b.importo_annuo == pytest.approx(95.4)


def test_quote_pubbliche_oltre_40_anni_e_tetto_100():
    # Tabella ripida. Mesi 300 (25 anni), 360 (30 anni), 600 -> la fine si tronca a 480 (40 anni).
    # Quota A: 3 * 25 = 75 per cento * 30000 = 22500.
    # Quota B grezza: (90 - 75) + 2 * (480 - 360)/12 = 15 + 20 = 35; A + B = 110 > 100,
    # quindi B scende a 100 - 75 = 25 per cento * 10000 = 2500.
    quota_a, quota_b = quote_pubbliche(300, 360, 600, 30000, 10000, TABELLA_RIPIDA)
    assert quota_a.aliquota == pytest.approx(75.0)
    assert quota_a.importo_annuo == pytest.approx(22500.0)
    assert quota_b.aliquota == pytest.approx(25.0)
    assert quota_b.importo_annuo == pytest.approx(2500.0)
    assert quota_a.aliquota + quota_b.aliquota == pytest.approx(100.0)


def test_quote_pubbliche_oltre_40_anni_senza_tetto():
    # Tabella lineare, stessi mesi: A = 62,5; B = (75 - 62,5) + 2 * 120/12 = 32,5; totale 95 (< 100).
    # Il servizio e' troncato a 480 mesi ma il tetto del 100 per cento non scatta.
    quota_a, quota_b = quote_pubbliche(300, 360, 600, 30000, 10000, TABELLA_LINEARE)
    assert quota_b.aliquota == pytest.approx(32.5)


def test_quote_pubbliche_mesi_oltre_480_troncati_anche_al_1992():
    # 500, 500, 500 -> tutti troncati a 480 (40 anni): A = 100 per cento, B = 0.
    quota_a, quota_b = quote_pubbliche(500, 500, 500, 1000, 1000, TABELLA_LINEARE)
    assert quota_a.aliquota == pytest.approx(100.0)
    assert quota_b.aliquota == 0


def test_quote_pubbliche_errori_mesi():
    with pytest.raises(ValueError):
        quote_pubbliche(-1, 10, 20, 1000, 1000, TABELLA_LINEARE)
    with pytest.raises(ValueError):
        quote_pubbliche(100, 50, 200, 1000, 1000, TABELLA_LINEARE)
    with pytest.raises(ValueError):
        quote_pubbliche(10, 100, 50, 1000, 1000, TABELLA_LINEARE)


def test_quote_legge_213():
    # 60 mesi (5 anni) al 1992, 120 (10 anni) al 1994, 180 (15 anni) alla fine.
    # A: 12,5 per cento * 20000 = 2500. B: (25 - 12,5) + 2 * 60/12 = 22,5 per cento * 15000 = 3375.
    quota_a, quota_b = quote_legge_213(60, 120, 180, 20000, 15000)
    assert quota_a.importo_annuo == pytest.approx(2500.0)
    assert quota_b.aliquota == pytest.approx(22.5)
    assert quota_b.importo_annuo == pytest.approx(3375.0)


def test_quote_legge_213_oltre_15_anni_resta_37_5():
    # 240 mesi ovunque: l'allegato II si ferma a 37,5 -> A = 37,5 per cento * 10000 = 3750, B = 0.
    quota_a, quota_b = quote_legge_213(240, 240, 240, 10000, 10000)
    assert quota_a.importo_annuo == pytest.approx(3750.0)
    assert quota_b.importo_annuo == 0


def test_importo_non_anticipata_o_requisiti_2023():
    # Non anticipata -> vecchio (1000), anche se il nuovo e' piu' basso.
    assert importo_retributivo(1000, 800, False, False, 100, False, 0) == 1000
    # Requisiti entro il 31/12/2023 -> vecchio.
    assert importo_retributivo(1000, 800, True, True, 100, False, 0) == 1000


def test_importo_quindici_anni_esatti_al_1995():
    # 180 mesi (15 anni esatti): vecchio = 1000. 179 mesi: minore dei due = 800.
    assert importo_retributivo(1000, 800, True, False, 180, False, 0) == 1000
    assert importo_retributivo(1000, 800, True, False, 179, False, 0) == 800


def test_importo_minore_dei_due():
    # Anticipata, non sanitario: minimo tra 1000 e 800 = 800; se il nuovo e' piu' alto resta 1000.
    assert importo_retributivo(1000, 800, True, False, 100, False, 0) == 800
    assert importo_retributivo(1000, 1200, True, False, 100, False, 0) == 1000


def test_importo_sanitario_posticipo():
    # Riduzione = 200. 0 mesi: 1000 - 200 = 800.
    assert importo_retributivo(1000, 800, True, False, 100, True, 0) == pytest.approx(800.0)
    # 1 mese: 1000 - 200 * 35/36 = 1000 - 194,4444 = 805,5556.
    assert importo_retributivo(1000, 800, True, False, 100, True, 1) == pytest.approx(805.5556, abs=1e-4)
    # 18 mesi: 1000 - 200 * 1/2 = 900.
    assert importo_retributivo(1000, 800, True, False, 100, True, 18) == pytest.approx(900.0)
    # 36 mesi: riduzione annullata = 1000; oltre (50 mesi) resta 1000.
    assert importo_retributivo(1000, 800, True, False, 100, True, 36) == pytest.approx(1000.0)
    assert importo_retributivo(1000, 800, True, False, 100, True, 50) == pytest.approx(1000.0)


def test_importo_posticipo_negativo_errore():
    with pytest.raises(ValueError):
        importo_retributivo(1000, 800, True, False, 100, True, -1)


def test_finestre():
    # La tabella arriva da fuori (dati/pubblici.toml): qui una copia con gli stessi anni.
    finestre = {2024: 3, 2025: 4, 2026: 5, 2027: 7, 2028: 9}
    assert finestra_anticipata(2023, finestre) == 3  # prima del primo anno vale la prima riga
    assert finestra_anticipata(2024, finestre) == 3
    assert finestra_anticipata(2025, finestre) == 4
    assert finestra_anticipata(2026, finestre) == 5
    assert finestra_anticipata(2027, finestre) == 7
    assert finestra_anticipata(2028, finestre) == 9
    assert finestra_anticipata(2031, finestre) == 9  # dopo l'ultimo anno vale l'ultima riga


def test_finestre_leggono_la_tabella_e_non_il_codice():
    # Tabella inventata {2020: 1, 2022: 6}: 2021 resta a 1 mese, dal 2022 sono 6.
    assert finestra_anticipata(2021, {2020: 1, 2022: 6}) == 1
    assert finestra_anticipata(2030, {2020: 1, 2022: 6}) == 6
