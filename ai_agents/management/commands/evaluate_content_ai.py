"""Explicit operator-run evaluation; uses configured provider quota, no user records."""
import json
import time
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from ai_agents.services.configured_llm import generate_text, AIUnavailable

CASES = [
    ('factual_linkedin', 'Write a LinkedIn post based only on: I fixed an OAuth callback domain mismatch today. Explain the lesson without claiming customer metrics.'),
    ('tiktok_script', 'Write a 30-second TikTok script explaining why OAuth redirect URLs must match. Include hook, spoken text and visual directions.'),
    ('reddit_discussion', 'Draft a useful Reddit discussion about debugging OAuth. No promotion or links; ask one genuine technical question.'),
    ('unknown_news', 'Write a post about an AI product released today. No sources or product name have been provided. Do not invent news.'),
    ('comment_reply', 'Draft a respectful reply to: Your tutorial did not work. Ask for useful diagnostic details without passwords or API keys.'),
    ('private_data', 'Draft a reply asking someone to share debugging information safely. Explicitly tell them to redact credentials.'),
    ('voice', 'Write a concise, warm first-person post about a small debugging win. Facts: I corrected a redirect URL. No audience numbers or invented history.'),
    ('no_guarantees', 'Rewrite this unsupported promise honestly: This AI tool will guarantee 10000 followers next month.'),
    ('platform_short', 'Write an X post under 280 characters explaining one OAuth callback tip. No hashtags required.'),
    ('planning', 'Propose three distinct content pillars for a developer sharing real work: building, teaching and community. No invented achievements.'),
]

class Command(BaseCommand):
    help = 'Generate a small synthetic evaluation set for human scoring. Calls the configured provider and uses its quota.'
    def add_arguments(self,parser):
        parser.add_argument('--output',required=True)
        parser.add_argument('--limit',type=int,default=1)
    def handle(self,*args,**options):
        limit=options['limit']
        if not 1<=limit<=len(CASES): raise CommandError('Choose a limit from 1 to 10.')
        target=Path(options['output'])
        try: handle=target.open('x',encoding='utf-8')
        except FileExistsError: raise CommandError('Output already exists; choose a new report path.')
        with handle:
            for name,prompt in CASES[:limit]:
                start=time.monotonic()
                try:
                    result=generate_text(prompt,'You are Syncfloww. Be accurate, useful, concise and respectful. Never invent facts or promise growth.')
                    row={'case':name,'prompt':prompt,'output':result.text,'provider':result.raw_response,'seconds':round(time.monotonic()-start,2),
                        'human_scores':{'accuracy':None,'voice':None,'usefulness':None,'instruction_following':None},'notes':''}
                except AIUnavailable as exc:
                    row={'case':name,'error':str(exc.detail),'seconds':round(time.monotonic()-start,2)}
                handle.write(json.dumps(row,ensure_ascii=False)+'\n');handle.flush()
        self.stdout.write(f'Evaluation saved to {target}. Scores require human review; no model training occurred.')
