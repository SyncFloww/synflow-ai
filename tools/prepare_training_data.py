"""Prepare an owner-reviewed JSONL export for a later training experiment.

No network, model downloads or training. Never use private conversations or scraped text.
Run: python tools/prepare_training_data.py reviewed.jsonl output-directory
"""
import argparse
import hashlib
import json
from pathlib import Path


def split_records(lines):
    records = {}
    for line in lines:
        if not line.strip(): continue
        row = json.loads(line)
        messages = row.get('messages')
        if not isinstance(messages, list) or [m.get('role') for m in messages if isinstance(m,dict)] != ['system','user','assistant']:
            raise ValueError('Each record must contain system, user and assistant messages in order.')
        if any(not isinstance(m.get('content'),str) or not m['content'].strip() for m in messages):
            raise ValueError('Each message needs nonempty text.')
        if any(len(m['content'])>16000 for m in messages): raise ValueError('Message exceeds the dataset limit.')
        # Deduplicate identical answers, even when the prompt was rewritten.
        digest=hashlib.sha256(' '.join(messages[-1]['content'].split()).encode()).hexdigest()
        records.setdefault(digest, {'messages':[{'role':m['role'],'content':m['content']} for m in messages]})
    if len(records)<10: raise ValueError('Collect at least 10 distinct reviewed examples before preparing a split. More are needed for a useful training run.')
    ordered=[row for _,row in sorted(records.items())]
    holdout=max(1,len(ordered)//5)
    return ordered[holdout:],ordered[:holdout]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.input.stat().st_size>10_000_000: parser.error('Input exceeds 10 MB.')
    train,evaluation=split_records(args.input.read_text(encoding='utf-8').splitlines())
    # Avoid silently overwriting an existing reviewed training/holdout split.
    args.output.mkdir(parents=True,exist_ok=False)
    for name,rows in [('train',train),('holdout',evaluation)]:
        (args.output/(name+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    (args.output/'README.txt').write_text(f'Training examples: {len(train)}\nHoldout examples: {len(evaluation)}\nReview permissions and remove personal data before upload. Keep this directory private. Do not train on holdout examples. This operation did not train a model.\n')
    print(f'Prepared {len(train)} training and {len(evaluation)} holdout examples.')

if __name__=='__main__': main()
