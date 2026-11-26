"""Call our private Gradio model Space. No hosted-provider fallback or retries."""
import json
import os
import re
import time
from urllib.parse import urlsplit

import requests


def model_config():
    url = os.getenv('SYNCFLOW_MODEL_URL', '').strip().rstrip('/')
    token = os.getenv('SYNCFLOW_MODEL_TOKEN', '').strip()
    model = os.getenv('AI_MODEL', '').strip()
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname
            or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*\.hf\.space', parsed.hostname)
            or parsed.netloc != parsed.hostname or parsed.path or parsed.query or parsed.fragment):
        raise ValueError('SYNCFLOW_MODEL_URL must be the HTTPS root URL of your private Hugging Face Space.')
    if not token or not model:
        raise ValueError('Set SYNCFLOW_MODEL_TOKEN and AI_MODEL for the private model Space.')
    return url, token, model


def _check_response(response):
    # Do not forward the Hub token or brand text across a redirect.
    if 300 <= response.status_code < 400:
        raise ValueError('The model Space redirected the request.')
    response.raise_for_status()


def parse_events(lines, deadline):
    """Bound streamed output and total wall time, including heartbeat-only queues."""
    event = ''
    data = []
    size = 0
    for line in lines:
        if time.monotonic() > deadline:
            raise requests.Timeout()
        if isinstance(line, bytes):
            line = line.decode('utf-8')
        size += len(line.encode('utf-8'))
        if size > 131072:
            raise ValueError('Model response exceeds its limit.')
        if line.startswith('event:'):
            event = line[6:].strip()
        elif line.startswith('data:'):
            data.append(line[5:].lstrip())
        elif not line:
            if event == 'error':
                # Gradio error bodies can contain prompts, tokens or private repo names.
                raise ValueError('Model generation failed or its GPU quota is exhausted.')
            if event == 'complete':
                result = json.loads('\n'.join(data))
                if not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict):
                    raise ValueError('Unexpected model result.')
                return result[0]
            event, data = '', []
    raise ValueError('Model response ended before completion.')


def generate_owned(prompt, system_prompt, json_output):
    url, token, model = model_config()
    if json_output:
        system_prompt += '\nReturn one valid JSON object only, without markdown or commentary.'
    payload = {
        'model': model,
        'messages': [{'role': 'system', 'content': system_prompt}, {'role': 'user', 'content': prompt}],
        'max_tokens': 1400,
        'temperature': 0.7,
        'response_format': {'type': 'json_object' if json_output else 'text'},
    }
    headers = {'Authorization': f'Bearer {token}'}
    deadline = time.monotonic() + 50
    with requests.post(url + '/gradio_api/call/generate', headers=headers,
                       json={'data': [payload]}, timeout=(5, 10), allow_redirects=False) as response:
        _check_response(response)
        if len(response.content) > 4096:
            raise ValueError('Unexpected model queue response.')
        event_id = response.json().get('event_id', '')
    if not isinstance(event_id, str) or not re.fullmatch(r'[a-f0-9]{32}', event_id):
        raise ValueError('Unexpected model queue identifier.')
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise requests.Timeout()
    with requests.get(url + '/gradio_api/call/generate/' + event_id, headers=headers,
                      stream=True, timeout=(5, min(20, remaining)), allow_redirects=False) as response:
        _check_response(response)
        data = parse_events(response.iter_lines(chunk_size=512), deadline)
    if data.get('error'):
        raise ValueError('The model could not complete this request.')
    if data.get('model') != model:
        raise ValueError('The deployed model does not match AI_MODEL.')
    return data, model
