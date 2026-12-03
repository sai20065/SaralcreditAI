"""
QLoRA fine-tune of Qwen2.5-7B-Instruct on the Ledger SFT data.

Runs on the supercomputer under the shared `unsloth` conda env (read-only use;
nothing is installed into it). The live vLLM server keeps running, so this
process is hard-capped to a fraction of GPU0 and uses small batches.

    /home/apps/miniconda3/envs/unsloth/bin/python train_qlora.py \
        --data sft_train.jsonl --out ~/munimai/checkpoints/run1 --epochs 2
"""

from __future__ import annotations

import argparse
import json

import unsloth  # noqa: F401  (must import before transformers/peft)
import torch
from datasets import Dataset
from trl import SFTConfig, SFTTrainer
from unsloth import FastLanguageModel

BASE = "/home/admin/munimai/models/Qwen2.5-7B-Instruct-base"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--vram_fraction", type=float, default=0.45)
    args = ap.parse_args()

    # ~14.7 GB of the 32.7 GB card; vLLM already holds ~14.5 GB for itself.
    torch.cuda.set_per_process_memory_fraction(args.vram_fraction, 0)

    model, tok = FastLanguageModel.from_pretrained(
        model_name=BASE, max_seq_length=1024, load_in_4bit=True, dtype=None)
    model = FastLanguageModel.get_peft_model(
        model, r=16, lora_alpha=32, lora_dropout=0.0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        use_gradient_checkpointing="unsloth", random_state=7)

    rows = [json.loads(l) for l in open(args.data, encoding="utf-8") if l.strip()]
    texts = [tok.apply_chat_template(r["messages"], tokenize=False) for r in rows]
    ds = Dataset.from_dict({"text": texts})

    trainer = SFTTrainer(
        model=model, tokenizer=tok, train_dataset=ds,
        args=SFTConfig(
            output_dir=args.out, dataset_text_field="text", max_length=1024,
            per_device_train_batch_size=1, gradient_accumulation_steps=8,
            num_train_epochs=args.epochs, learning_rate=1e-4,
            lr_scheduler_type="cosine", warmup_ratio=0.05,
            optim="paged_adamw_8bit", bf16=True, logging_steps=1,
            save_strategy="no", report_to="none", seed=7),
    )
    trainer.train()
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)
    print("PEAK_VRAM_GB", torch.cuda.max_memory_allocated(0) / 1e9)
    print("SAVED", args.out)


if __name__ == "__main__":
    main()
