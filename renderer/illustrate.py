"""Local SD1.5/LCM concept-art generation for the film renderer.

Install with python renderer/setup_illustration.py. Linux workers can point
FOLEY_SD_CLI and FOLEY_SD_MODEL at their own stable-diffusion.cpp build and
the same DreamShaper 8 LCM checkpoint. Inference never calls a service.
"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile


RUNTIME = Path(__file__).resolve().parents[1] / ".runtime" / "illustration"
MODEL_NAME = "DreamShaper8_LCM_q4_0.gguf"
NEGATIVE = (
    "watermark, letters, typography, caption, border, split screen, contact sheet, "
    "stock illustration, glossy plastic, low contrast, oversaturated, malformed objects"
)


def _runtime():
    override = os.environ.get("FOLEY_SD_CLI")
    if override:
        cli = Path(override)
    else:
        cli = RUNTIME / "vulkan" / "sd-cli.exe"
        if not cli.is_file():
            cli = RUNTIME / "cpu" / "sd-cli.exe"
    model = Path(os.environ.get("FOLEY_SD_MODEL", RUNTIME / MODEL_NAME))
    if not cli.is_file() or not model.is_file():
        raise FileNotFoundError(
            "Local illustration model or runtime missing. Run "
            "'python renderer/setup_illustration.py' to install the verified files."
        )
    return cli, model


def generate_image(prompt, path, seed, width=512, height=512):
    """Diffuse a PNG from the supplied shot prompt. Returns the actual path."""
    if not prompt.strip():
        raise ValueError("An illustration needs a nonempty scene prompt")
    if any(v % 64 or not 128 <= v <= 1024 for v in (width,height)):
        raise ValueError("Frame dimensions must be 128–1024 and divisible by 64")
    target = Path(path).resolve()
    if target.suffix.lower() != ".png":
        raise ValueError("Generated illustration output must use .png")
    target.parent.mkdir(parents=True, exist_ok=True)
    cli, model = _runtime()
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".illustration-") as work:
        result = Path(work) / "frame.png"
        # Prompts travel through UTF-8 files so a spoken multilingual brief
        # survives the Windows process boundary without shell interpolation.
        brief = Path(work) / "prompt.txt"
        brief.write_text(prompt,encoding="utf-8")
        cmd = [
            str(cli), "-m", str(model), "--prompt-file",str(brief), "-n", NEGATIVE,
            "-s", str(int(seed) & 0x7fffffff), "-W", str(width), "-H", str(height),
            "--sampling-method","lcm","--steps","6","--cfg-scale","1.5",
            "--backend",os.environ.get("FOLEY_SD_BACKEND","te=cpu,vae=cpu"),
            "-t",str(min(8, os.cpu_count() or 2)), "-o",str(result),
        ]
        attempt = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=480,
            encoding="utf-8",errors="replace", check=False,
        )
        if attempt.returncode or not result.is_file():
            raise RuntimeError(f"Local image generation failed ({attempt.returncode}): {attempt.stdout[-1800:]}")
        with result.open("rb") as f:
            header = f.read(24)
        if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II",header[16:24]) != (width,height):
            raise RuntimeError("Image worker returned an invalid or incorrectly sized PNG")
        os.replace(result,target)
    return target


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt")
    parser.add_argument("output",type=Path)
    parser.add_argument("--seed",type=int,default=421)
    parser.add_argument("--width",type=int,default=512)
    parser.add_argument("--height",type=int,default=512)
    args=parser.parse_args()
    print(generate_image(args.prompt,args.output,args.seed,args.width,args.height))
