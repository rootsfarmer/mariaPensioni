@echo off
REM Avvio di mariaPensioni con un doppio clic (Windows).
REM  - Doppio clic: mostra il calcolo di un caso di esempio, con dati inventati.
REM  - Trascinando sopra questo file un estratto conto INPS in XML, o il file .toml
REM    di un caso, calcola quello. Il file trascinato non viene copiato ne' spostato.
REM Il programma deve essere installato nella cartella .venv (README, "Installazione").

title mariaPensioni - dedicato a Maria Linciano
setlocal
set "PROGRAMMA=%~dp0.venv\Scripts\mariapensioni.exe"

if not exist "%PROGRAMMA%" (
    echo Programma non installato: seguire le istruzioni "Installazione" del README.
    pause
    exit /b 1
)

if "%~1"=="" (
    "%PROGRAMMA%" calcola "%~dp0esempi\sistema_misto.toml"
    echo.
    echo Per calcolare un estratto conto INPS in XML, trascinarlo sopra questo file.
) else (
    "%PROGRAMMA%" calcola "%~1"
)

echo.
pause
