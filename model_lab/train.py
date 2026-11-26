"""Train and save a QLoRA adapter, keeping the base weights and private data separate.

python -m model_lab.train --train private-training-split/train.jsonl \
    --holdout private-training-split/holdout.jsonl --output private-model-run --consent
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from .data import BASE_MODEL, BASE_REVISION, read_records, validate_split, encode_example


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--holdout', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--consent', action='store_true', help='Confirm rights and review of both datasets.')
    parser.add_argument('--max-length', type=int, choices=[512, 1024, 2048], default=1024)
    parser.add_argument('--epochs', type=int, choices=[1, 2, 3], default=2)
    parser.add_argument('--max-steps', type=int, default=-1, help='Use 2 for a pipeline smoke run, not a release.')
    args = parser.parse_args()
    if not args.consent:
        parser.error('Review permissions and personal information first, then pass --consent.')
    if args.max_steps != -1 and not 1 <= args.max_steps <= 500:
        parser.error('max-steps must be -1 or 1–500.')
    if args.output.exists():
        parser.error('Output exists; choose a new directory to preserve earlier checkpoints.')
    train, holdout = read_records(args.train), read_records(args.holdout)
    validate_split(train, holdout)
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    os.environ['WANDB_DISABLED'] = 'true'
    import torch
    from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig,
                              DataCollatorForSeq2Seq, Trainer, TrainingArguments, set_seed)
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    if not torch.cuda.is_available():
        parser.error('Select a GPU notebook runtime first. Training on the web server is unsupported.')
    set_seed(3407)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION, trust_remote_code=False)
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = 'right'
    train_tokens = [encode_example(r, tokenizer, args.max_length) for r in train]
    holdout_tokens = [encode_example(r, tokenizer, args.max_length) for r in holdout]
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
                              bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype)
    model = AutoModelForCausalLM.from_pretrained(BASE_MODEL, revision=BASE_REVISION,
        trust_remote_code=False, use_safetensors=True, quantization_config=quant,
        device_map={'': 0}, dtype=dtype, attn_implementation='sdpa')
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
        target_modules='all-linear', bias='none', task_type='CAUSAL_LM'))
    model.print_trainable_parameters()
    args.output.mkdir(parents=True)
    training_args = TrainingArguments(output_dir=str(args.output / 'checkpoints'),
        num_train_epochs=args.epochs, max_steps=args.max_steps,
        per_device_train_batch_size=1, per_device_eval_batch_size=1,
        gradient_accumulation_steps=8, gradient_checkpointing=True,
        gradient_checkpointing_kwargs={'use_reentrant': False},
        learning_rate=1e-4, warmup_ratio=0.05, lr_scheduler_type='cosine',
        optim='paged_adamw_8bit', fp16=dtype == torch.float16, bf16=dtype == torch.bfloat16,
        logging_steps=1, eval_strategy='epoch', save_strategy='epoch', save_total_limit=2,
        report_to='none', seed=3407, data_seed=3407, remove_unused_columns=False,
        prediction_loss_only=True, dataloader_num_workers=0)
    trainer = Trainer(model=model, args=training_args, train_dataset=train_tokens,
        eval_dataset=holdout_tokens, processing_class=tokenizer,
        data_collator=DataCollatorForSeq2Seq(tokenizer, padding=True, label_pad_token_id=-100))
    # Loss can detect obvious regressions; it does not replace human quality evaluation.
    before = trainer.evaluate()
    result = trainer.train()
    after = trainer.evaluate()
    adapter = args.output / 'adapter'
    model.save_pretrained(adapter, safe_serialization=True)
    tokenizer.save_pretrained(adapter)
    manifest = {'base_model': BASE_MODEL, 'base_revision': BASE_REVISION,
        'training_examples': len(train), 'holdout_examples': len(holdout),
        'train_sha256': hashlib.sha256(args.train.read_bytes()).hexdigest(),
        'holdout_sha256': hashlib.sha256(args.holdout.read_bytes()).hexdigest(),
        'max_length': args.max_length, 'seed': 3407, 'steps': result.global_step,
        'smoke_run': args.max_steps != -1, 'base_eval_loss': before['eval_loss'],
        'adapter_eval_loss': after['eval_loss'], 'human_evaluation': 'pending',
        'release_approved': False}
    (adapter / 'training_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    # Do not upload data, checkpoints or model weights automatically.
    (adapter / 'README.md').write_text(
        '---\nbase_model: ' + BASE_MODEL + '\nlicense: apache-2.0\nlibrary_name: peft\n'
        'pipeline_tag: text-generation\ntags:\n- lora\n- syncflow\n---\n'
        '# Syncflow experimental adapter\n\nQLoRA adaptation on owner-reviewed examples. '
        'Base model license: Apache-2.0. Preserve the upstream license and notices. '
        'Not approved for production; human quality evaluation is pending. '
        'No dataset is included. See training_manifest.json for run provenance.\n')
    print('Adapter saved. Review held-out outputs before choosing it for the hosted model.')


if __name__ == '__main__':
    main()
