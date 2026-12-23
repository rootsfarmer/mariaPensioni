"""Messaggi per il terminale e le IA, anche prima che esista un risultato da anonimizzare."""
from tomllib import TOMLDecodeError


class ErroreConDettagli(ValueError):
    def __init__(self, messaggio: str, anonimo: str):
        super().__init__(messaggio)
        self.anonimo = anonimo


def descrizione(errore: Exception, anonimo: bool, *, pdf: bool = False) -> str:
    if not anonimo:
        return str(errore)
    if isinstance(errore, ErroreConDettagli):
        return errore.anonimo
    if isinstance(errore, TOMLDecodeError):
        return "Controllare la sintassi del file TOML."
    if not isinstance(errore, OSError):
        return str(errore)
    # I messaggi di sistema possono includere un percorso personale.
    if isinstance(errore, FileExistsError):
        motivo = "Il file esiste già. Scegliere un altro nome."
    elif isinstance(errore, FileNotFoundError):
        motivo = "Cartella di destinazione non trovata." if pdf else "File del caso non trovato."
    elif isinstance(errore, PermissionError):
        motivo = "Accesso negato. Verificare i permessi del file e della cartella."
    else:
        motivo = "Verificare il percorso e la disponibilità del file."
    return motivo
