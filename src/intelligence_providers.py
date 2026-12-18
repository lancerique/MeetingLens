"""Model adapters; local execution is the default and never falls back to cloud."""
import json
import os
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from jsonschema import validate

from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, data=None, headers=None):
    # Do not send confidential text via configured proxies or redirects.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    req = Request(url, data=None if data is None else json.dumps(data).encode(),
                  headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with opener.open(req, timeout=900) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f'Model endpoint returned HTTP {exc.code}. Check model, permissions and API configuration.') from None
    except (URLError, TimeoutError) as exc:
        raise RuntimeError('Model endpoint unavailable or timed out. Check server and retry the same command.') from None


class OllamaProvider:
    name = 'ollama'
    def __init__(self, model, gpu_auto=False):
        self.model = model
        self.gpu_auto = gpu_auto
        # Only permit the explicitly supported local Qwen3 tags in this MVP.
        if model not in {'qwen3:4b', 'qwen3:8b', 'qwen3:14b'}:
            raise ValueError('Local model must be qwen3:4b, qwen3:8b or qwen3:14b.')
        tags = request_json('http://127.0.0.1:11434/api/tags')['models']
        matches = [m for m in tags if m.get('name') == model or m.get('model') == model]
        if not matches or not matches[0].get('digest') or matches[0].get('remote_host'):
            raise ValueError('Pull the selected local model before running MeetingLens.')
        self.identity = {'provider': self.name, 'model': model, 'digest': matches[0]['digest'], 'gpu_auto': gpu_auto}


    def generate(self, system, payload, schema):

        options = {
            "temperature": 0,
            "num_ctx": 16384,
            "num_predict": 8192
        }

        if not self.gpu_auto:
            options["num_gpu"] = 0

        result = request_json(
            "http://127.0.0.1:11434/api/chat",
            {
                "model": self.model,
                "stream": False,
                "think": False,
                "format": schema,
                "options": options,

                "messages": [
                    {
                        "role": "system",
                        "content": system
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            payload,
                            ensure_ascii=False
                        )
                    }
                ]
            }
        )

        done = result.get("done")
        done_reason = result.get("done_reason")
        input_tokens = result.get("prompt_eval_count", 0)
        output_tokens = result.get("eval_count", 0)

        print(
            f"Ollama response: "
            f"reason={done_reason}, "
            f"input_tokens={input_tokens}, "
            f"output_tokens={output_tokens}",
            flush=True
        )

        if done is not True or done_reason != "stop":

            raise RuntimeError(
                f"Ollama output incomplete. "
                f"Reason: {done_reason}. "
                f"Output tokens: {output_tokens}. "
                f"Configured limit: "
                f"{options['num_predict']}."
            )

        data = json.loads(
            result["message"]["content"]
        )

        validate(data, schema)

        return data, {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens
        }


class ClaudeProvider:
    name = 'claude'
    def __init__(self, model, allow_cloud=False):
        if not allow_cloud:
            raise ValueError('Cloud processing requires --allow-cloud and organisational approval.')
        self.model = model
        self.key = os.environ.get('ANTHROPIC_API_KEY')
        if not self.key:
            raise ValueError('Set ANTHROPIC_API_KEY in the current environment.')
        self.identity = {'provider': self.name, 'model': model}

    def generate(self, system, payload, schema):
        result = request_json('https://api.anthropic.com/v1/messages', {
            'model': self.model, 'max_tokens': 4096, 'system': system,
            'messages': [{'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}],
            'output_config': {'format': {'type': 'json_schema', 'schema': schema}}
        }, {'x-api-key': self.key, 'anthropic-version': '2026-10-21'})
        if result.get('stop_reason') != 'end_turn':
            raise RuntimeError('Claude output incomplete or refused. No result was saved.')
        text = ''.join(b['text'] for b in result['content'] if b['type'] == 'text')
        data = json.loads(text)
        validate(data, schema)
        usage = result.get('usage', {})
        return data, {'input_tokens': usage.get('input_tokens', 0), 'output_tokens': usage.get('output_tokens', 0)}
