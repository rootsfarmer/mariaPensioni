"""
Calcolo retributivo per le casse pubbliche CPDEL, CPS, CPI, CPUG e per i dipendenti civili dello Stato (CTPS).

Funzioni pure: non leggono file, non usano librerie esterne. Dati d'esempio solo inventati.
Le tabelle arrivano come dizionario {anni interi: percentuale}, ad esempio
{0: 23.865, 1: 24.456, ..., 40: 100.0}.

FONTI (legge, articolo, comma)
- L. 213/2023 (bilancio 2024), art. 1 commi 157-163:
  * c. 157: pensioni CPDEL, CPS, CPI liquidate dal 1/1/2024 con sistema retributivo per
    anzianita' inferiori a 15 anni: aliquote dell'allegato II (GU n. 303 del 30/12/2023, S.O. 40/L, pag. 118).
  * c. 159: stessa regola per la CPUG.
  * c. 161: la riduzione vale solo per le pensioni anticipate (art. 24 c. 10 DL 201/2011)
    e dei precoci (art. 17 DL 4/2019); esclusi i requisiti maturati entro il 31/12/2023.
    Per i sanitari la riduzione e' ridotta di 1/36 per ogni mese di posticipo rispetto
    alla prima decorrenza utile.
  * cc. 162-163: finestre della pensione anticipata, per anno di maturazione
    (i mesi sono nella tabella dati/pubblici.toml, non nel codice).
- L. 965/1965 (26/7/1965), Allegato A: tabella delle aliquote CPDEL, CPS, CPI (GU n. 204 del 16/8/1965).
- L. 16/1986 (24/1/1986), Tabella A: tabella delle aliquote CPUG (GU n. 30 del 6/2/1986).
- DPR 1092/1973, art. 44: Stato, 35% a 15 anni, +1,80 l'anno, massimo 80%; sotto i 15 anni 35/15 per anno
  (12 anni = 28,00 e 16 anni = 36,80 in un atto INPS della Cassa Stato). Non c'entra con la L. 213/2023.
- D.Lgs. 503/1992, artt. 7 e 13: quota A (anzianita' al 31/12/1992) e quota B (dal 1/1/1993).
- L. 724/1994, art. 17 c. 1: 2% annuo dal 1/1/1995.
- L. 335/1995, art. 2 c. 19: il 2% annuo non puo' dare piu' delle vecchie aliquote, cioe' della tabella
  letta sul servizio totale (letto su Normattiva; confermato da un prospetto INPS della Cassa Sanitari).
- Circolare INPS 78/2024 (par. 2: aliquota al 1994 secondo la tabella, "piu' 2% per il 1995")
  e messaggio INPS 787/2026 (le aliquote dell'allegato II valgono solo per le pensioni anticipate;
  quelle di vecchiaia usano 965/1965 e 16/1986).
"""

from dataclasses import dataclass

# Servizio massimo valutabile: 40 anni = 480 mesi.
MESI_MASSIMI = 480
# Aliquota totale massima: 100 per cento.
ALIQUOTA_MASSIMA = 100.0
# Allegato II: 2,5 per cento per ogni anno intero, massimo 15 anni (37,5 per cento).
ALLEGATO_II_PER_ANNO = 2.5
ALLEGATO_II_MESI_MASSIMI = 180
ALLEGATO_II_MASSIMO = 37.5
# L. 724/1994 art. 17 c. 1: 2 per cento per ogni anno dal 1995.
ALIQUOTA_ANNUA_DAL_1995 = 2.0
# Soglia di 15 anni (180 mesi) al 31/12/1995.
MESI_SOGLIA_1995 = 180
# Per i sanitari la riduzione si annulla dopo 36 mesi di posticipo.
MESI_POSTICIPO_SANITARI = 36


@dataclass(frozen=True)
class QuotaPubblica:
    """Una quota di pensione: nome, aliquota (percentuale), base annua e importo annuo."""
    nome: str
    aliquota: float
    base_annua: float
    importo_annuo: float


def aliquota_tabella(mesi, tabella, lineare=False):
    """Aliquota in percentuale per un servizio di "mesi" mesi, letta dalla tabella.

    - 0 mesi -> 0.
    - Con anni interi la riga della tabella; con mesi in piu' si segue la curva della
      tabella (una linea retta darebbe un po' troppo, perche' le aliquote crescono sempre di piu').
    - lineare=True (Stato): linea retta, perche' ogni anno vale sempre uguale (2,333 o 1,80).
    - Oltre l'ultima riga resta il valore dell'ultima riga.
    - Mesi negativi -> ValueError.
    Esempio, 14 anni e 8 mesi: retta 37,091; curva 37,086, come nel prospetto INPS.
    Limite: la tabella ufficiale mensile puo' differire di qualche millesimo.
    """
    if mesi < 0:
        raise ValueError("I mesi di servizio non possono essere negativi: " + str(mesi))
    if not tabella:
        raise ValueError("La tabella delle aliquote e' vuota.")
    if mesi == 0:
        return 0.0
    ultimo_anno = max(tabella)
    anni, mesi_in_piu = divmod(mesi, 12)
    if anni >= ultimo_anno:
        return float(tabella[ultimo_anno])
    if anni not in tabella:
        raise ValueError("Nella tabella manca la riga dell'anno " + str(anni))
    aliquota_anno = tabella[anni]
    if mesi_in_piu == 0:
        return float(aliquota_anno)
    if anni + 1 not in tabella:
        raise ValueError("Nella tabella manca la riga dell'anno " + str(anni + 1))
    aliquota_successiva = tabella[anni + 1]
    parte = mesi_in_piu / 12
    aumento = aliquota_successiva - aliquota_anno
    # Di quanto l'aumento di quest'anno supera quello dell'anno prima: e' la curva della tabella.
    curva = aumento - (aliquota_anno - tabella[anni - 1]) if anni - 1 in tabella and not lineare else 0.0
    return aliquota_anno + aumento * parte - curva / 2 * parte * (1 - parte)


def aliquota_allegato_ii(mesi):
    """Aliquota in percentuale secondo l'allegato II della L. 213/2023.

    2,5 per cento per anno intero (cioe' 2,5/12 = 0,20833 per cento per mese),
    massimo 37,5 per cento a 15 anni (180 mesi). Mesi negativi -> ValueError.
    """
    if mesi < 0:
        raise ValueError("I mesi di servizio non possono essere negativi: " + str(mesi))
    mesi = min(mesi, ALLEGATO_II_MESI_MASSIMI)
    return ALLEGATO_II_PER_ANNO * mesi / 12


def _controlla_mesi(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo):
    """Controlla che i mesi non siano negativi e siano in ordine non decrescente."""
    if mesi_al_1992 < 0 or mesi_al_1994 < 0 or mesi_fine_retributivo < 0:
        raise ValueError("I mesi di servizio non possono essere negativi.")
    if not (mesi_al_1992 <= mesi_al_1994 <= mesi_fine_retributivo):
        raise ValueError(
            "I mesi devono essere crescenti: mesi_al_1992 <= mesi_al_1994 <= mesi_fine_retributivo "
            "(ricevuti: " + str(mesi_al_1992) + ", " + str(mesi_al_1994) + ", "
            + str(mesi_fine_retributivo) + ")."
        )


def _costruisci_quote(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo,
                      base_a, media_b, aliquota_di, con_tetto):
    """Calcolo comune a quote_pubbliche e quote_legge_213 (aliquota_di(mesi) -> percentuale)."""
    _controlla_mesi(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo)
    # Servizio totale al massimo 480 mesi: si tronca la fine del periodo retributivo
    # e, di conseguenza, anche i mesi al 1992 e al 1994 (che non possono superarla).
    mesi_fine_retributivo = min(mesi_fine_retributivo, MESI_MASSIMI)
    mesi_al_1994 = min(mesi_al_1994, mesi_fine_retributivo)
    mesi_al_1992 = min(mesi_al_1992, mesi_al_1994)

    aliquota_a = min(aliquota_di(mesi_al_1992), ALIQUOTA_MASSIMA)
    # Quota B: aumento di aliquota 1993-1994 (dalla tabella) + 2 per cento l'anno dal 1995.
    aumento_1993_1994 = aliquota_di(mesi_al_1994) - aliquota_di(mesi_al_1992)
    aumento_dal_1995 = ALIQUOTA_ANNUA_DAL_1995 * (mesi_fine_retributivo - mesi_al_1994) / 12
    aliquota_b = aumento_1993_1994 + aumento_dal_1995
    if con_tetto:
        # L. 335/1995 art. 2 c. 19: in tutto non piu' della tabella letta sul servizio totale.
        aliquota_b = min(aliquota_b, aliquota_di(mesi_fine_retributivo) - aliquota_a)
    # Aliquota totale (A + B) mai oltre il 100 per cento: se supera, si riduce la quota B.
    if aliquota_a + aliquota_b > ALIQUOTA_MASSIMA:
        aliquota_b = max(0.0, ALIQUOTA_MASSIMA - aliquota_a)

    quota_a = QuotaPubblica("Quota A", aliquota_a, base_a, aliquota_a / 100 * base_a)
    quota_b = QuotaPubblica("Quota B", aliquota_b, media_b, aliquota_b / 100 * media_b)
    return quota_a, quota_b


def quote_pubbliche(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo, base_a, media_b, tabella, lineare=False):
    """Quota A e quota B con la tabella 965/1965 (CPDEL, CPS, CPI), 16/1986 (CPUG) o 1092/1973 (Stato, lineare).

    I mesi sono servizio cumulato al 31/12/1992, al 31/12/1994 e alla fine del periodo
    retributivo (31/12/1995 nel sistema misto, 31/12/2011 per chi aveva 18 anni al 1995).
    - Quota A = aliquota(mesi_al_1992) * base_a (ultima retribuzione).
    - Quota B = media_b * [aliquota(mesi_al_1994) - aliquota(mesi_al_1992)
      + 2 per cento * (mesi_fine_retributivo - mesi_al_1994) / 12].
    - Tetto: A + B non oltre aliquota(mesi_fine_retributivo) (L. 335/1995 art. 2 c. 19).
    - Servizio massimo 480 mesi: le date oltre il limite sono troncate.
    - Aliquota A + B mai oltre il 100 per cento: l'eccesso si toglie alla quota B.
    Restituisce (quota_a, quota_b). Mesi negativi o non crescenti -> ValueError.
    """
    return _costruisci_quote(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo, base_a, media_b,
                             lambda mesi: aliquota_tabella(mesi, tabella, lineare), con_tetto=True)


def quote_legge_213(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo, base_a, media_b):
    """Come quote_pubbliche, ma con le aliquote dell'allegato II (L. 213/2023 art. 1 cc. 157 e 159).

    Scelta semplice (circolare INPS 78/2024 par. 2: aliquota al 1994 "piu' 2% per il 1995"):
    aliquota al 1992 e al 1994 dall'allegato II (massimo 37,5 a 15 anni), poi 2 per cento
    l'anno dal 1995 fino alla fine del periodo retributivo. L'allegato II finisce a 15 anni
    e non dice nulla sul 2% dal 1995: e' una scelta prudente da confermare (vedi dubbi).
    """
    return _costruisci_quote(mesi_al_1992, mesi_al_1994, mesi_fine_retributivo, base_a, media_b,
                             aliquota_allegato_ii, con_tetto=False)


def importo_retributivo(vecchio, nuovo, anticipata, requisiti_entro_2023,
                        mesi_al_1995, sanitario, mesi_posticipo):
    """Importo da pagare tra calcolo "vecchio" (965/1965, 16/1986) e "nuovo" (allegato II).

    L. 213/2023 art. 1 c. 161. Si applica il vecchio importo se:
    - la pensione non e' anticipata; oppure
    - i requisiti sono maturati entro il 31/12/2023; oppure
    - i mesi di servizio al 31/12/1995 sono almeno 180 (15 anni).
    Altrimenti vale il minore dei due. Per i sanitari la riduzione (vecchio - nuovo, se
    positiva) diminuisce di 1/36 per ogni mese di posticipo e si annulla a 36 mesi:
    risultato = vecchio - riduzione * (1 - min(mesi_posticipo, 36) / 36).
    mesi_posticipo negativo -> ValueError.
    """
    if mesi_posticipo < 0:
        raise ValueError("I mesi di posticipo non possono essere negativi: " + str(mesi_posticipo))
    if (not anticipata) or requisiti_entro_2023 or mesi_al_1995 >= MESI_SOGLIA_1995:
        return vecchio
    riduzione = max(0.0, vecchio - nuovo)
    if sanitario:
        posticipo = min(mesi_posticipo, MESI_POSTICIPO_SANITARI)
        riduzione = riduzione * (1 - posticipo / MESI_POSTICIPO_SANITARI)
    return vecchio - riduzione


def finestra_anticipata(anno_maturazione, finestre):
    """Mesi di attesa (finestra) per la pensione anticipata, in base all'anno di maturazione.

    L. 213/2023 art. 1 cc. 162-163. I mesi NON stanno nel codice: arrivano dalla tabella
    "finestre" {anno: mesi} (dati/pubblici.toml). Vale la riga dell'ultimo anno che non
    supera l'anno di maturazione; prima del primo anno vale la prima riga.
    Esempio con {2024: 3, 2025: 4, 2026: 5}: 2023 -> 3, 2025 -> 4, 2030 -> 5.
    """
    anni_validi = [anno for anno in finestre if anno <= anno_maturazione]
    return finestre[max(anni_validi)] if anni_validi else finestre[min(finestre)]
