"""使用真實 OpenAI SDK 配合 HTTP Mock，驗證序列化及回應解析。"""
import json
import unittest

import httpx
from openai import OpenAI

from knowledge import chunk_document
from rag import Hit, embed_texts, generate_answer


class SdkTests(unittest.TestCase):
    def test_sdk_embeddings_and_responses_contract(self):
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            if request.url.path.endswith("/embeddings"):
                self.assertEqual(body["encoding_format"], "float")
                return httpx.Response(200, json={"object": "list", "model": "text-embedding-3-small",
                    "data": [{"object": "embedding", "index": 0, "embedding": [1.0, 0.0]}],
                    "usage": {"prompt_tokens": 3, "total_tokens": 3}})
            self.assertTrue(request.url.path.endswith("/responses"))
            self.assertEqual(body["text"]["format"]["type"], "json_schema")
            return httpx.Response(200, json={"id": "resp_mock", "object": "response", "created_at": 0,
                "status": "completed", "model": "gpt-4.1-mini", "output": [{"id": "msg_mock",
                    "type": "message", "role": "assistant", "status": "completed", "content": [{
                        "type": "output_text", "text": json.dumps({"answer": "歷史名額 12 名。[S1]",
                            "citations": ["S1"]}), "annotations": []}]}]})

        with OpenAI(api_key="offline-test-placeholder", base_url="https://mock.invalid/v1",
                    http_client=httpx.Client(transport=httpx.MockTransport(handler))) as client:
            self.assertEqual(embed_texts(client, ["招生"], "text-embedding-3-small"), [[1, 0]])
            chunk = chunk_document("招生資訊.TXT", "2026入學資訊:\n甲組：12名")[0]
            result = generate_answer(client, "甲組名額？", [], [Hit(chunk, 1)], "gpt-4.1-mini")
            self.assertEqual(result.citations, ["S1"])
            self.assertEqual(len(requests), 2)


if __name__ == "__main__":
    unittest.main()
