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

printf '%s\n' "mariaPensioni · Linux" "E per un esempio, P per un PDF anonimo, Invio per uscire."
while leggi_percorso "File XML o TOML, E o P: "; do
    case "$percorso" in
        [Ee]) "$programma" calcola "$base/esempi/sistema_misto.toml" ;;
        [Pp])
            leggi_percorso "File XML o TOML, E per il cumulo: " || continue
            caso=$percorso
            [[ "$caso" == [Ee] ]] && caso="$base/esempi/cumulo.toml"
            leggi_percorso "Nuovo file PDF fuori dal progetto (Invio annulla): " || continue
            "$programma" calcola --anonimo --pdf "$percorso" -- "$caso" ;;
        *) "$programma" calcola -- "$percorso" ;;
    esac
done
