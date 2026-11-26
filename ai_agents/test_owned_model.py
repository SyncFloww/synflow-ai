import json
import os
import time
from unittest.mock import patch, Mock

import requests
from django.test import SimpleTestCase

from ai_agents.services.configured_llm import AIUnavailable, generate_text
from ai_agents.services.owned_model import model_config, parse_events
from model_lab.data import encode_example, validate_split
from model_lab.space.contract import validate_request, validate_adapter_manifest, BASE_MODEL, BASE_REVISION


ENV = {'AI_PROVIDER': 'syncflow', 'AI_MODEL': 'syncflow-qwen3-4b-base',
       'SYNCFLOW_MODEL_URL': 'https://jpartner-syncflow-model-lab.hf.space',
       'SYNCFLOW_MODEL_TOKEN': 'test-token-never-a-real-secret'}


def response(data, lines=None, status=200):
    result = Mock(status_code=status, content=json.dumps(data).encode())
    result.json.return_value = data
    result.iter_lines.return_value = lines or []
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=None)
    return result


class OwnedModelTests(SimpleTestCase):
    @patch.dict(os.environ, ENV)
    def test_configuration_rejects_redirect_targets_and_unsafe_urls(self):
        for url in ['http://a.hf.space', 'https://example.org', 'https://a.hf.space.evil.org',
                    'https://name:token@a.hf.space', 'https://a.hf.space/path',
                    'https://a.hf.space?secret=1', 'https://a.hf.space:443']:
            with self.subTest(url=url), patch.dict(os.environ, {'SYNCFLOW_MODEL_URL': url}):
                with self.assertRaises(ValueError):
                    model_config()

    @patch.dict(os.environ, ENV)
    @patch('ai_agents.services.owned_model.requests.get')
    @patch('ai_agents.services.owned_model.requests.post')
    def test_owned_model_auth_and_json_generation(self, post, get):
        data = {'model': ENV['AI_MODEL'], 'choices': [{'finish_reason': 'stop',
                'message': {'content': '{"caption":"Real model draft"}'}}]}
        post.return_value = response({'event_id': 'a' * 32})
        get.return_value = response({}, ['event: heartbeat', 'data: null', '',
            'event: complete', 'data: ' + json.dumps([data]), ''])
        result = generate_text('Write a post', 'Use known facts', json_output=True)
        self.assertEqual(result.structured_data['caption'], 'Real model draft')
        self.assertEqual(result.raw_response['provider'], 'syncflow')
        for call in (post.call_args, get.call_args):
            self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer ' + ENV['SYNCFLOW_MODEL_TOKEN'])
            self.assertIs(call.kwargs['allow_redirects'], False)
        self.assertEqual(post.call_count, 1)

    @patch.dict(os.environ, ENV)
    @patch('ai_agents.services.owned_model.requests.get')
    @patch('ai_agents.services.owned_model.requests.post')
    def test_redirects_invalid_events_and_error_bodies_fail_closed(self, post, get):
        for event in ['../../admin', 'https://evil.org', '', None]:
            post.return_value = response({'event_id': event})
            with self.assertRaises(AIUnavailable):
                generate_text('draft')
        get.assert_not_called()
        post.return_value = response({}, status=307)
        with self.assertRaises(AIUnavailable):
            generate_text('draft')
        post.return_value = response({'event_id': 'b' * 32})
        get.return_value = response({}, ['event: error', 'data: "private-provider-body"', ''])
        with self.assertRaises(AIUnavailable) as error:
            generate_text('draft')
        self.assertNotIn('private-provider-body', str(error.exception))

    @patch.dict(os.environ, ENV)
    @patch('ai_agents.services.owned_model.requests.get')
    @patch('ai_agents.services.owned_model.requests.post')
    def test_model_mismatch_truncation_and_invalid_json_are_not_saved(self, post, get):
        post.return_value = response({'event_id': 'c' * 32})
        for alias, finish, text in [('wrong-model', 'stop', '{}'),
                                    (ENV['AI_MODEL'], 'length', 'partial'),
                                    (ENV['AI_MODEL'], 'stop', 'not JSON')]:
            result = {'model': alias, 'choices': [{'finish_reason': finish, 'message': {'content': text}}]}
            get.return_value = response({}, ['event: complete', 'data: ' + json.dumps([result]), ''])
            with self.assertRaises(AIUnavailable):
                generate_text('draft', json_output=True)

    def test_stream_deadline_size_and_incomplete_result(self):
        with self.assertRaises(requests.Timeout):
            parse_events(['event: heartbeat'], time.monotonic() - 1)
        with self.assertRaises(ValueError):
            parse_events(['data: ' + 'x' * 131072], time.monotonic() + 5)
        with self.assertRaises(ValueError):
            parse_events(['event: heartbeat', 'data: null', ''], time.monotonic() + 5)

    def test_serving_contract_bounds_and_adapter_provenance(self):
        payload = {'model': 'base', 'messages': [{'role': 'user', 'content': 'Write a post'}]}
        self.assertEqual(validate_request(payload, 'base')[1], 800)
        for key, value in [('max_tokens', True), ('max_tokens', 1500), ('temperature', float('nan')),
                           ('messages', [{'role': 'user', 'content': 'x' * 20001}])]:
            with self.assertRaises(ValueError):
                validate_request({**payload, key: value}, 'base')
        with self.assertRaises(ValueError):
            validate_adapter_manifest({'base_model': BASE_MODEL, 'base_revision': 'main', 'steps': 10})
        validate_adapter_manifest({'base_model': BASE_MODEL, 'base_revision': BASE_REVISION, 'steps': 10})

    def test_training_masks_only_prompt_and_rejects_truncation(self):
        tokenizer = Mock()
        tokenizer.apply_chat_template.side_effect = [[1, 2, 3], [1, 2, 3, 4, 5]]
        row = {'messages': [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'q'},
                            {'role': 'assistant', 'content': 'a'}]}
        self.assertEqual(encode_example(row, tokenizer, 10)['labels'], [-100, -100, -100, 4, 5])
        tokenizer.apply_chat_template.side_effect = [[1, 2], [1, 2, 3, 4]]
        with self.assertRaises(ValueError):
            encode_example(row, tokenizer, 3)
        tokenizer.apply_chat_template.side_effect = [[1, 2], [1, 9, 3]]
        with self.assertRaises(ValueError):
            encode_example(row, tokenizer, 10)

    def test_holdout_leakage_is_detected_even_for_reworded_prompt(self):
        def row(i):
            return {'messages': [{'role': 'system', 'content': 's'},
                {'role': 'user', 'content': f'Prompt {i}'}, {'role': 'assistant', 'content': f'Answer {i}'}]}
        train, holdout = [row(i) for i in range(8)], [row(8), row(9)]
        validate_split(train, holdout)
        holdout[0]['messages'][-1]['content'] = '  ANSWER   0 '
        with self.assertRaises(ValueError):
            validate_split(train, holdout)
