# 可查驗範例

3 段英文音檔取自 Google FLEURS 測試集（CC BY 4.0，見 [ATTRIBUTION.md](ATTRIBUTION.md)）。每段都有官方的英文原文與中文參考譯文（簡體轉繁體），可以拿來對照程式的輸出。

## 自己重跑一次

在解壓後的 `LiveTranslate` 資料夾開啟命令提示字元：

```
LiveTranslate-cli.exe --wav 範例資料夾\en_1.wav
```

從原始碼執行則是 `uv run python -m livetranslate --wav examples/en_1.wav`。
第一次執行會自動下載模型；畫面上會印出辨識的英文、中文翻譯和延遲秒數。

## 結果（2026-12-15，開發機實際輸出）

輸出原檔：`en_N.gpu.txt`（`--device cuda`，Whisper large-v3-turbo＋Qwen3-4B）、`en_N.cpu.txt`（`--device cpu`，Whisper small＋Qwen2.5-1.5B）。

### en_1.wav（7.9 秒）

| | 內容 |
|---|---|
| 預期英文 | Unfortunately, studying traffic flow is difficult because driver behavior cannot be predicted with one-hundred percent certainty. |
| 參考譯文 | 遺憾的是，研究車流很困難，因為不能對駕駛員的行為進行百分之百確定的預測。 |
| GPU 辨識 | Unfortunately, studying traffic flow is difficult because driver behavior cannot be predicted with 100% certainty. |
| GPU 譯文 | 不幸的是，研究車流狀況相當困難，因為駕駛人的行為無法以100%的確率預測。（延遲 0.5 秒） |
| CPU 譯文 | 很遺憾的是，研究交通流量很困難，因為駕駛行為無法百分之百預測。（延遲 1.7 秒） |

辨識只差在數字寫法（100% / one-hundred percent）。兩個譯文意思都正確。

### en_2.wav（5.9 秒）

| | 內容 |
|---|---|
| 預期英文 | Twentieth century research has shown that there are two pools of genetic variation: hidden and expressed. |
| 參考譯文 | 二十世紀的研究表明，基因變異有兩種庫：顯性和隱性。 |
| GPU 辨識 | 20th century research has shown that there are two pools of genetic variation, hidden and expressed. |
| GPU 譯文 | 20世紀的研究顯示，基因多樣性可分為兩種：隱藏的與表現的。（延遲 0.5 秒） |
| CPU 譯文 | 20世紀的研究顯示，兩種基因多樣性池藏於並表達於其中。（延遲 1.7 秒） |

GPU 譯文正確。**CPU 譯文是錯的**：後半句語意不通。這是 CPU 版使用較小翻譯模型（1.5B）換取速度的代價。

### en_3.wav（8.9 秒）

| | 內容 |
|---|---|
| 預期英文 | Remember that even though music on the main stages may have finished, there may be sections of the festival that will keep playing music until late into the night. |
| 參考譯文 | 記住，雖然主舞臺上的音樂可能已經結束，但節日的其他部分可能會一直演奏音樂到深夜。 |
| GPU 辨識 | 與預期完全相同 |
| GPU 譯文 | 請記得，即使主舞臺的音樂已經結束，節慶的某些區域可能仍會持續播放音樂，直到深夜。（延遲 0.5 秒） |
| CPU 譯文 | 記得即使主舞臺上的音樂已經結束了，節目中仍有許多場次的音樂可能會持續到深夜。（延遲 1.7 秒） |

GPU 譯文正確。CPU 譯文大意正確，但把「音樂祭的某些區域」譯成「節目中的場次」，不夠精確。

## 延遲指的是什麼

從「程式判斷這句話說完」到「中文字幕出現」的秒數。音檔模式是一次讀完整段，不是照實際播放速度送入，所以只當參考；照實際速度播放的延遲測試見 [eval/results/README.md](../eval/results/README.md)。
