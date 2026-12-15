# 第三方元件與授權

授權資訊取自各套件安裝後的中繼資料與官方頁面（2026-12-15 查證）。

## 程式函式庫（打包進執行檔）

| 元件 | 版本 | 授權 | 用途 |
|---|---|---|---|
| faster-whisper | 1.2.1 | MIT | 語音辨識；內附 Silero VAD 模型（MIT） |
| CTranslate2 | 4.9.3 | MIT | faster-whisper 的推論引擎 |
| llama.cpp（`llama-server`） | b13298 | MIT | 翻譯模型推論；內附 LLVM OpenMP（Apache-2.0 with LLVM Exceptions） |
| PySide6-Essentials／shiboken6（Qt for Python） | 6.12.1 | LGPL-3.0 | 視窗介面。以動態連結的 DLL 形式附帶，使用者可自行替換 |
| PyAudioWPatch（含 PortAudio） | 0.2.12.9 | Apache-2.0 | 擷取系統聲音（WASAPI loopback） |
| python-soxr | 1.2.0 | LGPL-2.1-or-later | 重新取樣成 16 kHz。以動態連結形式附帶 |
| OpenCC（Python） | 1.4.2 | Apache-2.0 | 轉繁體台灣用語 |
| ONNX Runtime | 1.32.0 | MIT | 執行 Silero VAD |
| httpx | 0.29.0 | BSD-3-Clause | 呼叫翻譯 API、下載模型 |
| NumPy | 2.5.5 | BSD-3-Clause 等 | 數值運算 |
| soundfile | 0.14.0 | BSD-3-Clause | 讀取 WAV |
| PyAV | 19.1.0 | BSD-3-Clause（內含 FFmpeg，LGPL） | faster-whisper 的相依套件 |
| huggingface_hub、tokenizers | 2.7.0、0.23.3 | Apache-2.0 | faster-whisper 的相依套件 |
| NVIDIA cuBLAS（**僅 GPU 版**） | 12.9 | NVIDIA CUDA Toolkit EULA | 顯示卡加速。EULA 附件 A 列為可隨應用程式散布的元件，僅限在有 NVIDIA 顯示卡的系統使用 |
| PyInstaller（打包工具） | 6.22.3 | GPL-2.0-or-later，附打包例外 | 打包例外允許以任何授權散布打包後的程式 |

## 模型（第一次執行時從 Hugging Face 下載，不包含在程式內）

| 模型 | 來源 | 授權 |
|---|---|---|
| Whisper large-v3-turbo（CTranslate2 格式） | `dropbox-dash/faster-whisper-large-v3-turbo` | MIT |
| Whisper small（CTranslate2 格式） | `Systran/faster-whisper-small` | MIT |
| Qwen3-4B-Instruct-2507 Q4_K_M（GPU 版翻譯） | `unsloth/Qwen3-4B-Instruct-2507-GGUF` | Apache-2.0 |
| Qwen2.5-1.5B-Instruct Q4_K_M（CPU 版翻譯） | `Qwen/Qwen2.5-1.5B-Instruct-GGUF` | Apache-2.0 |

## 資料

| 資料 | 授權 | 用途 |
|---|---|---|
| Google FLEURS（`en_us`、`cmn_hans_cn` 測試集） | CC BY 4.0 | 測試音檔（`tests/fixtures`、`examples`）與評測（`eval`）。中文譯文經 OpenCC 轉成繁體 |
