"""Download the optional offline audio models into the project runtime."""
from pathlib import Path
from huggingface_hub import snapshot_download

root = Path(__file__).resolve().parents[1] / ".runtime"
if __name__ == "__main__":
    snapshot_download("Systran/faster-whisper-tiny",local_dir=root/"whisper-tiny",
                      allow_patterns=["config.json","model.bin","tokenizer.json","vocabulary.txt"])
    snapshot_download("zeropointnine/yamnet-onnx",revision="ac2ca3bd45d12ec1f19f1144205ea529b4e9dedf",
                      local_dir=root/"yamnet",allow_patterns=["yamnet.onnx","yamnet_class_map.csv"])

