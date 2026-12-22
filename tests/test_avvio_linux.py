"""Avvio Linux dal terminale in una cartella diversa da quella del progetto."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Avvio Bash su Linux")
BASE = Path(__file__).resolve().parents[1]


def avvia(cartella, *argomenti, ingresso=""):
    return subprocess.run(
        ["bash", str(BASE / "avvia_mariapensioni.sh"), *argomenti],
        input=ingresso, cwd=cartella, text=True, capture_output=True, timeout=30,
    )


def test_sintesi_automatica_linux(tmp_path):
    r = avvia(tmp_path, "calcola", str(BASE / "esempi/cumulo.toml"), "--anonimo", "--sintesi")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["anonimo"] is True


def test_file_assente_linux(tmp_path):
    r = avvia(tmp_path, "calcola", "mancante.toml", "--json")
    assert r.returncode == 2 and not r.stdout
    assert "mancante.toml" in r.stderr


def test_menu_linux(tmp_path):
    pytest.importorskip("reportlab")
    pdf = tmp_path / "prospetto città.pdf"
    r = avvia(tmp_path, ingresso=f'E\nP\nE\n"{pdf}"\n\n')
    assert r.returncode == 0, r.stderr
    assert "mariaPensioni" in r.stdout
    assert pdf.read_bytes().startswith(b"%PDF")
