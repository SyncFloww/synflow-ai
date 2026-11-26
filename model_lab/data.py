"""Validate private datasets and mask prompt tokens for supervised fine-tuning."""
import hashlib
import json
from pathlib import Path

BASE_MODEL = 'Qwen/Qwen3-4B-Instruct-2507'
BASE_REVISION = 'cdbee75f17c01a7cc42f958dc650907174af0554'


def read_records(path):
    path = Path(path)
    if path.stat().st_size > 10_000_000:
        raise ValueError('Dataset exceeds 10 MB.')
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        messages = row.get('messages') if isinstance(row, dict) else None
        if (not isinstance(messages, list) or len(messages) != 3
                or any(not isinstance(m, dict) for m in messages)
                or [m.get('role') for m in messages] != ['system', 'user', 'assistant']):
            raise ValueError('Each row must contain system, user, assistant messages, in order.')
        if any(not isinstance(m.get('content'), str) or not m['content'].strip()
               or len(m['content']) > 16000 for m in messages):
            raise ValueError('Messages must contain 1–16000 characters.')
        rows.append({'messages': [{'role': m['role'], 'content': m['content']} for m in messages]})
    if not rows:
        raise ValueError('Dataset is empty.')
    return rows


def fingerprint(text):
    return hashlib.sha256(' '.join(text.casefold().split()).encode('utf-8')).hexdigest()


def validate_split(train, holdout):
    if len(train) < 8 or len(holdout) < 2:
        raise ValueError('Need at least 8 training and 2 holdout examples for a smoke experiment.')
    # A rewritten instruction must not put the same answer in both sets, or vice versa.
    for index in (1, 2):
        left = {fingerprint(r['messages'][index]['content']) for r in train}
        right = {fingerprint(r['messages'][index]['content']) for r in holdout}
        if left & right:
            raise ValueError('Training and holdout share a prompt or answer. Group related examples before splitting.')


def encode_example(row, tokenizer, max_length):
    messages = row['messages']
    prefix = tokenizer.apply_chat_template(messages[:-1], tokenize=True, add_generation_prompt=True)
    full = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=False)
    if full[:len(prefix)] != prefix:
        raise ValueError('Chat template prefix mismatch; refusing incorrect loss masking.')
    if len(full) > max_length:
        # Never silently cut away the target answer and train on a partial response.
        raise ValueError('An example exceeds max_length. Shorten it or increase the training context.')
    if len(full) <= len(prefix):
        raise ValueError('An example has no assistant tokens.')
    return {'input_ids': full, 'attention_mask': [1] * len(full),
            'labels': [-100] * len(prefix) + full[len(prefix):]}
