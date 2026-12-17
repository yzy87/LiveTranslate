# 邊講邊顯示英文 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 講話的同時在字幕視窗下方顯示正在辨識的英文，講完後換成最終的英文和中文。

**Architecture:**
- 切句器提供目前這句到現在為止的音訊。
- Pipeline 的 capture 執行緒依音訊長度定期取樣，放進只保留最新一個的位置。
- asr 執行緒在整句佇列空了的時候才辨識這段，透過 `on_partial(seq, text)` 送給介面。
- 用句子編號 `seq` 判斷哪一段已經過期。

**Tech Stack:** Python 3.12、PySide6、faster-whisper、pytest

**Spec:** `docs/superpowers/specs/2026-12-17-live-partial-design.md`

## Global Constraints

- 更新頻率：GPU 每 1.0 秒；CPU 每 2.0 秒。一句至少講滿 1.0 秒才送第一次更新。
- 整句的辨識永遠優先於講到一半的辨識。被新的取代而丟掉的那段，不算進「已略過」。
- 講到一半的英文：灰色、斜體、結尾加「…」。有這段英文時，上面只顯示最新一句完整字幕；沒有時，和現在一樣顯示兩句。
- 匯出的逐字稿只記錄完整字幕。命令列版和評測預設不開這個功能（`partial_interval=None`）。
- 失敗條件：
  - GPU 延遲的 P90 增加超過 0.2 秒（原本 0.71 秒）。
  - CPU 延遲的 P90 超過 8 秒。
  - 「已略過」增加。
  - 完整字幕出現後，講到一半的英文還留在畫面上。

## Review Focus

1. GPU 載入失敗、改用 CPU 跑 turbo 模型時，辨識一段要好幾秒，這時邊講邊辨識要關掉，不然最終字幕會一直延後。→ Task 3 測試 `test_partial_disabled_after_gpu_fallback`
2. 晚到的舊更新（seq 小於或等於已顯示的完整字幕）不可以把英文放回畫面上。→ Task 3 測試 `test_overlay_ignores_stale_partial`
3. 停止再開始後，舊流程晚到的更新要被丟掉（用流程編號 gen 判斷）。→ Task 3 測試 `test_partial_from_old_pipeline_ignored`
4. 一句被強制在 8 秒切斷後，下一段要用新的 seq，不然更新會被誤判成過期。→ Task 1 測試 `test_forced_cut_starts_new_seq`
5. 整句辨識結果被過濾掉（例如只有雜音）時，畫面上講到一半的英文要清掉。→ Task 2 測試 `test_partial_cleared_when_final_is_empty`

---

### Task 1：句子編號與 `Segmenter.partial()`

**Files:**
- Modify: `src/livetranslate/types.py`（`Segment`、`Transcript`、`SubtitleLine`）
- Modify: `src/livetranslate/segmenter.py`
- Modify: `src/livetranslate/transcriber.py:86-92`（把 `seq=seg.seq` 傳下去）
- Modify: `tests/fakes.py`（`FakeTranscriber` 傳 `seq=seg.seq`）
- Test: `tests/test_segmenter.py`

**Interfaces:**
- Produces:
  - `Segment.seq: int = 0`、`Transcript.seq: int = 0`、`SubtitleLine.seq: int = 0`，都加在欄位最後、帶預設值。
  - `Segmenter.partial() -> Segment | None`：
    - 不在講話時回傳 None。
    - 在講話時回傳這句到目前為止的音訊（含前補白），`start`／`end` 與最終那一段一致，`seq` 與這句最後送出的 `Segment.seq` 相同。
  - 每一句開始（包括強制切斷後的下一段、6 秒的固定段）時 seq 加 1，從 1 開始。

- [ ] **Step 1：寫會失敗的測試**（`tests/test_segmenter.py`）
  - `test_partial_none_when_idle`：餵 `silence(1.0)` 後，`partial()` 是 None。
  - `test_partial_grows_then_matches_final`：
    - 餵 `sine(1.5)`，`p = partial()`：`p.seq == 1`、`p.start == 0.0`，`p.end - p.start` 在 1.4–1.6 之間。
    - 再餵 `silence(1.0)` 得到最終段 `s`：`s.seq == 1`、`s.start == p.start`。
    - 之後 `partial()` 是 None。
  - `test_forced_cut_starts_new_seq`：餵 `sine(20.0)`，切出的各段 seq 依序是 1、2、3，且送出後 `partial().seq == segs[-1].seq + 1`。

- [ ] **Step 2：執行，確認失敗**
  `uv run pytest -q tests/test_segmenter.py -k "partial or new_seq"` → 因為沒有 `seq` 屬性或 `partial` 而失敗。

- [ ] **Step 3：實作**
  - `Segmenter` 加 `self._seq = 0`：
    - 轉為講話狀態時 +1。
    - 強制切斷（`continue_speech=True`）時 +1。
    - 6 秒固定段開始累積時 +1。
  - `_emit` 和 `_idle_frame` 建立的 `Segment` 都帶上當下的 seq。`_emit` 在 `continue_speech` 遞增之前，要先記下舊的 seq。
  - `partial()` 用 `np.concatenate(self._frames)` 加上 `self._start` 組出 Segment，`ended_at` 用 `time.monotonic()`。

- [ ] **Step 4：跑完整快速測試** `uv run pytest -q` → 全部通過。

- [ ] **Step 5：Commit** `feat: 切句器提供句子編號與講到一半的音訊`

### Task 2：Pipeline 送出講到一半的英文

**Files:**
- Modify: `src/livetranslate/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: Task 1 的 `Segmenter.partial()` 和 `seq` 欄位。
- Produces: `Pipeline(source, segmenter, transcriber, translator, on_line, on_status, max_pending=3, on_partial: Callable[[int, str], None] | None = None, partial_interval: float | None = None)`
  - `on_partial(seq, text)`：text 為 `""` 表示清掉畫面上的英文。
  - `SubtitleLine.seq` 等於這句的 `Transcript.seq`。

- [ ] **Step 1：寫會失敗的測試**（`tests/test_pipeline.py`）
  - 新增假的 `GrowingSegmenter`，寫在測試檔裡：
    - 每次 `feed` 都讓目前這句變長 0.5 秒；`partial()` 回傳 seq 1、長度遞增的 Segment。
    - 餵到第 N 塊時，送出 seq 1 的最終段。
  - 測試：
    - `test_partial_emitted_before_final_line`：`partial_interval=1.0`，收到的 partial 有一筆以上；全部都是 seq 1，而且都在 seq 1 的完整字幕之前送出（記錄成同一個事件清單後檢查順序）；`lines[0].seq == 1`。
    - `test_no_partial_when_disabled`：`partial_interval=None`，`on_partial` 一次都沒有被呼叫。
    - `test_partial_interval_in_audio_time`：音訊長度 1.0、1.5、2.0、2.5、3.0 秒時都有取樣機會，`partial_interval=1.0` 時只在 1.0、2.0、3.0 秒送出（用 FakeTranscriber 回傳的文字含音訊長度來判斷）。
    - `test_partial_does_not_count_as_skipped`：`status.skipped == 0`。
    - `test_partial_cleared_when_final_is_empty`：最終那一段辨識結果是 None（transcriber 對最終段回傳 None），最後一次 `on_partial` 是 `(1, "")`。

- [ ] **Step 2：執行，確認失敗**
  `uv run pytest -q tests/test_pipeline.py -k partial` → 失敗，原因是建構子沒有這些參數。

- [ ] **Step 3：實作**
  - capture：每次 `feed` 後，如果開了這個功能，就呼叫 `segmenter.partial()`。下列任一情況成立就放進位置：
    - 這是新的 seq，而且長度 ≥ 1.0 秒；
    - 同一個 seq，長度比上次送出的多了 `partial_interval` 以上。
  - 位置是一個用鎖保護的變數，新的直接覆蓋舊的。
  - asr：
    - 有待處理的部分辨識時，用 timeout 0 取整句佇列，否則用 `_POLL`。
    - 取到整句：記下 `self._final_seq = max(self._final_seq, seg.seq)`。辨識結果是 None 時，呼叫 `on_partial(seg.seq, "")`。
    - 沒取到整句：拿出位置裡的那段，`seq > self._final_seq` 才辨識；辨識完再檢查一次，有文字才呼叫 `on_partial`。
  - 呼叫 `on_partial` 時出的錯只記到 log，不中斷流程，作法比照 `on_line`。
  - `_emit` 建立 `SubtitleLine` 時帶上 `seq=tr.seq`。

- [ ] **Step 4：跑完整快速測試** `uv run pytest -q` → 全部通過。

- [ ] **Step 5：Commit** `feat: pipeline 在整句佇列空閒時辨識講到一半的英文`

### Task 3：字幕視窗、主視窗與 Controller

**Files:**
- Modify: `src/livetranslate/ui/overlay.py`
- Modify: `src/livetranslate/ui/main_window.py`（`Controller` 協定、`_Bridge`、`start`、新增 `_on_partial`）
- Modify: `src/livetranslate/ui/app.py`（`create_pipeline`、在 `_load` 決定更新間隔）
- Test: `tests/test_ui.py`（`FakeController.create_pipeline` 和 `FakePipeline` 要接收 `on_partial`）

**Interfaces:**
- Consumes: Task 2 的 `Pipeline(..., on_partial=, partial_interval=)` 和 `SubtitleLine.seq`。
- Produces:
  - `SubtitleOverlay.show_partial(seq: int, text: str) -> None`；`plain_text()` 會包含講到一半的英文。
  - `Controller.create_pipeline(audio_device, on_line, on_status, on_partial)`。
  - `Controller.partial_interval: float | None`：
    - GPU 載入成功時是 1.0。
    - 原本就是 CPU 時是 2.0。
    - GPU 失敗、改用 CPU 時是 None。

- [ ] **Step 1：寫會失敗的測試**（`tests/test_ui.py`）
  - `test_overlay_partial_shown_below_latest_line`：
    - 依序 `show_line(seq=1)`、`show_line(seq=2)`、`show_partial(3, "hello wor")`。
    - `plain_text()` 含「sentence 2」和「hello wor…」，不含「sentence 1」。
    - HTML 裡「hello wor」那段帶有 `font-style:italic`。
  - `test_overlay_final_line_clears_partial`：`show_partial(3, "x")` 之後 `show_line(seq=3)`，「x…」不見了，畫面回到兩句。
  - `test_overlay_ignores_stale_partial`：`show_line(seq=3)` 之後 `show_partial(3, "old")`，畫面上沒有「old」。
  - `test_overlay_empty_partial_clears`：`show_partial(3, "x")` 之後 `show_partial(3, "")`，「x…」不見了。
  - `test_partial_from_worker_reaches_overlay`：用 window fixture 開始後，從別的執行緒呼叫 FakePipeline 收到的 `on_partial(1, "hi")`，`flush` 之後 `overlay.plain_text()` 含「hi…」。
  - `test_partial_from_old_pipeline_ignored`：開始、停止、再開始後，用第一個 FakePipeline 的 `on_partial` 送出 `(1, "old")`，畫面上沒有「old」。
  - `test_partial_disabled_after_gpu_fallback`：
    - 參考既有的 controller CPU 退回測試：transcriber_factory 在 cuda 時拋錯，`Controller._load()` 之後 `partial_interval is None`。
    - 另外測：cuda 載入成功時是 1.0；device 是 cpu 時是 2.0。

- [ ] **Step 2：執行，確認失敗**
  `uv run pytest -q tests/test_ui.py -k partial` → 失敗。

- [ ] **Step 3：實作**
  - 字幕視窗：
    - 記錄 `self._partial: tuple[int, str] | None` 和 `self._last_seq`。
    - `show_line` 更新 `_last_seq`，並清掉 seq 小於或等於這句的部分英文。
    - `show_partial` 忽略 seq 小於或等於 `_last_seq` 的更新，text 為空時清掉。
    - `clear()` 把兩者都重設。
    - `_render`：有部分英文時只畫最後一句完整字幕，下面加 `<div style="font-size:{en}px; color:#c8c8c8; font-style:italic">{text}…</div>`。
  - 主視窗：`_Bridge.partial = Signal(object)`，送出 `(gen, seq, text)`；`_on_partial` 丟掉 gen 不符的，再呼叫 `overlay.show_partial`。
  - app：`create_pipeline` 把 `on_partial` 和 `self.partial_interval` 傳給 Pipeline。

- [ ] **Step 4：跑完整測試** `uv run pytest -q -m "slow or not slow"` → 全部通過。

- [ ] **Step 5：Commit** `feat: 字幕視窗邊講邊顯示英文`

### Task 4：延遲驗證、README、打包

**Files:**
- Modify: `eval/run_eval.py`（`--partial` 參數；`_latency_run` 用和產品相同的更新間隔，GPU 1.0、CPU 2.0）
- Modify: `README.md`（主視窗功能加一行說明；延遲表下方加上開啟此功能時的延遲數字）

- [ ] **Step 1：跑延遲評測**
  - GPU：`uv run python -m eval.run_eval --device cuda --mt-gguf <Qwen3-4B gguf> --name tmp-partial-gpu --skip-asr --partial`
  - CPU：同上，改用 `--device cpu`、Qwen2.5-1.5B 的 gguf、`--name tmp-partial-cpu`。
  - 通過標準：
    - GPU P90 ≤ 0.91 秒；
    - CPU P90 ≤ 8 秒，並和原本的 1.78 秒比較後回報；
    - 兩者略過都是 0。
  - 不通過時，先調整更新間隔再重量，不要直接改程式邏輯。
- [ ] **Step 2：** 把數字寫進 README，刪除 `tmp-partial-*` 結果檔，用 `git checkout` 還原被改動的 `asr-*.json`。
- [ ] **Step 3：** 用 `build.ps1` 重新打包 cpu 和 gpu 兩版。用 `.superpowers/overlay_shot.py` 的方式截一張有部分英文的字幕視窗截圖並確認；打包版命令列跑 `examples/en_1.wav`，結果正常、沒有殘留行程。
- [ ] **Step 4：** 用 `git archive` 重新產生 `submission/code.zip`，然後 commit：`docs: 邊講邊顯示英文的延遲實測與說明`。
