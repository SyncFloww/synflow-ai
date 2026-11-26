"""Small, dependency-free request validator shared by API and playground."""
BASE_MODEL = 'Qwen/Qwen3-4B-Instruct-2507'
BASE_REVISION = 'cdbee75f17c01a7cc42f958dc650907174af0554'
BASE_ALIAS = 'syncflow-qwen3-4b-base'
ADAPTER_ALIAS = 'syncflow-qwen3-4b-v1'


def validate_request(payload, alias):
    if not isinstance(payload, dict) or payload.get('model') != alias:
        raise ValueError('Select the deployed model alias.')
    messages = payload.get('messages')
    if not isinstance(messages, list) or not 1 <= len(messages) <= 10:
        raise ValueError('Provide 1–10 messages.')
    cleaned = []
    for message in messages:
        if (not isinstance(message, dict) or message.get('role') not in ('system', 'user', 'assistant')
                or not isinstance(message.get('content'), str)):
            raise ValueError('Messages need a role and text.')
        cleaned.append({'role': message['role'], 'content': message['content']})
    if cleaned[-1]['role'] != 'user' or not cleaned[-1]['content'].strip():
        raise ValueError('End with a nonempty user message.')
    if sum(len(m['content']) for m in cleaned) > 20000:
        raise ValueError('Shorten the request to 20000 characters.')
    budget = payload.get('max_tokens', 800)
    if type(budget) is not int or not 1 <= budget <= 1400:
        raise ValueError('max_tokens must be 1–1400.')
    temperature = payload.get('temperature', 0.7)
    if type(temperature) not in (int, float) or not 0 <= temperature <= 1:
        raise ValueError('temperature must be 0–1.')
    mode = payload.get('response_format', {'type': 'text'})
    if not isinstance(mode, dict) or mode.get('type') not in ('text', 'json_object'):
        raise ValueError('Choose text or json_object output.')
    if mode['type'] == 'json_object':
        cleaned.insert(0, {'role': 'system', 'content': 'Return only a valid JSON object. Do not wrap it in markdown.'})
    return cleaned, budget, temperature


def validate_adapter_manifest(manifest):
    if (manifest.get('base_model') != BASE_MODEL or manifest.get('base_revision') != BASE_REVISION
            or not isinstance(manifest.get('steps'), int) or manifest['steps'] < 1):
        raise ValueError('Adapter provenance does not match the pinned base model.')
