---
title: Syncflow model lab
emoji: 🧠
colorFrom: purple
colorTo: blue
sdk: gradio
sdk_version: 5.49.1
app_file: app.py
python_version: '3.10'
pinned: false
---

# Syncflow model lab

Keep this Space **Private**. The Hugging Face gateway is its authentication boundary.
The backend requires a read token scoped to this Space; never expose that token to the frontend.

Runs actual Qwen/Qwen3-4B-Instruct-2507 weights on ZeroGPU, pinned to revision
cdbee75f17c01a7cc42f958dc650907174af0554. This base model uses Apache-2.0; preserve
its license and notices. It is a practical experiment candidate, not a claim of best quality.
No third-party inference API substitutes for this model.

Initially the UI says **original Qwen weights**, because no Syncflow adapter is loaded.
After training and reviewing a private adapter, add these Space variables:

- MODEL_ADAPTER_ID: your private model repository ID.
- MODEL_ADAPTER_REVISION: its exact 40-character commit SHA.
- HF_TOKEN (secret): a read token scoped to that private adapter repository.

The trained alias becomes syncflow-qwen3-4b-v1. The base alias is syncflow-qwen3-4b-base.
A missing or incompatible configured adapter fails startup rather than quietly using base weights.
The UI always calls the adapter experimental until a real release evaluation has been completed.

API: POST /gradio_api/call/generate with {"data": [chat_completion_payload]}, then
GET /gradio_api/call/generate/{event_id}. Both requests need a Hub Bearer token because
the Space is private. JSON output is prompted, not grammar-constrained; Django validates it.
Quota exhaustion, cold starts and GPU queues can fail requests. Do not use this free pilot
as a guaranteed unattended production service. No input/output logging or training collection
is implemented here; Hugging Face's own hosting/data policies also apply.

Training notebook and setup: https://github.com/SyncFloww/synflow-ai/tree/main/model_lab
