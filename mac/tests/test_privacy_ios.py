"""Il file della privacy dell'app iOS: Apple lo pretende dal 1° maggio 2024 per chi usa le
preferenze e le date dei file, e senza i motivi giusti la revisione per l'App Store rifiuta."""
import plistlib
from pathlib import Path

MANIFESTO = Path(__file__).resolve().parents[2] / "ios" / "Photo3D" / "PrivacyInfo.xcprivacy"


def _letto():
    assert MANIFESTO.is_file(), f"manca {MANIFESTO}"
    return plistlib.loads(MANIFESTO.read_bytes())


def test_dichiara_le_funzioni_usate_con_i_motivi_approvati():
    dati = _letto()
    motivi = {v["NSPrivacyAccessedAPIType"]: set(v["NSPrivacyAccessedAPITypeReasons"])
              for v in dati["NSPrivacyAccessedAPITypes"]}
    # le impostazioni e il segnalibro della cartella DJI Fly: dati della sola app
    assert motivi["NSPrivacyAccessedAPICategoryUserDefaults"] == {"CA92.1"}
    # i file dentro l'app, e quelli della cartella scelta dall'utente col selettore
    assert motivi["NSPrivacyAccessedAPICategoryFileTimestamp"] == {"C617.1", "3B52.1"}


def test_niente_tracciamento_ne_raccolta():
    dati = _letto()
    assert dati["NSPrivacyTracking"] is False
    assert dati["NSPrivacyTrackingDomains"] == []
    assert dati["NSPrivacyCollectedDataTypes"] == []


def test_sta_nella_cartella_del_target_cosi_finisce_nel_pacchetto():
    # il target iOS prende tutta la cartella Photo3D (ios/project.yml: sources - path: Photo3D)
    progetto = (MANIFESTO.parents[1] / "project.yml").read_text()
    assert "- path: Photo3D" in progetto
    assert MANIFESTO.parent.name == "Photo3D"
