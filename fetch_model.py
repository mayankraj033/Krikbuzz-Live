"""Pin the exact Apache 2.0 model artifacts built into the Docker image."""
from hashlib import sha256
from pathlib import Path
from time import sleep
from urllib.request import urlopen
import sys

BASE = "https://huggingface.co/Xenova/flan-t5-small/resolve/311454e83bc784267fd7eef5940ee854144abbec/"
FILES = {
    "spiece.model": "d60acb128cf7b7f2536e8f38a5b18a05535c9e14c7a355904270e15b0945ea86",
    "onnx/encoder_model_quantized.onnx": "968ce399b8dcdfd4c36833db51e9f78f327f7272ee9e2777fc2b3c8693208e90",
    "onnx/decoder_model_quantized.onnx": "7f090cbd1281a9c896a070b424ceb18df45da6e78d16895a14c72387708db216",
}


def fetch(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, expected in FILES.items():
        dest = root / Path(name).name
        for attempt in range(3):
            try:
                digest = sha256()
                with urlopen(BASE + name, timeout=90) as source, dest.open("wb") as out:
                    while chunk := source.read(1024*1024):
                        digest.update(chunk)
                        out.write(chunk)
                if digest.hexdigest() != expected:
                    raise OSError("Model artifact did not match the pinned checksum")
                break
            except OSError:
                dest.unlink(missing_ok=True)
                if attempt == 2:
                    raise
                sleep(2 ** attempt)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
