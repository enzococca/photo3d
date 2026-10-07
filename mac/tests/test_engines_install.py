import json

import pytest

from photo3d_server.engines import registry
from photo3d_server.engines import install as inst


@pytest.fixture
def dove(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    return tmp_path / "engines" / "open"


class FintoUv:
    """Al posto di uv e xattr: registra i comandi e crea i file che avrebbero creato."""

    def __init__(self, dove):
        self.comandi = []
        self.dove = dove

    def __call__(self, argv, log):
        self.comandi.append(argv)
        if "venv" in argv:
            py = self.dove / "py" / ".venv" / "bin"
            py.mkdir(parents=True, exist_ok=True)
            (py / "python").write_text("#!/bin/sh\n")


def finto_zip(percorso):
    import zipfile
    with zipfile.ZipFile(percorso, "w") as z:
        z.writestr("OpenMVS/DensifyPointCloud", "binario finto")
        z.writestr("OpenMVS/ReconstructMesh", "binario finto")


def scaricatore_ok(url, dest, sha, log):
    finto_zip(dest)


def test_installazione_scrive_il_manifest_per_ultimo(dove, monkeypatch):
    """Il manifest è la bandiera di 'installato': prima di lui non deve esistere."""
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    righe = []
    uv = FintoUv(dove)
    dati = inst.installa(righe.append, esegui=uv, scaricatore=scaricatore_ok)
    assert dati["openmvs"] == inst.OPENMVS
    assert (dove / "manifest.json").is_file()
    assert (dove / "openmvs" / "DensifyPointCloud").is_file(), "lo zip va appiattito di un livello"
    assert any("pycolmap==" + inst.PYCOLMAP in " ".join(c) for c in uv.comandi)


def test_cuda_richiede_sia_la_gpu_che_la_build(dove, monkeypatch):
    """nvidia-smi da solo non basta: le build auto-installate sono CPU."""
    monkeypatch.setattr(inst, "cuda_presente", lambda: True)
    monkeypatch.setattr(inst, "binario_supporta_cuda", lambda _p: False)
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    dati = inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert dati["cuda"] is False


def test_checksum_sbagliato_non_lascia_niente(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")

    def scaricatore_rotto(url, dest, sha, log):
        raise RuntimeError("sha256 diverso da quello atteso per %s: abc" % dest.name)

    with pytest.raises(RuntimeError, match="sha256"):
        inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_rotto)
    assert not (dove / "manifest.json").exists()


def test_solo_scarica_riempie_la_cache_ma_non_installa(dove, monkeypatch):
    """Preparazione per il campo: la cartella si riempie, il motore resta spento."""
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    # Pre-crea un manifest per verificare che solo_scarica lo preserva
    dove.mkdir(parents=True, exist_ok=True)
    (dove / "manifest.json").write_text(json.dumps({"openmvs": "2.4.0"}))
    inst.installa(lambda r: None, solo_scarica=True,
                  esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert (dove / "_cache" / inst.BINARI["linux"][0]).is_file()
    # Il manifest deve sopravvivere a solo_scarica
    assert (dove / "manifest.json").is_file()
    assert json.loads((dove / "manifest.json").read_text())["openmvs"] == "2.4.0"


def test_mac_intel_si_ferma_prima_di_toccare_il_disco(dove, monkeypatch):
    monkeypatch.setattr(inst.registry.sys, "platform", "darwin")
    monkeypatch.setattr(inst.registry.platform, "machine", lambda: "x86_64")
    with pytest.raises(RuntimeError, match="Apple Silicon"):
        inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert not dove.exists()


def test_sha256_del_file_scaricato_viene_verificato(tmp_path, monkeypatch):
    """Il vero scaricatore rifiuta un file che non corrisponde alla firma attesa."""
    finto = tmp_path / "finto.zip"
    finto_zip(finto)

    class FintaRisposta:
        def __init__(self, dati): self.dati = dati
        def read(self, n=-1):
            d, self.dati = self.dati, b""
            return d
        def __enter__(self): return self
        def __exit__(self, *a): return False

    import photo3d_server.engines.install as modulo
    monkeypatch.setattr(modulo.urllib.request, "urlopen",
                        lambda url, timeout=0: FintaRisposta(finto.read_bytes()))
    with pytest.raises(RuntimeError, match="sha256"):
        modulo.scarica("https://esempio/x.zip", tmp_path / "out.zip", "0" * 64, lambda r: None)
    assert not (tmp_path / "out.zip").exists()


def test_url_non_https_viene_rifiutato(tmp_path):
    """Il vero scaricatore rifiuta URL http: https è richiesto."""
    with pytest.raises(RuntimeError, match="https"):
        inst.scarica("http://esempio/x.zip", tmp_path / "x.zip", "0" * 64, lambda r: None)
    # Non deve aver creato niente
    assert not (tmp_path / "x.zip").exists()


def test_su_mac_toglie_la_quarantena_ai_binari(dove, monkeypatch):
    """Su Mac, i binari presi da uno zip sono de-quarantinati perché altrimenti Gatekeeper li blocca."""
    monkeypatch.setattr(inst.registry.sys, "platform", "darwin")
    monkeypatch.setattr(inst.registry.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(inst.sys, "platform", "darwin")
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    uv = FintoUv(dove)
    inst.installa(lambda r: None, esegui=uv, scaricatore=scaricatore_ok)
    # Verifica che il comando xattr sia stato eseguito con i flag esatti
    xattr_cmd = ["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(inst.registry.openmvs_dir())]
    assert xattr_cmd in uv.comandi, f"Comando xattr non trovato tra {uv.comandi}"


def test_non_disponibile_se_manca_tutto(dove):
    assert registry.available("open") is False


def test_disponibile_solo_col_manifest_e_i_file(dove):
    """Il manifest da solo non basta: devono esserci anche interprete e binari."""
    (dove / "openmvs").mkdir(parents=True)
    registry.python_open().parent.mkdir(parents=True)
    registry.python_open().write_text("#!/bin/sh\n")
    assert registry.available("open") is False
    (dove / "manifest.json").write_text(json.dumps({"openmvs": "2.4.0"}))
    assert registry.available("open") is True
    assert registry.manifest()["openmvs"] == "2.4.0"


def test_manifest_illeggibile_vale_come_assente(dove):
    dove.mkdir(parents=True)
    (dove / "manifest.json").write_text("{ rotto")
    assert registry.manifest() is None


def test_mac_intel_non_installabile(monkeypatch):
    """pycolmap pubblica solo la wheel arm64: meglio dirlo prima che fallire a metà."""
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "x86_64")
    ok, ragione = registry.installabile()
    assert ok is False
    assert "Apple Silicon" in ragione


def test_mac_apple_silicon_installabile(monkeypatch):
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "arm64")
    assert registry.installabile()[0] is True


def test_cli_installa_motore(monkeypatch, capsys):
    """Serve a chi ha il server su una macchina senza schermo."""
    from photo3d_server import __main__ as principale
    from photo3d_server.engines import install as inst

    chiamate = []
    monkeypatch.setattr(inst, "installa",
                        lambda log, solo_scarica=False, **kw: chiamate.append(solo_scarica))
    codice = principale.main(["--installa-motore", "open", "--solo-scarica"])
    assert codice == 0
    assert chiamate == [True]


def test_un_venv_rimasto_a_meta_non_ferma_l_installazione(dove, monkeypatch):
    """Su Windows «uv venv» rifiutava di creare il venv perché c'era già quello del tentativo
    precedente (fallito a metà): prima di crearlo lo si toglie."""
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    vecchio = dove / "py" / ".venv" / "lib"
    vecchio.mkdir(parents=True)
    (vecchio / "avanzo.txt").write_text("di prima")
    inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert not (vecchio / "avanzo.txt").exists()
    assert registry.available("open") is True

