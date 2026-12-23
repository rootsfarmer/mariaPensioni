"""Raccolta delle ipotesi e dei limiti di un calcolo, da mostrare sempre all'utente.

Gli avvisi che riguardano più anni (tassi non pubblicati, importi non ancora noti)
vengono raggruppati in una sola voce con l'elenco degli anni.
"""

from __future__ import annotations


def elenca_anni(anni: set[int]) -> str:
    """{2026, 2027, 2028, 2031} -> '2026-2028 e 2031'."""
    ordinati = sorted(anni)
    gruppi: list[str] = []
    inizio = precedente = ordinati[0]
    for anno in ordinati[1:] + [None]:
        if anno is not None and anno == precedente + 1:
            precedente = anno
            continue
        gruppi.append(str(inizio) if inizio == precedente else f"{inizio}-{precedente}")
        if anno is not None:
            inizio = precedente = anno
    if len(gruppi) == 1:
        return gruppi[0]
    return ", ".join(gruppi[:-1]) + " e " + gruppi[-1]


class Avvisi:
    def __init__(self) -> None:
        self._ordine: list[str] = []
        self._testi: dict[str, str] = {}
        self._anni: dict[str, tuple[str, str, set[int]]] = {}

    def aggiungi(self, testo: str) -> None:
        chiave = "t:" + testo
        if chiave not in self._testi:
            self._testi[chiave] = testo
            self._ordine.append(chiave)

    def aggiungi_anno(self, chiave: str, anno: int, singolare: str, plurale: str) -> None:
        """Avviso raggruppato per anni; i modelli contengono il segnaposto {anni}."""
        chiave = "a:" + chiave
        if chiave not in self._anni:
            self._anni[chiave] = (singolare, plurale, set())
            self._ordine.append(chiave)
        self._anni[chiave][2].add(anno)

    def unisci(self, altri: "Avvisi", modifica=lambda testo: testo) -> None:
        """Aggiunge gli avvisi di un altro elenco; `modifica` può completarne il testo."""
        for chiave in altri._ordine:
            if chiave in altri._testi:
                self.aggiungi(modifica(altri._testi[chiave]))
            else:
                singolare, plurale, anni = altri._anni[chiave]
                for anno in anni:
                    self.aggiungi_anno(chiave[2:], anno, singolare, plurale)

    def come_lista(self) -> list[str]:
        voci = []
        for chiave in self._ordine:
            if chiave in self._testi:
                voci.append(self._testi[chiave])
            else:
                singolare, plurale, anni = self._anni[chiave]
                modello = singolare if len(anni) == 1 else plurale
                voci.append(modello.format(anni=elenca_anni(anni)))
        return voci

    def __iter__(self):
        return iter(self.come_lista())

    def __len__(self) -> int:
        return len(self._ordine)
