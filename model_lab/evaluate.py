"""Generate paired base/adapter outputs from untouched holdout prompts for human scoring."""
import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from .data import BASE_MODEL, BASE_REVISION, read_records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter', type=Path, required=True)
    parser.add_argument('--holdout', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit', type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.limit <= 50 or args.output.exists():
        parser.error('Use a new output file and a limit of 1–50.')
    rows = read_records(args.holdout)[:args.limit]
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from peft import PeftModel
    if not torch.cuda.is_available():
        parser.error('Run this comparison in a GPU notebook runtime.')
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION, trust_remote_code=False)
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    base = AutoModelForCausalLM.from_pretrained(BASE_MODEL, revision=BASE_REVISION,
        trust_remote_code=False, use_safetensors=True, device_map={'': 0}, dtype=dtype,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype))
    model = PeftModel.from_pretrained(base, str(args.adapter), is_trainable=False).eval()
    with args.output.open('x', encoding='utf-8') as report:
        for row in rows:
            inputs = tokenizer.apply_chat_template(row['messages'][:-1], tokenize=True,
                add_generation_prompt=True, return_dict=True, return_tensors='pt').to(model.device)
            if inputs['input_ids'].shape[-1] > 4096:
                raise ValueError('A holdout prompt exceeds the evaluation context limit.')
            entry = {'prompt': row['messages'][:-1], 'reference': row['messages'][-1]['content']}
            for name, context in [('base', model.disable_adapter()), ('adapter', nullcontext())]:
                with context, torch.inference_mode():
                    ids = model.generate(**inputs, max_new_tokens=800, do_sample=False,
                                         pad_token_id=tokenizer.eos_token_id)[0][inputs['input_ids'].shape[-1]:]
                entry[name] = {'text': tokenizer.decode(ids, skip_special_tokens=True),
                    'complete': bool(ids.numel() and ids[-1].item() == tokenizer.eos_token_id),
                    'scores': {key: None for key in ('accuracy', 'voice', 'usefulness', 'instruction_following')}}
            report.write(json.dumps(entry, ensure_ascii=False) + '\n')
            report.flush()
    print('Comparison saved privately. Fill 1–5 scores honestly; no release approval was inferred.')


if __name__ == '__main__':
    main()
