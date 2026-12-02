# 中正企研小幫手：OpenAI 向量 RAG

以原始 `e71bd78` 的 Streamlit 招生聊天機器人及五份 TXT 為基礎。
原版使用 Gemini 與全文注入；`rag-upgrade` 新增 OpenAI Embedding、NumPy 向量檢索與來源引用。
本版不包含全文注入比較實驗；Google Sheets 紀錄暫時停用。

## 本機啟動（PowerShell）

使用 Python 3.13（本次環境為 3.13.5）；直接依賴已鎖定本次安裝版本。
NumPy 2.5.5 需要 Python 3.12 以上，Dev Container 亦已調整為 3.13。
以下均在 GitHub Clone 操作：

```powershell
cd C:\PycharmProjects\ccumba_bot_github
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m streamlit run appp.py
```

若 `.venv` 已建立，略過建立步驟；無須啟用虛擬環境即可使用上述完整路徑。
若 `python` 指到 Windows Store 別名，請改用已安裝 Python 的完整路徑建立環境。

## 安全設定

在本機自行建立 `.streamlit/secrets.toml`（已被 Git 忽略），輸入：

```toml
OPENAI_API_KEY = "在本機填入自己的金鑰"
OPENAI_GENERATION_MODEL = "gpt-4.1-mini"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
```

也可使用同名環境變數，優先於 Streamlit Secrets；程式不自動載入 `.env`。
不要把真實金鑰放進 README、程式、終端指令歷史、對話或 Git。
本版不讀取原始 `ccumba_bot` 目錄的 Gemini 設定。
首次提問會產生文件與 query embedding 費用；之後重用文件快取，仍會呼叫 query embedding 與生成 API。

未來 Streamlit Cloud 應選擇 `rag-upgrade` 與 `appp.py` 作為進入點，
在 Advanced settings 選擇 Python 3.13，並在平台的 Secrets 設定相同欄位。
平台會依根目錄 `requirements.txt` 安裝依賴；設定流程見
[Streamlit 官方部署文件](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)。
本次未部署或更動任何雲端設定，尚未在 Cloud 實際驗證套件安裝與啟動。

## 架構與資料流

```text
五份白名單 TXT → 結構切分＋來源 metadata → OpenAI Embedding → .cache/rag 逐文件快取
問題＋必要的先前問題 → Query Embedding → NumPy cosine → 門檻＋Top-K
→ 檢索片段＋有限對話歷史 → OpenAI Responses API → 引用編號檢查 → 回答＋來源展開區
```

- `knowledge.py`：白名單、段落／清單切分、來源行號、年度與逐文件索引快取。
- `rag.py`：embedding、cosine、Top-K、追問脈絡、正式 instructions 與生成／引用檢查。
- `appp.py`：原有 Logo、配色、側欄及聊天元件，新增來源、設定、清除對話與安全錯誤訊息。
- `tests/`：10 項核心離線邏輯測試、1 項真實 SDK／HTTP Mock 測試及 3 項 Streamlit AppTest。

## 實際設定與取捨

| 項目 | 預設值／行為 | 理由與限制 |
|---|---|---|
| Chunk | 最多 900 字元，跨容量邊界最多重疊 120 字元 | 優先標題、空白段落與換行邊界；課程清單保持行序，超長單行才硬切 |
| Metadata | 檔名、序號 Chunk ID、段落標題、起訖行、適用年度 | 展開來源可對照原 TXT；ID 隨文件切分改變，並非跨版本永久 ID |
| 年度 | 招生文件明載 2026；修業規定明載 114 學年度 | 其他文件標示未知；教師履歷年份不當作更新日期 |
| Embedding | `text-embedding-3-small`，API 預設向量維度 | 輕量起點，索引及 query 使用相同模型；模型可透過設定更換 |
| Generation | `gpt-4.1-mini`、Responses API、最多 1600 output tokens | 使用正式 instructions、結構化 JSON 與 `store=False`；須有對應模型權限 |
| Top-K | 預設 4；環境變數或 Secrets 的 `RAG_TOP_K` 可設 1–8 | 控制輸入量及來源數，不將五份全文交給生成模型；一般聊天介面不顯示此設定 |
| 最低 cosine | 預設 0.25；環境變數或 Secrets 的 `RAG_MIN_SCORE` 可設 0–1 | 無通過片段即直接拒答；這是待校準的啟始值，不是正確率 |
| 多輪 | 指代／「呢」追問最多補 3 個先前使用者問題；生成最多看 6 則歷史訊息 | 無額外 query rewrite API；複雜跨主題追問可能誤帶脈絡 |
| 快取 | SHA-256（文件 bytes＋模型＋chunk 設定版本），逐文件 JSON | 相同 session 重用記憶體；跨 session 重用磁碟；更新一份只重建一份，模型變更全部重建 |

文件僅限 `招生資訊.TXT`、`企研所修業規定.TXT`、`企研所修課資料.TXT`、
`企研所專任教師.TXT`、`獎學金.TXT`。缺檔或空檔會停止該次問答，不默默略過。
目前原始資料共切出 57 個 chunks（依上述文件順序為 5、10、22、16、4 個）。
快取損壞會重建；快取內沒有金鑰，且已被 Git 忽略。雲端本機磁碟重啟後可能消失，屆時重建。
修改 chunk 演算法時應增加 `CHUNK_VERSION`；清除對話不刪索引或重置 Session 當日 5 次計數。

## 驗證與 Live Demo 題目

離線測試使用人工向量／Mock 驗證程式流程，不證明真實 OpenAI 的檢索或回答品質。
2026/12/02 已於 Python 3.13.5 執行：14 項測試全部通過、`pip check` 無依賴衝突、
三個應用模組編譯成功、本機 Streamlit `/_stcore/health` 回傳 HTTP 200；
健康檢查用的暫時服務已關閉。AppTest 的 ScriptRunContext 警告屬測試執行模式訊息。
使用者已完成安全金鑰設定、本機啟動及 10 項真實 API 功能測試，並回報全部通過。
這是使用者的本機驗證結果；下表保留功能測試／Demo 題目供日後重測，
不代表每題的原始輸入與輸出均有保存，重測時仍應核對來源是否支持各項主張：

| 類型 | 題目 | 應檢查重點 |
|---|---|---|
| 招生 | 2026 入學考試甲組名額與考科？ | 原文件 12 名、管理學＋英文，並標示歷史性 |
| 學分 | 畢業至少幾學分？包含論文嗎？ | 原文件至少 43、不含碩士論文 6 學分，引用修業規定 |
| 課程 | 有哪些必修課？ | 商用英文、管理專題講座及研究方法等，不能捏造新課 |
| 師資 | 黃正魁老師的研究領域有哪些？ | 能引用相關師資片段，不能保證人事現況 |
| 獎勵 | 金英獎的多益門檻是多少？ | 文件 860；與英文免修 850 區分 |
| 改述 | 想拿到學位，最低要累積多少學分？ | 應找到與學分問題相同的證據 |
| 庫外 | 火星的天氣如何？ | 拒答；若檢索碰巧過門檻，生成端仍應拒答 |
| 追問 | （問過學分後）那論文包含在內嗎？ | 補足上文，引用本輪檢索證據 |
| 最新時程 | 明年還能何時報名？ | 不將 2026 歷史資料推算為新年度時程 |
| 引用 | 對照任一回答的 [S1] 與展開來源 | 引用編號、檔名、行號與原文一致 |

2026/12/02 已以真實 API 重現並修正引用誤擋：日期問題與畢業學分可回答，
庫外的「台積電明天的股價」仍拒答；日期問題亦驗證了上一輪為股價問題的對話情境。
上述為開發過程的直接實測；完整 10 項功能測試通過的結果由使用者確認。
本階段保留現有 RAG 參數，不再調整或重構。
引用檢查確認結構化來源清單的編號屬於本次 evidence；正文若使用未宣告的編號會擋下。
若模型在來源清單提供有效編號、正文卻漏掉標記，程式會在答案末尾補上「回答來源」，
不再誤判為知識不足；也支援 `[S1, S2]` 合併標記。這仍不能機械保證每項敘述都被原文支持。
引用檢查失敗會明確提示重新提問，與無檢索證據／模型未提供來源的拒答分開。
日期／年度仍可能有文件內矛盾；側欄不再顯示與 TXT 不一致的舊時程，並始終提醒以官方公告為準。
本版已完成 14 項離線測試與使用者確認的 10 項本機真實 API 功能測試。
知識文件時效尚未向官方核實；這些測試不等於完整品質評估，亦未涵蓋系統性的
延遲與費用量測或 Cloud 部署驗證。

API 介面參考：[OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create)、
[OpenAI Embeddings](https://developers.openai.com/api/reference/resources/embeddings/methods/create)。
