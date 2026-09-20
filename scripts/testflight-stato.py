#!/usr/bin/env python3
"""Che cosa c'è davvero su TestFlight: lo si chiede ad App Store Connect.

Il messaggio «UPLOAD SUCCEEDED» dice che il file è partito, non che è arrivato; e quando la rete
verso Apple cade, lo script di caricamento può fallire senza che ce ne si accorga. Qui si legge
l'elenco delle versioni di prova con le loro build e lo stato (PROCESSING, VALID, INVALID).

    set -a; . ~/.appstoreconnect/photo3d.env; set +a; python3 scripts/testflight-stato.py

Servono ASC_KEY_ID e ASC_ISSUER_ID nell'ambiente, e la chiave in
~/.appstoreconnect/private_keys/AuthKey_<id>.p8. Solo la libreria standard e openssl.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

BUNDLE = os.environ.get("PHOTO3D_BUNDLE", "com.enzo.photo3d")


def gettone() -> str:
    kid, iss = os.environ["ASC_KEY_ID"], os.environ["ASC_ISSUER_ID"]
    chiave = pathlib.Path.home() / ".appstoreconnect" / "private_keys" / f"AuthKey_{kid}.p8"
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    intestazione = b64(json.dumps({"alg": "ES256", "kid": kid, "typ": "JWT"}).encode())
    ora = int(time.time())
    corpo = b64(json.dumps({"iss": iss, "iat": ora, "exp": ora + 600, "aud": "appstoreconnect-v1"}).encode())
    # openssl firma in DER; il JWT vuole r e s affiancati, 32 byte ciascuno
    der = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(chiave)],
                         input=f"{intestazione}.{corpo}".encode(), capture_output=True, check=True).stdout

    def intero(d: bytes, i: int) -> tuple[int, int]:
        n = d[i + 1]
        return int.from_bytes(d[i + 2:i + 2 + n], "big"), i + 2 + n

    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    r, i = intero(der, i)
    s, _ = intero(der, i)
    return f"{intestazione}.{corpo}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def chiedi(percorso: str, token: str) -> dict:
    richiesta = urllib.request.Request("https://api.appstoreconnect.apple.com" + percorso,
                                       headers={"Authorization": "Bearer " + token})
    ultimo: Exception | None = None
    for _ in range(4):                      # la rete verso Apple cade spesso: si riprova
        try:
            with urllib.request.urlopen(richiesta, timeout=40) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(2)
    raise SystemExit(f"App Store Connect non risponde: {ultimo}")


def main() -> int:
    token = gettone()
    app = chiedi(f"/v1/apps?filter[bundleId]={BUNDLE}&limit=1", token)["data"]
    if not app:
        raise SystemExit(f"Nessuna app con bundle {BUNDLE}")
    versioni = chiedi(f"/v1/preReleaseVersions?filter[app]={app[0]['id']}&sort=-version&limit=10&include=builds"
                      "&fields[builds]=version,uploadedDate,processingState", token)
    build = {b["id"]: b["attributes"] for b in versioni.get("included", [])}
    print(f"{app[0]['attributes']['name']} ({BUNDLE})")
    for v in versioni["data"]:
        ids = [x["id"] for x in (v.get("relationships", {}).get("builds", {}).get("data") or [])]
        righe = [f"build {build[i]['version']} · {build[i]['uploadedDate'][:16]} · {build[i]['processingState']}"
                 for i in ids if i in build]
        print(f"  {v['attributes']['version']:8s} " + (" | ".join(righe) or "(nessuna build)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
