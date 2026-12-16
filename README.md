# LiveTranslate 即時翻譯字幕

聽電腦正在播放的聲音（YouTube、線上課程、會議、遊戲），把英文語音即時翻成繁體中文，用浮在畫面上的字幕顯示。**語音辨識和翻譯都在自己的電腦上執行**，聲音與文字不會上傳到任何伺服器。

2026 AIM 挑戰賽 Vibe Coding 組參賽作品。

![字幕視窗](docs/notes/img/2026-12-15-gui-overlay.png)

## 解決什麼問題

看英文影片或上英文課時，很多內容沒有中文字幕，線上會議更不會有。雲端即時翻譯要把聲音傳出去，有隱私疑慮，也要付費或連網。這個程式直接聽電腦的聲音，不需要虛擬音效卡，也不需要任何帳號或 API 金鑰。

## 系統需求

- Windows 10／11（64 位元）
- 記憶體 8 GB 以上（估計值，未在 8 GB 電腦實測）
- 硬碟空間：CPU 版約 2.2 GB（程式 0.4 GB＋模型 1.6 GB）；GPU 版約 6 GB（程式 1.9 GB＋模型 4.1 GB）
- **GPU 版**需要 NVIDIA 顯示卡，驅動程式 **580 版以上**（內建翻譯引擎用 CUDA 13，依 NVIDIA 官方相容表；開發機為 617.42），估計顯示記憶體需 6 GB 以上（辨識模型約 1.6 GB＋翻譯模型約 2.5 GB＋運算空間）。沒有 NVIDIA 顯示卡請下載 **CPU 版**
- 辨識模型固定：GPU 版用 Whisper large-v3-turbo，CPU 版用 Whisper small，目前不能在介面切換
- 第一次啟動需要連網下載模型；之後完全離線

## 下載與執行

1. 到 GitHub Releases 下載 `LiveTranslate-cpu-v1.0.0.zip`（165 MB）或 `LiveTranslate-gpu-v1.0.0.zip`（1.3 GB）。
   <!-- TODO(發佈後)：填入 Releases 網址 -->
2. 解壓縮到任意資料夾（路徑可以有中文）。
3. 執行 `LiveTranslate.exe`。
4. 第一次會跳出「下載模型」視窗。開發機實測 CPU 版約 76 秒下載完（1.6 GB，依網速而定）。下載中斷可按「重試」，已下載的部分會接著下載。
5. 主視窗顯示「就緒」後按「▶ 開始」，播放任何有英文語音的影片，字幕會出現在畫面下方。

| 主視窗 | 字幕視窗 |
|---|---|
| ![主視窗](docs/notes/img/2026-12-15-gui-main.png) | 可拖曳移動；長句會自動長高。英文在上、中文在下 |

**主視窗功能**

- **音源**：預設擷取「預設播放裝置」。有多個喇叭或耳機時可選擇。
- **自動判斷語言**：預設固定英文（短句自動判斷常判錯）。勾選後也能辨識其他語言，但不保證品質；中文語音會直接顯示原文，不翻譯。
- **翻譯**：預設用內建模型（離線）。也可以改接 LM Studio、Ollama 等 OpenAI 相容的本機伺服器。
- **延遲／已略過**：最近 20 句的平均延遲。翻譯跟不上時會跳過最舊的句子，讓字幕永遠跟著最新的內容，並顯示跳過幾句。
- **字幕外觀**：字級與背景不透明度。
- **匯出逐字稿**：存成 `.srt`（字幕檔）或 `.txt`，中英對照，含時間。

**命令列版**（方便查驗）：`LiveTranslate-cli.exe --wav 音檔.wav` 會印出辨識與翻譯結果；`--loopback` 擷取系統聲音；`--help` 看全部參數。

## 常見問題

- **按開始後沒有字幕**：確認聲音是從「音源」選的那個裝置播出來的（例如插耳機後要選耳機）。音量很小也能辨識。
- **中途插拔耳機或改了 Windows 預設播放裝置後字幕停了**：程式會繼續聽原本的裝置，請按「停止」再按「開始」。
- **GPU 版顯示「顯示卡無法使用，辨識已改用 CPU」**：通常是驅動太舊（需要 580 版以上），請更新 NVIDIA 驅動；在那之前程式仍可使用，只是比較慢。
- **翻譯失敗**：字幕會只顯示英文並標示「（翻譯失敗）」，狀態列顯示原因。內建翻譯引擎的紀錄在 `%LOCALAPPDATA%\LiveTranslate\logs\`。
- **重新下載模型**：刪除 `%LOCALAPPDATA%\LiveTranslate\models\` 後重新開啟。
- **設定檔壞掉**：程式會自動改用預設值，壞掉的檔案改名為 `config.json.bad` 保留。

## 運作方式

```
系統聲音（WASAPI loopback）
  → 重新取樣成 16 kHz 單聲道
  → Silero VAD 切句（停頓 0.5 秒就切，最長 8 秒）
  → Whisper 語音辨識（faster-whisper）
  → 本地語言模型翻譯（llama.cpp，附前 3 句當上下文）
  → OpenCC 轉繁體台灣用語
  → 字幕視窗、逐字稿
```

三個階段各在一條執行緒，用有上限的佇列串接，任何一段變慢都不會讓視窗卡住。

| | GPU 版 | CPU 版 |
|---|---|---|
| 語音辨識 | Whisper large-v3-turbo（float16） | Whisper small（int8） |
| 翻譯 | Qwen3-4B-Instruct-2507（Q4_K_M） | Qwen2.5-1.5B-Instruct（Q4_K_M） |

翻譯模型是比較候選模型後選的，依據見下一節。

## 測試與實際成效

### 評測（FLEURS 資料集 100 句）

資料：Google FLEURS 英文測試集隨機 100 句（每句都有官方中文譯文，CC BY 4.0）。機器：Intel Core Ultra 7 265K、RTX 5060 Ti 16 GB。完整結果與重現方式見 [eval/results/README.md](eval/results/README.md)。

| 裝置 | 翻譯模型 | 辨識錯字率 WER | 翻譯 chrF | 延遲 中位數／P90 |
|---|---|---|---|---|
| GPU | **Qwen3-4B-Instruct-2507**（採用） | 5.1% | 27.5 | 0.47／0.66 秒 |
| GPU | Gemma 3 4B（比較對象） | 5.1% | 25.3 | 0.95／1.18 秒 |
| CPU | **Qwen2.5-1.5B-Instruct**（採用） | 6.0% | 25.6 | 1.52／1.78 秒 |
| CPU | Qwen3-1.7B（比較對象） | 6.0% | 23.0 | 1.62／1.96 秒 |

- **WER**：辨識出的英文和標準答案相比，錯幾成的字。「100%」寫成數字而標準答案是「one hundred percent」也算錯，所以實際可讀性比數字好。
- **chrF**：譯文和官方參考譯文的字元相似度（0–100）。同一句話換個說法也會扣分，所以只用來**比較模型之間誰比較好**，不代表正確率。
- **延遲**：把 30 句串成一段音檔、照實際速度播放，從切句器判定一句話結束到中文字幕出現的秒數。切句器要等 0.5 秒停頓才判定結束，所以從真正講完算起要再加約 0.5 秒。目標是 GPU P90 ≤ 5 秒、CPU P90 ≤ 8 秒，加上這 0.5 秒後兩者仍達成。CPU 數字是在開發機只用 CPU 量的，評審的筆電較慢時延遲會更長。

### 人工檢查（20 句）

由作者本人逐句判斷 GPU 版譯文意思是否正確：[eval/results/human_check.csv](eval/results/human_check.csv)。
<!-- TODO(12/19)：作者填完 human_check.csv 後，填入「20 句中 N 句正確（N%）」與常見錯誤 -->

### 可查驗範例

3 組「輸入音檔 → 預期英文與參考譯文 → 實際輸出」放在 [examples/](examples/README.md)，可以自己用 `LiveTranslate-cli.exe --wav` 重跑。其中 CPU 版有一句譯錯，已照實標示。

### 自動測試

`uv run pytest`（快速，84 項）與 `uv run pytest -m "slow or not slow"`（含真模型，96 項）全部通過。涵蓋：

- 長時間沒有聲音不會冒出字幕；音量很小（峰值 0.007）仍能辨識
- 翻譯伺服器掛掉時仍顯示英文並標示失敗，不會卡住
- 播放裝置消失時進入錯誤狀態並停止
- 按停止 5 秒內一定停下；主程式當掉時翻譯引擎也會一起結束
- 設定檔損壞、模型下載中斷或檔案損壞（大小與 SHA-256 檢查）

## 開發過程（人機協作）

這個專案由作者與 AI 程式助理（Claude Code）協作完成。作者決定需求與取捨，AI 負責撰寫程式與測試；每個決定和修正都留在文件與 git 紀錄裡。

1. **需求轉成設計**：先討論要翻什麼（英翻中、自動判斷語言當附加功能）、評審電腦沒有顯示卡時要做到什麼程度（CPU 也要 8 秒內），寫成 [設計文件](docs/superpowers/specs/2026-12-14-live-translate-design.md)，並請另一個 AI 用「照文件施工的人」的角度挑出模糊處，再由作者決定。
2. **拆成計畫**：[實作計畫](docs/superpowers/plans/2026-12-14-live-translate.md) 把工作拆成 13 個步驟，每步先寫測試、看它失敗，再寫程式讓它通過。
3. **先驗證風險**：第一天先確認新顯示卡（RTX 5060 Ti）能不能跑，發現缺 cuBLAS、第一次推論要 13 秒暖機，都改進設計（[紀錄](docs/notes/2026-12-15-gpu-spike.md)）。
4. **實測後修正**（每項都先寫會失敗的測試，再修正）：
   - 系統音量小時錄到的訊號只有 0.007，原本打算用固定音量門檻過濾雜訊會把整句丟掉，改用 Whisper 自己的「沒有語音」判斷。
   - 字幕視窗固定高度，長句被截斷 → 改成依內容長高（[紀錄](docs/notes/2026-12-15-gui.md)）。
   - 翻譯引擎用相對路徑找不到模型（評測時發現）。
   - 打包後在沒裝 VC++ 的電腦可能找不到 DLL；zip 其實是 tar 格式（[紀錄](docs/notes/2026-12-15-packaging.md)）。
   - 命令列版原本要自己開翻譯伺服器，評審照說明跑範例只會看到英文 → 改成預設用內建翻譯。
5. **用資料選模型**：比較 4 個翻譯模型，選品質最好又夠快的；翻譯專用的 Hunyuan-MT-7B 因授權排除歐盟、英國、南韓而不採用。

完整的修改歷史：`git log`。

## 負責任使用

- **隱私**：聲音與文字只在本機處理，程式除了第一次從 Hugging Face 下載模型外不連網。
- **翻譯可能出錯**：機器翻譯會誤譯，尤其是 CPU 版的小模型。重要內容請對照原文，不要只依賴字幕。
- **著作權**：請只用在你有權收看的內容；匯出的逐字稿供個人學習使用，轉發前請確認原內容的授權。
- 程式不會錄音存檔，逐字稿只有在按「匯出」時才寫入檔案。

## 從原始碼執行

需要 [uv](https://docs.astral.sh/uv/)。

```
uv sync                # 有 NVIDIA 顯示卡改用 uv sync --extra gpu
uv run pytest          # 測試
uv run python -m livetranslate --wav examples/en_1.wav
uv run python -m livetranslate   # 視窗版
```

內建翻譯引擎需要把 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) b13298 的 Windows 版解壓到 `packaging/vendor/llama-cpu`（`bin-win-cpu-x64`）與 `packaging/vendor/llama-cuda`（`bin-win-cuda-13.5-x64` 加上 `cudart-llama-bin-win-cuda-13.5-x64`）。打包：`powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Variant cpu`（或 `gpu`）。

## 授權

本程式以 [MIT](LICENSE) 授權釋出。使用的開源元件、模型與資料的授權見 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
