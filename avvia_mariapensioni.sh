#!/usr/bin/env bash
# Avvio Linux e WSL. I percorsi letti da tastiera sono dati, mai comandi.
set -u
base=$(cd -- "$(dirname -- "$0")" && pwd) || exit 1
programma="$base/.venv/bin/mariapensioni"
if [[ ! -x "$programma" ]]; then
    programma="$HOME/venv-mariapensioni/bin/mariapensioni"
fi
if [[ ! -x "$programma" ]]; then
    programma=$(command -v mariapensioni)
fi
if [[ ! -x "$programma" ]]; then
    printf '%s\n' "Ambiente Linux mancante. Seguire Installazione nel README." >&2
    exit 2
fi

# Con argomenti, come per la riga di comando, senza menu o messaggi aggiuntivi.
if (( $# )); then
    exec "$programma" "$@"
fi

leggi_percorso() {
    IFS= read -r -p "$1" percorso || return 1
    # Le virgolette esterne sono facoltative, anche per i percorsi con spazi.
    case "$percorso" in
        \"*\") percorso=${percorso:1:-1} ;;
        \'*\') percorso=${percorso:1:-1} ;;
    esac
    [[ -n "$percorso" ]]
}

# Con l'extra "gui" e uno schermo disponibile si apre la finestra. MARIAPENSIONI_TESTO=1 resta nel terminale.
if [[ -z "${MARIAPENSIONI_TESTO:-}" && -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] \
    && "$(dirname -- "$programma")/python" -c "import PySide6.QtWidgets" 2>/dev/null; then
    exec "$programma" finestra
fi

printf '%s\n' "mariaPensioni · Linux" "E per un esempio, P per un PDF, Invio per uscire."
while leggi_percorso "File XML o TOML, E o P: "; do
    case "$percorso" in
        [Ee]) "$programma" calcola "$base/esempi/sistema_misto.toml" ;;
        [Pp])
            leggi_percorso "File XML o TOML, E per il cumulo: " || continue
            caso=$percorso
            [[ "$caso" == [Ee] ]] && caso="$base/esempi/cumulo.toml"
            leggi_percorso "Nuovo file PDF fuori dal progetto (Invio annulla): " || continue
            pdf=$percorso
            # Senza una S esplicita il PDF resta anonimo.
            modo=--anonimo
            leggi_percorso "Riportare nome e data di nascita? S per sì, Invio per un PDF anonimo: " &&
                [[ "$percorso" == [Ss] ]] && modo=--dati-anagrafici
            "$programma" calcola "$modo" --pdf "$pdf" -- "$caso" ;;
        *) "$programma" calcola -- "$percorso" ;;
    esac
done
