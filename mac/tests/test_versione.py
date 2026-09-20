"""La versione del server è quella del rilascio: «0.1.0» fisso faceva credere di avere un server vecchio."""
import importlib
import sys
import types

import photo3d_server


def _ricarica():
    return importlib.reload(photo3d_server).VERSION


def test_chi_impacchetta_scrive_la_versione_e_il_server_la_dice(monkeypatch):
    monkeypatch.delenv("PHOTO3D_VERSION", raising=False)
    finto = types.ModuleType("photo3d_server._versione")
    finto.VERSIONE = "1.9.38"
    monkeypatch.setitem(sys.modules, "photo3d_server._versione", finto)
    try:
        assert _ricarica() == "1.9.38"
    finally:
        monkeypatch.undo()
        _ricarica()


def test_l_ambiente_vince_e_la_v_davanti_si_toglie(monkeypatch):
    monkeypatch.setenv("PHOTO3D_VERSION", "v2.0.1")
    try:
        assert _ricarica() == "2.0.1"
    finally:
        monkeypatch.undo()
        _ricarica()


def test_da_un_clone_non_e_mai_lo_zero_uno_zero_di_una_volta(monkeypatch):
    monkeypatch.delenv("PHOTO3D_VERSION", raising=False)
    assert _ricarica() != "0.1.0" and _ricarica()
