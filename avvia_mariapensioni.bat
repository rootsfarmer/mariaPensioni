@echo off
REM Avvio di mariaPensioni con un doppio clic (Windows).
REM  - Si apre una finestra che chiede il file da calcolare: trascinare dentro la
REM    finestra l'estratto conto INPS in XML, o il file .toml di un caso, e premere Invio.
REM  - Si puo' anche trascinare il file sopra l'icona di questo file.
REM  - Il file non viene copiato ne' spostato, e niente esce dal computer.
REM Il programma deve essere installato nella cartella .venv (README, "Installazione").

title mariaPensioni - dedicato a Maria Linciano
REM Scritte verde chiaro su fondo nero.
color 0A
setlocal
set "PROGRAMMA=%~dp0.venv\Scripts\mariapensioni.exe"

if not exist "%PROGRAMMA%" (
    echo Programma non installato: seguire le istruzioni "Installazione" del README.
    pause
    exit /b 1
)

REM File trascinato sopra l'icona: si calcola subito.
if not "%~1"=="" "%PROGRAMMA%" calcola "%~1"

:chiedi
echo.
echo ========================================================================
echo   mariaPensioni - dedicato a Maria Linciano
echo.
echo   Trascinare qui dentro l'estratto conto INPS in XML e premere Invio.
echo   Scrivere E e premere Invio per vedere un caso di esempio.
echo   Premere solo Invio per uscire.
echo ========================================================================
set "FILE="
set /p "FILE=File: "
if not defined FILE exit /b 0
REM Windows aggiunge le virgolette ai percorsi con spazi: si tolgono.
set "FILE=%FILE:"=%"
if /i "%FILE%"=="E" set "FILE=%~dp0esempi\sistema_misto.toml"
echo.
"%PROGRAMMA%" calcola "%FILE%"
goto chiedi
