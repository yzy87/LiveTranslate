# 評測總表（2026-12-15）

機器：CPU：Intel(R) Core(TM) Ultra 7 265K；GPU：NVIDIA GeForce RTX 5060 Ti
資料：FLEURS 英文測試集隨機 100 句（seed=0），中文參考譯文為 FLEURS `cmn_hans_cn`（OpenCC 轉繁體）。延遲測試取其中 30 句串成一段音檔、照實際速度播放。
重現：`uv run python -m eval.run_eval --device cuda --mt-gguf <模型> --name <名稱>`（說明見 `eval/run_eval.py` 開頭）。

| 裝置 | 辨識模型 | 翻譯模型 | WER | chrF 端到端 | chrF 只看翻譯 | 每句翻譯秒數 | 延遲 中位數 / P90（秒） |
|---|---|---|---|---|---|---|---|
| CUDA | `whisper-large-v3-turbo` | `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | 5.1% | 27.5 | 29.0 | 0.27 | 0.47 / 0.66 |
| CUDA | `whisper-large-v3-turbo` | `gemma-3-4b-it-Q4_K_M.gguf` | 5.1% | 25.3 | 25.4 | 0.29 | 0.95 / 1.18 |
| CPU | `small` | `qwen2.5-1.5b-instruct-q4_k_m.gguf` | 6.0% | 25.6 | 27.9 | 0.47 | 1.52 / 1.78 |
| CPU | `small` | `Qwen3-1.7B-Q4_K_M.gguf` | 6.0% | 23.0 | 25.6 | 0.61 | 1.62 / 1.96 |

- **WER**：辨識錯字率，越低越好。數字寫法不同（「100%」vs「one hundred percent」）也算錯，所以實際可讀性比數字好。
- **chrF**：譯文和參考譯文的字元相似度（0–100，越高越好）。中文的同義改寫也會扣分，所以只適合**比較模型之間**，不代表「正確率」。正確率看人工檢查（`human_check.csv`）。
- **延遲**：一句話說完（VAD 判定）到中文字幕出現的秒數。目標：GPU P90 ≤ 5 秒、CPU P90 ≤ 8 秒。CPU 結果是開發機只用 CPU 執行，評審的筆電較慢時延遲會更長。

## 選擇

- **GPU：Qwen3-4B-Instruct-2507**。chrF 比 Gemma 3 4B 高 2.2 分，翻譯速度快約一倍。
- **CPU：Qwen2.5-1.5B-Instruct**。chrF 比 Qwen3-1.7B 高 2.6 分，延遲也較低。
- 兩者都是 Apache-2.0 授權。
- 沒有列入 Hunyuan-MT-7B（翻譯專用模型）：授權條款排除歐盟、英國、南韓，不適合當公開發佈的預設模型；而且 7B 超出設計的 3–4B 範圍。
