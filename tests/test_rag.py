"""離線邏輯測試；人工向量與 Mock 回覆不代表真實模型的語意品質。"""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from knowledge import KNOWLEDGE_FILES, Index, build_index, chunk_document, document_year
from rag import (CITATION_FAILURE, REFUSAL, Hit, ask, contextual_query, cosine_similarity,
                 embed_texts, generate_answer, retrieve)

ROOT = Path(__file__).resolve().parents[1]


class RagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = {name: (ROOT / name).read_text(encoding="utf-8-sig") for name in KNOWLEDGE_FILES}
        cls.chunks = {name: chunk_document(name, text) for name, text in cls.documents.items()}

    def test_01_admissions_metadata(self):
        chunks = self.chunks["招生資訊.TXT"]
        self.assertTrue(all("2026" in c.year for c in chunks))
        self.assertTrue(any("甲組：12名" in c.text for c in chunks))
        self.assertTrue(any("115/2/11" in c.text for c in chunks))
        self.assertEqual(document_year("other.TXT", "2023/04 Visiting Scholar"), "文件未標示適用年度")

    def test_02_graduation_and_rules(self):
        chunks = self.chunks["企研所修業規定.TXT"]
        self.assertTrue(any("43學分" in c.text and "碩士論文 6 學分" in c.text for c in chunks))
        self.assertTrue(all("114" in c.year for c in chunks))
        self.assertTrue(any("TOEIC: 850" in c.text for c in chunks))

    def test_03_course_structure_and_full_coverage(self):
        for source, chunks in self.chunks.items():
            lines = self.documents[source].splitlines()
            with self.subTest(source=source):
                self.assertEqual(len({c.chunk_id for c in chunks}), len(chunks))
                for chunk in chunks:
                    self.assertLessEqual(len(chunk.text), 900)
                    self.assertIn(chunk.text, "\n".join(lines[chunk.line_start - 1:chunk.line_end]))
                # 不因空行、標題或切片遺失任何原始非空行。
                for line in lines:
                    if line.strip():
                        self.assertTrue(any(line.strip() in c.text for c in chunks), line)
        self.assertTrue(any("商用英文" in c.text for c in self.chunks["企研所修課資料.TXT"]))

    def test_04_teachers_keep_identity_not_biography_year(self):
        chunks = self.chunks["企研所專任教師.TXT"]
        self.assertTrue(any("黃正魁" in c.section and "人工智慧" in c.text for c in chunks))
        self.assertTrue(any("陳世彬" in c.section and "供應鏈" in c.text for c in chunks))
        self.assertTrue(all(c.year == "文件未標示適用年度" for c in chunks))
        self.assertIn("行銷", replace(chunks[0], text="⾏銷").embedding_text())

    def test_05_scholarship(self):
        chunks = self.chunks["獎學金.TXT"]
        self.assertTrue(any("金英獎" in c.text and "860" in c.text for c in chunks))
        self.assertTrue(any("金星獎" in c.text and "80" in c.text for c in chunks))

    def test_06_cosine_topk_threshold_and_zero(self):
        chunks = self.chunks["企研所修業規定.TXT"][:3]
        index = Index(chunks, np.array([[1, 0], [0.8, 0.6], [0, 0]], dtype=float))
        np.testing.assert_allclose(cosine_similarity(index.vectors, [1, 0]), [1, 0.8, 0])
        self.assertEqual(len(retrieve(index, [1, 0], top_k=1)), 1)
        self.assertEqual(len(retrieve(index, [1, 0], top_k=3, min_score=0.85)), 1)
        self.assertEqual(retrieve(index, [0, 0]), [])
        with self.assertRaises(ValueError):
            cosine_similarity(index.vectors, [1, 2, 3])

    def test_07_mock_paraphrase_and_followup(self):
        history = [{"role": "user", "content": "中正企研所畢業要幾學分？"},
                   {"role": "assistant", "content": "舊回答不當成檢索證據"}]
        query = contextual_query("那論文包含在內嗎？", history)
        self.assertIn("畢業要幾學分", query)
        self.assertNotIn("舊回答", query)
        self.assertEqual(contextual_query("金英獎的條件？", history), "金英獎的條件？")
        index = Index(self.chunks["企研所修業規定.TXT"][:1], np.array([[1, 0]]))
        client = Mock()
        client.embeddings.create.return_value = SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1, 0])])
        client.responses.create.return_value = SimpleNamespace(
            status="completed", output_text=json.dumps({"answer": "不含碩士論文 6 學分。[S1]", "citations": ["S1"]}))
        for question in ("畢業總共需要修多少學分？", "那論文包含在內嗎？"):
            answer = ask(client, index, question, history)
            self.assertEqual(answer.citations, ["S1"])
        payload = json.loads(client.responses.create.call_args.kwargs["input"])
        self.assertEqual(len(payload["evidence"]), 1)
        self.assertEqual(payload["evidence"][0]["chunk_id"], index.chunks[0].chunk_id)
        self.assertIn("instructions", client.responses.create.call_args.kwargs)
        self.assertFalse(client.responses.create.call_args.kwargs["store"])

    def test_08_outside_knowledge_skips_generation(self):
        index = Index(self.chunks["招生資訊.TXT"][:1], np.array([[1, 0]]))
        client = Mock()
        client.embeddings.create.return_value = SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0, 1])])
        result = ask(client, index, "火星的天氣如何？", [])
        self.assertEqual(result.text, REFUSAL)
        client.responses.create.assert_not_called()

    def test_09_citation_consistency_and_embedding_order(self):
        client = Mock()
        hit = Hit(self.chunks["招生資訊.TXT"][0], 0.8)
        for answer, citations, expected in (("虛構資料[S99]", ["S99"], CITATION_FAILURE),
                                            ("資料[S1]", [], CITATION_FAILURE),
                                            ("無證據", [], REFUSAL)):
            client.responses.create.return_value = SimpleNamespace(
                status="completed", output_text=json.dumps({"answer": answer, "citations": citations}))
            self.assertEqual(generate_answer(client, "招生名額？", [], [hit], "mock").text, expected)
        # 回歸：模型有提供有效結構化引用、正文卻沒標記，不應被誤判成知識不足。
        client.responses.create.return_value = SimpleNamespace(status="completed", output_text=json.dumps({
            "answer": "2026 入學歷史文件記載筆試為115/2/11。", "citations": ["S1"]}))
        result = generate_answer(client, "重要日期？", [], [hit], "mock")
        self.assertIn("115/2/11", result.text)
        self.assertIn("回答來源：[S1]", result.text)
        self.assertEqual(result.citations, ["S1"])
        self.assertEqual(client.responses.create.call_args.kwargs["text"]["format"]["schema"][
            "properties"]["citations"]["items"]["enum"], ["S1"])
        hits = [hit, Hit(self.chunks["招生資訊.TXT"][1], 0.7)]
        for answer in ("資料[S1, S2]", "資料[S1][S2]"):
            client.responses.create.return_value = SimpleNamespace(status="completed", output_text=json.dumps({
                "answer": answer, "citations": ["S1", "S2"]}))
            result = generate_answer(client, "重要日期？", [], hits, "mock")
            self.assertEqual(result.text, answer)
            self.assertEqual(result.citations, ["S1", "S2"])
        client.embeddings.create.return_value = SimpleNamespace(data=[
            SimpleNamespace(index=1, embedding=[0, 1]), SimpleNamespace(index=0, embedding=[1, 0])])
        self.assertEqual(embed_texts(client, ["A", "B"], "mock"), [[1, 0], [0, 1]])

    def test_10_cache_reuse_document_model_changes_and_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            base, cache = Path(directory), Path(directory) / "cache"
            for source in KNOWLEDGE_FILES:
                shutil.copyfile(ROOT / source, base / source)
            embed = Mock(side_effect=lambda texts, model: [[1, 0] for _ in texts])
            first = build_index(base, cache, "model-a", embed)
            self.assertEqual(embed.call_count, 5)
            second = build_index(base, cache, "model-a", embed)
            np.testing.assert_equal(first.vectors, second.vectors)
            self.assertEqual(embed.call_count, 5)
            source = base / KNOWLEDGE_FILES[0]
            source.write_text(source.read_text(encoding="utf-8") + "\n更新測試\n", encoding="utf-8")
            build_index(base, cache, "model-a", embed)
            self.assertEqual(embed.call_count, 6)
            build_index(base, cache, "model-b", embed)
            self.assertEqual(embed.call_count, 11)
            for path in cache.glob("*.json"):
                path.write_text("broken", encoding="utf-8")
            build_index(base, cache, "model-b", embed)
            self.assertEqual(embed.call_count, 16)


if __name__ == "__main__":
    unittest.main()
