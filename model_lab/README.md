# Syncflow model pilot

The private [model Space](https://huggingface.co/spaces/JPartner/syncflow-model-lab) runs the original Qwen weights until a compatible adapter is explicitly selected. Use the Space directly to test the base model before changing production.

1. In Content calendar → Writing examples, save and export your reviewed prompt/answer pairs. Ten distinct pairs are the pipeline minimum. Remove personal information and exclude other brands’ material.
2. Open [the training notebook](https://colab.research.google.com/github/SyncFloww/synflow-ai/blob/main/model_lab/train_syncflow.ipynb) using a free GPU runtime if available. If the repository is private, download the notebook and repository ZIP while signed in. Upload the notebook to Colab and extract the ZIP into /content/syncflow-source before running the first cell. Keep all examples in your private runtime.
3. Train the adapter, download it before the runtime expires, compare base and adapter outputs on held-out prompts, and score voice, accuracy, usefulness and instruction following. Do not promote a smoke run.
4. For a personal pilot, upload the adapter privately and configure the Space as described in space/README.md. Keep the trained personal adapter away from other customers: the backend provider selection is global, not brand-specific. Only deploy it to an isolated personal pilot backend.
5. After a successful direct test, set backend AI_PROVIDER=syncflow, AI_MODEL=syncflow-qwen3-4b-base (or syncflow-qwen3-4b-v1 after adapter testing), SYNCFLOW_MODEL_URL to the private Space’s HTTPS .hf.space origin and SYNCFLOW_MODEL_TOKEN to a read-only token scoped to the Space. Redeploy the existing backend; never put the token in Vite variables. Roll back by restoring the previous provider/model and redeploying.

The original model is Apache-2.0 licensed. The adapter is the Syncflow-specific learned component. Training does not grant the AI new social API permissions. The free Space has shared quota and is for testing.
