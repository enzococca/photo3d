import pytest

from photo3d_server.config import Settings
from photo3d_server.storage import SessionStorage


@pytest.fixture
def storage(tmp_path):
    return SessionStorage(tmp_path / "root")


@pytest.fixture
def settings(tmp_path):
    return Settings(root=tmp_path / "root", metashape_app=tmp_path / "MetashapePro", service_name="TestMac")


from photo3d_server import config


@pytest.fixture(autouse=True)
def _senza_token_di_sistema(monkeypatch):
    """I test non devono dipendere dalla macchina: se sul computer esiste un token
    (~/.photo3d_token o PHOTO3D_TOKEN) le Settings di default lo prenderebbero e
    l'API risponderebbe 401 ovunque. Qui il default torna 'nessun token'."""
    monkeypatch.delenv("PHOTO3D_TOKEN", raising=False)
    monkeypatch.setattr(config, "_token_da_ambiente", lambda: None)


@pytest.fixture(autouse=True)
def _motori_in_cartella_temporanea(tmp_path, monkeypatch):
    """Come per il token: la macchina che esegue i test può avere il motore open
    installato davvero, e i test non devono accorgersene."""
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines-test"))


# ---- per i test del KMZ dentro DJI Fly: un telecomando finto e un piano di prova

UUID1 = "550E8400-E29B-41D4-A716-446655440000"
UUID2 = "6BA7B810-9DAD-11D1-80B4-00C04FD430C8"


@pytest.fixture
def dispositivo_dji(tmp_path):
    """Un telecomando finto: la radice con Android/data/dji.go.v5/files/waypoint e due missioni
    fittizie di due punti, come le salva DJI Fly (la seconda più recente), più una cartella spuria."""
    import os
    import time
    from photo3d_server import piano_volo as pv
    from photo3d_server.dji_fly import SOTTOCARTELLA
    p = pv.Percorso(nome="fittizia", punti=[(35.8277, 36.9588), (35.8278, 36.9588)], quota=50.0,
                    velocita=2.5, inclinazione=-90.0, modo="intervallo", passo_foto=10.0, intervallo_minimo=2.0)
    fittizia = pv.kmz(p, pv.camera("mini4pro"))
    radice = tmp_path / "DJI RC 2"
    waypoint = radice / SOTTOCARTELLA
    for k, nome in enumerate((UUID1, UUID2)):
        (waypoint / nome).mkdir(parents=True)
        (waypoint / nome / f"{nome}.kmz").write_bytes(fittizia)
        os.utime(waypoint / nome / f"{nome}.kmz", (time.time() - 100 + k, time.time() - 100 + k))
    (waypoint / "spuria").mkdir()
    (waypoint / "note.txt").write_text("x")
    return {"radice": radice, "waypoint": waypoint, "uuid1": UUID1, "uuid2": UUID2, "fittizia": fittizia}


@pytest.fixture
def piano_di_prova():
    """Il piano di Tell Tuqan ridotto: una griglia nadirale e un anello, come nei test dell'API."""
    import math
    centro = (35.8277, 36.9588)
    d_lat = 822 / 2 / 111_320.0
    d_lon = 846 / 2 / (111_320.0 * math.cos(math.radians(centro[0])))
    area = [[centro[0] - d_lat, centro[1] - d_lon], [centro[0] - d_lat, centro[1] + d_lon],
            [centro[0] + d_lat, centro[1] + d_lon], [centro[0] + d_lat, centro[1] - d_lon]]
    return {"nome": "Tell Tuqan", "camera": "mini4pro", "alta": True, "minutiBatteria": 18,
            "blocchi": [{"tipo": "griglia", "nome": "A nadirale", "area": area, "quota": 110, "inclinazione": -90,
                         "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "intervallo"},
                        {"tipo": "anello", "nome": "D anello alto", "centro": list(centro), "raggio": 200, "quota": 75,
                         "inclinazione": -35, "avanti": 80, "velocita": 4, "alta": False}]}


@pytest.fixture(autouse=True)
def tegole_finte(monkeypatch):
    """Le mappe delle tratte non vanno in rete nei test: ogni tegola è un quadrato di un colore
    che dipende dalle sue coordinate, così si vede che la composizione è al posto giusto."""
    from PIL import Image
    from photo3d_server import mappa_tratta
    richieste = []

    def tegola(z, x, y):
        richieste.append((z, x, y))
        return Image.new("RGB", (256, 256), ((z * 13) % 256, (x * 7) % 256, (y * 11) % 256))

    monkeypatch.setattr(mappa_tratta, "scarica_tegola", tegola)
    mappa_tratta._cache.clear()
    return richieste


@pytest.fixture(autouse=True)
def cartelle_finte_ammesse(monkeypatch):
    """Nei test le cartelle del dispositivo sono in tmp_path: la regola del Mac «solo sotto
    /Volumes» resta al suo test dedicato."""
    from photo3d_server import dji_fly
    monkeypatch.setattr(dji_fly, "SOLO_VOLUMI", False)
