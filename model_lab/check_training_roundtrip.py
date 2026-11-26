"""CPU plumbing checks. These do NOT train or evaluate the actual 4B model.

Run in the separate model environment: python -m unittest model_lab.check_training_roundtrip
"""
import copy
import tempfile
import unittest
from pathlib import Path

import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import Qwen3Config, Qwen3ForCausalLM, Trainer, TrainingArguments, default_data_collator


class AdapterRoundTrip(unittest.TestCase):
    def test_trainable_weights_change_and_saved_adapter_reloads(self):
        torch.manual_seed(3407)
        config = Qwen3Config(vocab_size=128, hidden_size=32, intermediate_size=64,
            num_hidden_layers=1, num_attention_heads=2, num_key_value_heads=1,
            head_dim=16, max_position_embeddings=128, pad_token_id=0)
        base = Qwen3ForCausalLM(config)
        original_base = copy.deepcopy(base.state_dict())
        model = get_peft_model(base, LoraConfig(r=2, lora_alpha=4,
            target_modules='all-linear', bias='none', task_type='CAUSAL_LM'))
        rows = [{'input_ids': [1, 2, 3, 4, 10 + i, 20, 30, 2], 'attention_mask': [1] * 8,
                 'labels': [-100] * 4 + [10 + i, 20, 30, 2]} for i in range(4)]
        with tempfile.TemporaryDirectory() as directory:
            trainer = Trainer(model=model, train_dataset=rows, data_collator=default_data_collator,
                args=TrainingArguments(output_dir=directory, max_steps=2,
                    per_device_train_batch_size=1, learning_rate=0.01, use_cpu=True,
                    save_strategy='no', report_to='none', disable_tqdm=True))
            trainer.train()
            self.assertTrue(any(torch.count_nonzero(p).item() > 0
                for name, p in model.named_parameters() if 'lora_B' in name))
            saved = Path(directory) / 'adapter'
            model.save_pretrained(saved, safe_serialization=True)
            self.assertTrue((saved / 'adapter_model.safetensors').exists())
            reloaded_base = Qwen3ForCausalLM(config)
            reloaded_base.load_state_dict(original_base)
            reloaded = PeftModel.from_pretrained(reloaded_base, saved).eval()
            model.eval()
            ids = torch.tensor([[1, 2, 3, 4]])
            with torch.inference_mode():
                self.assertTrue(torch.allclose(model(ids).logits, reloaded(ids).logits, atol=1e-5))


if __name__ == '__main__':
    unittest.main()
