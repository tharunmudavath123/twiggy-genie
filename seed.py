"""Download only the official catalogue and evaluation fixtures."""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
DATA = Path(__file__).resolve().parent / "data"
CHECKSUMS = {
    "intents.json": "9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc",
    "restaurants.json": "4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08",
    "dishes.json": "c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23",
}

if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    with urllib.request.urlopen(URL, timeout=40) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    for name, checksum in CHECKSUMS.items():
        raw = archive.read("twiggy_genie_v1/" + name)
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError(f"Unexpected dataset version for {name}")
        (DATA / name).write_bytes(raw)
        print("Verified", name)
