"""Install the optional local CPU director on Windows. No cloud credentials required."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import zipfile
import requests

ROOT = Path(__file__).resolve().parents[1] / ".runtime" / "director"
ROOT.mkdir(parents=True, exist_ok=True)
MODEL = "Qwen3-4B-Q4_K_M.gguf"

def download(url, name, digest):
    path = ROOT / name
    if path.exists() and hashlib.file_digest(path.open("rb"), "sha256").hexdigest() == digest:
        return path
    temp = path.with_suffix(".part")
    checksum = hashlib.sha256()
    with requests.get(url, stream=True, timeout=(30, 120)) as response, temp.open("wb") as out:
        response.raise_for_status()
        for chunk in response.iter_content(1024 * 1024):
            out.write(chunk)
            checksum.update(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError("Downloaded file failed its integrity check")
    temp.replace(path)
    return path

def get_model():
    base = "https://huggingface.co"
    info = requests.get(base + "/api/models/Qwen/Qwen3-4B-GGUF/tree/main", timeout=30).json()
    entry = next(item for item in info if item["path"] == MODEL)
    download(base + "/Qwen/Qwen3-4B-GGUF/resolve/main/" + MODEL, MODEL, entry["lfs"]["oid"])

def get_runner():
    tag = "b12914"
    rel = requests.get("https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/" + tag, timeout=30).json()
    item = next(a for a in rel["assets"] if a["name"].endswith("bin-win-cpu-x64.zip"))
    path = download(item["browser_download_url"], "llama.zip", item["digest"].split(":")[1])
    with zipfile.ZipFile(path) as archive:
        archive.extractall(ROOT / "bin")

if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        tasks = [pool.submit(fn) for fn in (get_model, get_runner)]
        for task in tasks:
            task.result()

