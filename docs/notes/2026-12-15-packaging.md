# 2026-12-15 打包驗證（Task 11）

指令：`powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Variant cpu|gpu`

| 版本 | 資料夾 | zip | 內容 |
|---|---|---|---|
| CPU | 約 417 MB | 165 MB（172,603,327 位元組） | 程式＋llama.cpp CPU 版 |
| GPU | 約 1.9 GB | 1.29 GB（1,353,429,800 位元組） | 另含 cuBLAS 與 llama.cpp CUDA 13.5 版 |

兩個 zip 都低於 GitHub Releases 單檔 2 GB 上限；用 Python `zipfile.testzip()` 檢查完整。

## 實驗：GPU 版只需要 cuBLAS

pip 裝的 NVIDIA 函式庫共約 2 GB（cuDNN 1.1 GB、cuBLAS 736 MB、NVRTC 179 MB）。逐一拿掉後測試 `large-v3-turbo` GPU 辨識：只留 cuBLAS 時仍正確、速度不變（0.19–0.20 秒／句）。因此 GPU 版只帶 cuBLAS，省下 1 GB 以上。

## 驗證

| 項目 | 結果 |
|---|---|
| 打包後命令列版，CPU 版（沒帶 cuBLAS）| 自動用 CPU，辨識正確 |
| 打包後命令列版，GPU 版 | 用 GPU，延遲 0.20 秒 |
| 把 `.venv` 改名後啟動 GPU 版視窗程式 | 正常就緒；關閉後無殘留行程 |
| **全新資料夾啟動 CPU 版視窗程式（真的連網下載）** | 76 秒內下載 Whisper small＋Qwen2.5-1.5B（共約 1.6 GB）並就緒；檔案大小與登記值一致；關閉後無殘留 |
| `packaging/check_deps.sh`：`llama/` 內每個檔案需要的 DLL 都在同資料夾或是 Windows 內建 | CPU、GPU 版皆齊全 |

## 發現並修正

1. **乾淨電腦可能缺 VC++ 執行階段**：llama-server 需要 `MSVCP140.dll` 等，這些只在 `_internal/`，`llama/` 裡沒有。開發機裝過 VC++ 所以沒出錯。`build.ps1` 改成複製一份到 `llama/`；`check_deps.sh` 拿掉 `msvcp140.dll` 時會報缺少，證明檢查有效。
2. **zip 其實是 tar**：Windows `tar -a` 不依副檔名判斷格式，改用 `--format zip`，並寫死 `System32\tar.exe`（Git Bash 的 GNU tar 不支援 zip）。
3. 日誌被 httpx 每 0.25 秒一次的健康檢查洗版，調成只記警告。

## 沒有驗證到的

- Windows Sandbox 未啟用（需要系統管理員權限與重開機），沒有在「完全沒裝 VC++、沒有 Python」的 Windows 上實際執行；以上面的 DLL 靜態檢查代替。
- 沒有 NVIDIA 顯示卡的電腦上執行 GPU 版：程式會偵測不到 CUDA 而改用 CPU 模型，但 llama.cpp CUDA 版可能無法載入；README 要請沒有 NVIDIA 顯示卡的人下載 CPU 版。
