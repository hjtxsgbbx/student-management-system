"""Rebuild the optional local cover model from a pinned BAAI/bge-small-zh-v1.5 snapshot.

Run with the snapshot directory as the only argument. Requires numpy, tokenizers,
safetensors, torch and transformers only at export time. No network calls.
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
import numpy as np
import torch
from safetensors.numpy import load_file
from tokenizers import Tokenizer
from transformers import BertModel

OUTPUT = Path(__file__).resolve().parents[1] / "src/main/resources/covers"
HASHES = {
    "model.safetensors": "354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "config.json": "3853a7979202c348751b753e36f579c41d8da7d36af617d3d907e1fc9b441f2a",
}


def export(source):
    for filename, digest in HASHES.items():
        if hashlib.sha256((source / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected weights or tokenizer in {filename}")
    torch.set_num_threads(2)
    tokenizer = Tokenizer.from_file(str(source / "tokenizer.json"))
    vocab = json.loads((source / "tokenizer.json").read_text("utf8"))["model"]["vocab"]
    tokens = sorted(vocab, key=vocab.get)
    assert len(tokens) == 21128 and all("\n" not in t for t in tokens)
    examples = [name for line in (OUTPUT / "topics.txt").read_text("utf8").splitlines()
                for name in line.split()[1:]]
    tokenizer.enable_padding()
    batch = tokenizer.encode_batch(examples)
    model = BertModel.from_pretrained(str(source), local_files_only=True, use_safetensors=True).eval()
    with torch.inference_mode():
        vectors = model(input_ids=torch.tensor([v.ids for v in batch]),
                        attention_mask=torch.tensor([v.attention_mask for v in batch]))
        references = torch.nn.functional.normalize(vectors.last_hidden_state[:, 0], dim=1).numpy()
    weights = load_file(source / "model.safetensors")
    (OUTPUT / "vocab.txt").write_text("\n".join(tokens) + "\n", encoding="utf8", newline="\n")
    with (OUTPUT / "bge-q8.bin").open("wb") as stream:
        def floats(data):
            stream.write(data.astype(">f4").tobytes())

        def matrix(name):
            data = weights[name]
            scale = np.maximum(np.max(np.abs(data), axis=1), 1e-12) / 127
            floats(scale)
            stream.write(np.rint(data / scale[:, None]).clip(-127, 127).astype("i1").tobytes())

        def pair(name):
            floats(weights[name + ".weight"])
            floats(weights[name + ".bias"])

        stream.write(b"BGE1")
        stream.write(struct.pack(">I", len(examples)))
        stream.write(hashlib.sha256((OUTPUT / "topics.txt").read_text("utf8").strip().encode()).digest())
        floats(references)
        matrix("embeddings.word_embeddings.weight")
        floats(weights["embeddings.position_embeddings.weight"][:34] + weights["embeddings.token_type_embeddings.weight"][0])
        pair("embeddings.LayerNorm")
        for layer in range(4):
            prefix = f"encoder.layer.{layer}."
            for name in ("attention.self.query", "attention.self.key", "attention.self.value",
                         "attention.output.dense", "intermediate.dense", "output.dense"):
                matrix(prefix + name + ".weight")
                floats(weights[prefix + name + ".bias"])
                if name.endswith("output.dense"):
                    pair(prefix + name.replace("dense", "LayerNorm"))
    print(len(examples), "reference titles", (OUTPUT / "bge-q8.bin").stat().st_size, "bytes")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
