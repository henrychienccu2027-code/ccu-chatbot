"""白名單知識文件、結構切分與逐文件向量快取；不依賴 Streamlit。"""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import unicodedata

import numpy as np

KNOWLEDGE_FILES = (
    "招生資訊.TXT", "企研所修業規定.TXT", "企研所修課資料.TXT",
    "企研所專任教師.TXT", "獎學金.TXT",
)
CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
CHUNK_VERSION = "1"


@dataclass(frozen=True)
class Chunk:
    source: str
    chunk_id: str
    text: str
    section: str
    year: str
    line_start: int
    line_end: int

    def embedding_text(self):
        # NFKC 將 PDF 複製留下的康熙部首（如「⾏」）轉為一般漢字。
        return unicodedata.normalize("NFKC", f"{self.source}\n{self.section}\n{self.text}")


@dataclass
class Index:
    chunks: list[Chunk]
    vectors: np.ndarray


def document_year(source, text):
    """只認明載的入學／適用年度，教師履歷及修法年份不當成更新年度。"""
    if source == "招生資訊.TXT":
        match = re.search(r"(20\d{2})\s*入學資訊", text)
        if match:
            return f"{match[1]} 入學資訊（歷史資料，時程未核實）"
    match = re.search(r"[（(]\s*(\d{3})學年度入學適用\s*[）)]", text)
    return f"民國 {match[1]} 學年度入學適用" if match else "文件未標示適用年度"


def _heading(source, lines, position):
    line = unicodedata.normalize("NFKC", lines[position].strip())
    if source == "企研所專任教師.TXT":
        if line in ("專任教師", "研究領域", "教授科目", "在學經歷", "過去開授課程"):
            return None
        if re.fullmatch(r"[\u4e00-\u9fff]{2,4}(?:\s+系主任)?", line):
            following = "\n".join(lines[position + 1:position + 4])
            if "/" in following or "研究領域" in following:
                return line
        return None
    if len(line) <= 35 and (
        re.fullmatch(r"(?:先修課|必修課|企業功能學程|職能學程|選修課|選修|相關修課說明|畢業學分說明)\d*", line)
        or (line.endswith("學程") and "、" not in line and len(line) <= 20)
        or line in ("考試入學:", "甄試入學:", "招生名額", "考試項目", "英語課程之抵免")
    ):
        return line
    return None


def chunk_document(source, text, max_chars=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    if max_chars < 100 or not 0 <= overlap < max_chars:
        raise ValueError("Invalid chunk settings")
    lines = text.splitlines()
    year = document_year(source, text)
    chunks, pending = [], []
    section = source.removesuffix(".TXT")

    def emit():
        if pending and any(item[1].strip() for item in pending):
            body = "\n".join(item[1] for item in pending).strip()
            chunks.append(Chunk(source, f"{source}:{len(chunks) + 1:03d}", body,
                                section, year, pending[0][0], pending[-1][0]))

    for position, line in enumerate(lines):
        heading = _heading(source, lines, position)
        if heading:
            emit()
            pending = []
            section = heading
        # 超長單行也有上限；一般清單只在換行處切分。
        for offset in range(0, max(len(line), 1), max_chars):
            piece = line[offset:offset + max_chars]
            size = sum(len(item[1]) + 1 for item in pending)
            if pending and size + len(piece) > max_chars:
                emit()
                tail, tail_size = [], 0
                for item in reversed(pending):
                    if tail_size + len(item[1]) + 1 > overlap:
                        break
                    tail.insert(0, item)
                    tail_size += len(item[1]) + 1
                pending = tail
                if sum(len(item[1]) + 1 for item in pending) + len(piece) > max_chars:
                    pending = []
            pending.append((position + 1, piece))
            if not piece.strip() and sum(len(item[1]) + 1 for item in pending) >= max_chars // 2:
                emit()
                pending = []
    emit()
    if not chunks:
        raise ValueError("Empty knowledge document")
    return chunks


def validated_vectors(values, rows):
    vectors = np.asarray(values, dtype=np.float32)
    if (vectors.ndim != 2 or vectors.shape[0] != rows or vectors.shape[1] == 0
            or not np.isfinite(vectors).all() or (np.linalg.norm(vectors, axis=1) == 0).any()):
        raise ValueError("Invalid embedding vectors")
    return vectors


def build_index(base_dir, cache_dir, model, embed):
    """embed(texts, model) 由呼叫端注入，離線測試不會連線 API。"""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    all_chunks, all_vectors = [], []
    for source in KNOWLEDGE_FILES:
        raw = (Path(base_dir) / source).read_bytes()
        text = raw.decode("utf-8-sig")
        fingerprint = sha256(raw + f"{model}:{CHUNK_VERSION}:{CHUNK_SIZE}:{CHUNK_OVERLAP}".encode()).hexdigest()
        path = cache_dir / f"{fingerprint}.json"
        chunks = chunk_document(source, text)
        vectors = None
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached["fingerprint"] == fingerprint and cached["chunks"] == [asdict(c) for c in chunks]:
                vectors = validated_vectors(cached["vectors"], len(chunks))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # 快取損壞時重建；不讀取 pickle 或執行快取程式。
        if vectors is None:
            vectors = validated_vectors(embed([c.embedding_text() for c in chunks], model), len(chunks))
            payload = {"fingerprint": fingerprint, "chunks": [asdict(c) for c in chunks],
                       "vectors": vectors.tolist()}
            # 同目錄暫存檔再原子替換，避免 rerun／多 session 留下半份 JSON。
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache_dir,
                                             suffix=".tmp", delete=False) as handle:
                json.dump(payload, handle, ensure_ascii=False)
                temporary = Path(handle.name)
            temporary.replace(path)
        all_chunks.extend(chunks)
        all_vectors.append(vectors)
    return Index(all_chunks, np.vstack(all_vectors))
