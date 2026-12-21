"""
download_model.py — Fetch the offline Vosk speech model used for the
"Hey Optimus" wake word into ./model (about 40 MB download).

    python download_model.py
"""
import os
import shutil
import tempfile
import urllib.request
import zipfile

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
ROOT = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(ROOT, "model")


def main() -> None:
    if os.path.exists(os.path.join(TARGET, "am", "final.mdl")):
        print(f"Vosk model already present in {TARGET}")
        return

    with tempfile.TemporaryDirectory() as tmp:
        zip_path = os.path.join(tmp, "vosk.zip")
        print(f"Downloading {MODEL_URL} ...")
        urllib.request.urlretrieve(MODEL_URL, zip_path)

        print("Extracting...")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp)

        shutil.copytree(os.path.join(tmp, MODEL_NAME), TARGET, dirs_exist_ok=True)
    print(f"Done. Model saved to {TARGET}")


if __name__ == "__main__":
    main()
