@echo off
REM Avvio di mariaPensioni con un doppio clic (Windows).
REM  - Se e' installata, si apre la finestra grafica. Altrimenti si usa il terminale:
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

REM Finestra grafica, se installata con l'extra "gui". Per usare comunque il terminale:
REM    avvia_mariapensioni.bat testo
if /i "%~1"=="testo" (
    shift
    goto terminale
)
if not exist "%~dp0.venv\Lib\site-packages\PySide6" goto terminale
if not exist "%~dp0.venv\Scripts\mariapensioni-finestra.exe" goto terminale
start "" "%~dp0.venv\Scripts\mariapensioni-finestra.exe" %1
exit /b 0

:terminale
REM File trascinato sopra l'icona: si calcola subito.
if not "%~1"=="" "%PROGRAMMA%" calcola "%~1"

:chiedi
echo.
echo ========================================================================
echo   mariaPensioni - dedicato a Maria Linciano
echo.
echo   Trascinare qui dentro l'estratto conto INPS in XML e premere Invio.
echo   Scrivere E e premere Invio per vedere un caso di esempio.
echo   Scrivere P e premere Invio per creare un prospetto PDF.
echo   Premere solo Invio per uscire.
echo ========================================================================
set "FILE="
set /p "FILE=File: "
if not defined FILE exit /b 0
REM Windows aggiunge le virgolette ai percorsi con spazi: si tolgono.
set "FILE=%FILE:"=%"
if /i "%FILE%"=="P" goto prospetto
if /i "%FILE%"=="E" set "FILE=%~dp0esempi\sistema_misto.toml"
echo.
"%PROGRAMMA%" calcola "%FILE%"
goto chiedi

:prospetto
set "FILE="
set /p "FILE=Trascinare un XML o TOML, oppure E per l'esempio in cumulo: "
if not defined FILE goto chiedi
set "FILE=%FILE:"=%"
if /i "%FILE%"=="E" set "FILE=%~dp0esempi\cumulo.toml"
set "DEST="
set /p "DEST=Percorso completo del nuovo PDF, fuori dal progetto (Invio annulla): "
if not defined DEST goto chiedi
set "DEST=%DEST:"=%"
REM Senza una S esplicita il PDF resta anonimo.
set "MODO=--anonimo"
set "NOME="
set /p "NOME=Riportare nome e data di nascita? S per si', solo Invio per un PDF anonimo: "
if defined NOME set "NOME=%NOME:"=%"
if /i "%NOME%"=="S" set "MODO=--dati-anagrafici"
"%PROGRAMMA%" calcola "%FILE%" %MODO% --pdf "%DEST%"
if not errorlevel 1 echo Prospetto salvato in "%DEST%"
goto chiedi
