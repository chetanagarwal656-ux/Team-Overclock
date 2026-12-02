"""Install the pinned local image worker: python renderer/setup_illustration.py."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import os
import shutil
import sys
import time
from urllib.request import Request, urlopen
import zipfile


ROOT = Path(__file__).resolve().parents[1] / ".runtime" / "illustration"
MODEL = "DreamShaper8_LCM_q4_0.gguf"
MODEL_SIZE = 1625373856
MODEL_HASH = "a59b01541f145b1f799390922d99eb1182274e05f9e3037b7f627c5577b78866"
MODEL_URL = (
    "https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf/resolve/"
    "56ac67e016b599c1eaf5be04e68980ff6bbdfa32/" + MODEL
)
RELEASE = "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1171-f93d45b/"
PACKAGES = {
    "vulkan": ("sd-master-f93d45b-bin-win-vulkan-x64.zip", "9373dc79588d8c251dd7d775ec2b75008515f354b4de836b33b64bf3848f3a96"),
    "cpu": ("sd-master-f93d45b-bin-win-cpu-x64.zip","edd4cd388e2d18eddfdd8f04b911342b998f2f388fccf83cab26b9e8827ec28c")
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch_model():
    target = ROOT / MODEL
    if target.exists() and checksum(target) == MODEL_HASH:
        return
    parts = ROOT / "parts"
    parts.mkdir(exist_ok=True)
    block = 16 * 1024 * 1024

    def part(index):
        start = index * block
        end = min(MODEL_SIZE, start + block) - 1
        piece = parts / f"{index:04}"
        if piece.exists() and piece.stat().st_size == end - start + 1:
            return piece
        for attempt in range(4):
            try:
                url = MODEL_URL + f"?chunk={index}&attempt={attempt}"
                req = Request(url,headers={"Range":f"bytes={start}-{end}"})
                with urlopen(req, timeout=90) as response, piece.open("wb") as out:
                    expected = f"bytes {start}-{end}/{MODEL_SIZE}"
                    if response.headers.get("Content-Range") != expected:
                        raise RuntimeError("Download server returned unexpected byte range")
                    shutil.copyfileobj(response,out)
                if piece.stat().st_size != end-start+1:
                    raise IOError("Incomplete model chunk")
                return piece
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(attempt+1)

    temp = target.with_suffix(".tmp")
    with ThreadPoolExecutor(max_workers=8) as pool, temp.open("wb") as out:
        count = (MODEL_SIZE+block-1)//block
        for i,piece in enumerate(pool.map(part,range(count)),start=1):
            with piece.open("rb") as src:
                shutil.copyfileobj(src,out)
            if i % 10 == 0:
                print(f"Model download: {i}/{count} parts",flush=True)
    if checksum(temp) != MODEL_HASH:
        raise RuntimeError("Model SHA-256 mismatch; remove incomplete parts and retry")
    os.replace(temp,target)
    for piece in parts.iterdir():
        if piece.name.isdigit():
            piece.unlink()


def fetch_binary(backend):
    name, expected_hash = PACKAGES[backend]
    local = ROOT / name
    if not local.exists() or checksum(local) != expected_hash:
        with urlopen(RELEASE+name,timeout=90) as response, local.open("wb") as out:
            shutil.copyfileobj(response,out)
    if checksum(local) != expected_hash:
        raise RuntimeError("Runtime SHA-256 mismatch")
    dest = ROOT / backend
    with zipfile.ZipFile(local) as archive:
        for item in archive.namelist():
            if not (dest / item).resolve().is_relative_to(dest.resolve()):
                raise RuntimeError("Invalid archive path")
        archive.extractall(dest)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=PACKAGES, default="vulkan")
    args=parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("This setup downloads Windows x64 binaries; set FOLEY_SD_CLI and FOLEY_SD_MODEL on other platforms.")
    ROOT.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(fetch_binary,args.backend),pool.submit(fetch_model)]
        for job in jobs:
            job.result()
    print("Verified model and runtime at",ROOT)
