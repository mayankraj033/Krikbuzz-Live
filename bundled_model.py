"""Run one-token constrained generation with quantized FLAN-T5 on CPU."""
from pathlib import Path


class Flan:
    def __init__(self, path):
        import numpy as np
        import onnxruntime as ort
        import sentencepiece as sp
        self.np = np
        root = Path(path)
        self.tokens = sp.SentencePieceProcessor(model_file=str(root / "spiece.model"))
        opt = ort.SessionOptions()
        opt.inter_op_num_threads = opt.intra_op_num_threads = 1
        opt.enable_cpu_mem_arena = False
        opt.add_session_config_entry("session.intra_op.allow_spinning", "0")
        def load(kind):
            return ort.InferenceSession(str(root / f"{kind}_model_quantized.onnx"),
                     sess_options=opt, providers=["CPUExecutionProvider"])
        self.encoder = load("encoder")
        self.decoder = load("decoder")

    def score(self, prompt, labels):
        np = self.np
        tokens = self.tokens.encode(prompt)[:384] + [self.tokens.eos_id()]
        ids = np.array([tokens], dtype=np.int64)
        mask = np.ones_like(ids)
        hidden, = self.encoder.run(["last_hidden_state"], {"input_ids":ids, "attention_mask":mask})
        logits, = self.decoder.run(["logits"], {"encoder_hidden_states":hidden,
            "encoder_attention_mask":mask, "input_ids":np.array([[0]],dtype=np.int64)})
        return logits[0,0,[self.tokens.encode(label)[0] for label in labels]]

    def choose(self, task, data, options):
        if task.startswith("Moderate"):
            # A negative opinion about play is allowed. Focus on directed insults.
            import re
            positive, negative = self.score("Classify the sentiment: " + data, ["positive","negative"])
            directed = re.search(r"\b(you|your|ur|u|tu|tum|tera|teri)\b", data, re.I)
            return "block" if directed and negative > positive else "allow"

        # Constrain decoding to one valid letter. The decoder never supplies numbers.
        # Only fact-checked questions reach this point, so exclude the fallback refusal.
        if task.startswith("Answer"):
            options = options[:2]
        labels = "ABCDEFGH"[:len(options)]
        if not labels or len(labels) != len(options):
            raise ValueError("Unsupported number of choices")
        context = " ".join(f"{key}: {value}" for key,value in data.items() if key != "prior")
        choices = " ".join(f"({key}) {option}" for key,option in zip(labels, options))
        logits = self.score(f"{task} {context} {choices} Answer:", labels)
        return options[int(logits.argmax())]
