"""Photo a 360 degres du salon : "Reading Room", Poly Haven, licence CC0 (https://polyhaven.com/a/reading_room)."""
import pathlib
import tempfile
import urllib.request

URL = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/8k/reading_room_8k.hdr"


def photo() -> pathlib.Path:
    path = pathlib.Path(tempfile.gettempdir()) / "reading_room_8k.hdr"
    if not path.exists():
        print("telechargement de la photo du salon (95 Mo)...")
        part = path.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "asset-fetch/1.0"})) as r, open(part, "wb") as fh:
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        part.replace(path)
    return path
