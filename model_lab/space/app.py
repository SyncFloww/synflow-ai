"""Run as a PRIVATE Hugging Face ZeroGPU Space; never on the Django web server."""
import spaces  # Must precede torch imports for ZeroGPU CUDA emulation.
import json
import os
import re
import uuid

import gradio as gr
import torch
from huggingface_hub import hf_hub_download
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

from contract import (BASE_MODEL, BASE_REVISION, BASE_ALIAS, ADAPTER_ALIAS,
                      validate_request, validate_adapter_manifest)

os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
adapter_id = os.getenv('MODEL_ADAPTER_ID', '').strip()
adapter_revision = os.getenv('MODEL_ADAPTER_REVISION', '').strip()
alias = ADAPTER_ALIAS if adapter_id else BASE_ALIAS
manifest = None
if adapter_id:
    if not re.fullmatch(r'[a-f0-9]{40}', adapter_revision):
        raise RuntimeError('Pin MODEL_ADAPTER_REVISION to the uploaded adapter commit SHA.')
    with open(hf_hub_download(adapter_id, 'training_manifest.json', revision=adapter_revision)) as source:
        manifest = json.load(source)
    validate_adapter_manifest(manifest)

tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION, trust_remote_code=False)
model = AutoModelForCausalLM.from_pretrained(BASE_MODEL, revision=BASE_REVISION,
    trust_remote_code=False, use_safetensors=True, dtype=torch.float16, attn_implementation='sdpa')
if adapter_id:
    model = PeftModel.from_pretrained(model, adapter_id, revision=adapter_revision,
                                     is_trainable=False, use_safetensors=True)
# At module scope as required by ZeroGPU's CUDA emulation, not lazy-loaded per request.
model.to('cuda').eval()


@spaces.GPU(duration=45)
def generate(payload):
    try:
        messages, budget, temperature = validate_request(payload, alias)
        inputs = tokenizer.apply_chat_template(messages, add_generation_prompt=True,
            tokenize=True, return_dict=True, return_tensors='pt').to(model.device)
        input_length = inputs['input_ids'].shape[-1]
        if input_length + budget > 8192:
            return {'error': 'context_limit', 'model': alias}
        options = {'max_new_tokens': budget, 'do_sample': temperature > 0,
                   'pad_token_id': tokenizer.eos_token_id, 'use_cache': True}
        if temperature > 0:
            options.update(temperature=temperature, top_p=0.8, top_k=20)
        with torch.inference_mode():
            generated = model.generate(**inputs, **options)[0][input_length:]
        ended = generated.numel() > 0 and generated[-1].item() == tokenizer.eos_token_id
        text = tokenizer.decode(generated, skip_special_tokens=True).strip()
        if not text:
            return {'error': 'empty_response', 'model': alias}
        return {'id': 'syncflow-' + uuid.uuid4().hex, 'model': alias,
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': text},
                         'finish_reason': 'stop' if ended else 'length'}],
            'usage': {'prompt_tokens': input_length, 'completion_tokens': generated.numel()},
            'training': {'adapter_loaded': bool(adapter_id),
                         'human_evaluation': manifest.get('human_evaluation') if manifest else 'not_trained'}}
    except ValueError:
        return {'error': 'invalid_request', 'model': alias}
    except Exception:
        # Never return tracebacks, credentials, model paths or submitted brand data.
        return {'error': 'inference_failed', 'model': alias}


def preview(prompt):
    result = generate({'model': alias, 'messages': [
        {'role': 'system', 'content': 'Help plan and write clear, factual technology content. Never invent personal achievements. Ask for missing facts. Return a draft for human review.'},
        {'role': 'user', 'content': prompt}], 'max_tokens': 800})
    if result.get('error'):
        raise gr.Error('The model could not complete this request. Check prompt length and GPU availability.')
    text = result['choices'][0]['message']['content']
    if result['choices'][0]['finish_reason'] != 'stop':
        text += '\n\n[Output limit reached: shorten the request before using this draft.]'
    return text


status = ('Experimental Syncflow adapter loaded. Human review is still required.' if adapter_id else
          'Original Qwen weights are running. Syncflow-specific training has not happened yet.')
with gr.Blocks(title='Syncflow model lab', analytics_enabled=False) as demo:
    gr.Markdown('# Syncflow model lab\n' + status + '\n\nModel: `' + alias +
                '`\n\nPrivate pilot on shared, limited GPU capacity. Nothing here publishes to social media.')
    prompt = gr.Textbox(label='What would you like to draft?', lines=5)
    submit = gr.Button('Generate a draft', variant='primary')
    output = gr.Textbox(label='Draft for review', lines=12)
    submit.click(preview, inputs=[prompt], outputs=[output], api_name=False, concurrency_id='model')
    # Stable single-JSON API for the Django backend; the Hub protects the private Space.
    payload = gr.JSON(visible=False)
    response = gr.JSON(visible=False)
    api_button = gr.Button(visible=False)
    api_button.click(generate, inputs=[payload], outputs=[response], api_name='generate',
                     concurrency_id='model', concurrency_limit=1)
demo.queue(max_size=4, default_concurrency_limit=1)

if __name__ == '__main__':
    demo.launch(show_error=False)
