"""Le maschere SAM2 in un interprete a parte: quello installato da «Scarica e installa» nella
finestra del server (Windows e Linux, o un Mac senza l'extra «masks»).

Stesso protocollo degli altri lavori esterni: i parametri nell'ambiente, righe «PROGRESS masks pct»
su stdout, e l'esito in metashape/masks-result.json, che il server legge come se le maschere le
avesse fatte lui.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    from . import masks

    session_dir = Path(os.environ["PHOTO3D_SESSION_DIR"])
    pesi = Path(os.environ["PHOTO3D_SAM_WEIGHTS"])
    punto = json.loads(os.environ.get("PHOTO3D_OBJECT_POINT") or "null")
    foto = os.environ.get("PHOTO3D_OBJECT_PHOTO") or None

    def log(riga: str) -> None:
        print(riga, flush=True)

    predict = masks.make_sam_predict(pesi, log=log)
    esito = masks.generate_masks(session_dir, punto, predict, log=log, object_photo=foto)
    (session_dir / "metashape").mkdir(exist_ok=True)
    (session_dir / "metashape" / "masks-result.json").write_text(json.dumps(esito))
    return 0


if __name__ == "__main__":
    sys.exit(main())
