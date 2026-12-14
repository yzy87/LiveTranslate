# LiveTranslate 即時翻譯字幕 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Windows 桌面程式：擷取系統播放的聲音，即時把英文語音辨識並用本地模型翻成繁體中文，以浮動字幕視窗顯示。

**Architecture:** 純 Python。`audio → segmenter → transcriber → translator → postprocess` 各自在獨立執行緒，用有上限的佇列串接，核心 `pipeline` 不依賴介面，可以用 WAV 檔和假元件測試。翻譯走 OpenAI 相容 HTTP API，預設由程式啟動內附的 `llama-server.exe`。PySide6 負責介面，PyInstaller 打包成 CPU 版和 GPU 版。

**Tech Stack:** CPython 3.12（uv 管理）、faster-whisper、PyAudioWPatch、soxr、onnxruntime（Silero VAD）、httpx、opencc、PySide6、huggingface_hub、llama.cpp `llama-server`、pytest、jiwer、sacrebleu、PyInstaller。

**Spec:** `docs/superpowers/specs/2026-12-14-live-translate-design.md`（先讀它）

## Global Constraints

- 只支援 Windows 10/11 x64。Python 用 `uv` 管理的 CPython 3.12，**不要用** `C:\msys64\ucrt64\bin\python.exe`。指令一律 `uv run ...`。
- 延遲目標（第 90 百分位數，從一句話結束到字幕出現）：GPU ≤ 5 秒，CPU ≤ 8 秒。
- 辨識模型：GPU `large-v3-turbo`（`float16`）、CPU `small`（`int8`）。語言預設 `en`；「自動判斷語言」設定預設關閉。
- VAD：停頓 0.5 秒切句，單句最長 8 秒，短於 0.3 秒的聲音丟棄。
- 輸出一律經過 OpenCC `s2twp` 轉換。偵測到語言為 `zh` 時不翻譯，直接顯示原文（也要轉繁體）。
- 全程離線，只有下載模型時連網。程式不可送出任何聲音或文字。
- 資料夾：`%LOCALAPPDATA%\LiveTranslate\`，底下有 `config.json`、`models\`、`logs\`。
- 介面文字一律繁體中文（台灣用語）。
- 每個 Task 結束都要 commit，commit 訊息結尾加 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。git 歷史是比賽評分證據，訊息要寫清楚「為什麼改」。
- 截止 2026-12-20 23:59。依 spec §8，若 12/17 晚上主流程還不穩，就跳過 Task 9 的匯出功能和自動判斷語言。

## Review Focus

1. **長時間沒有聲音**（暫停影片、靜音）：不能當掉，也不能冒出空白或幻覺字幕。→ Task 4 `test_silence_yields_no_segments`、Task 5 `test_empty_text_returns_none`
2. **翻譯伺服器掛掉或逾時**：字幕仍要顯示英文原文並標示翻譯失敗，不能卡住整條流程。→ Task 6 `test_connection_refused_raises`、Task 7 `test_translation_failure_emits_source_only`
3. **播放裝置中途消失**（拔耳機、切換預設裝置）：狀態變成錯誤，並且能正常停止，不能卡住。→ Task 7 `test_source_error_sets_error_status`
4. **模型處理到一半按停止**：5 秒內一定要停下來。→ Task 7 `test_stop_returns_within_timeout`
5. **設定檔損壞或模型下載不完整**：設定檔改用預設值，模型重新下載。→ Task 1 `test_corrupt_config_falls_back`、Task 8 `test_size_mismatch_redownloads`

---

## File Structure

```
pyproject.toml
src/livetranslate/
  __main__.py        # 入口：無參數開 GUI；--wav PATH / --loopback 走命令列
  types.py           # Segment, Transcript, SubtitleLine, PipelineStatus
  config.py          # AppConfig 讀寫
  paths.py           # app_dir(), models_dir()
  postprocess.py     # to_traditional()
  transcript.py      # TranscriptLog：to_txt / to_srt
  audio/source.py    # AudioSource 協定、WavFileSource、resample_to_16k_mono()
  audio/loopback.py  # LoopbackSource（PyAudioWPatch）
  segmenter.py       # VadModel 協定、SileroVad、Segmenter
  hardware.py        # detect_device()
  transcriber.py     # Transcriber（faster-whisper）
  translator.py      # build_messages / parse_response / Translator
  llama_server.py    # LlamaServer 子行程管理
  models.py          # ModelSpec、MODEL_REGISTRY、ensure_model()
  pipeline.py        # Pipeline
  ui/overlay.py      # SubtitleOverlay
  ui/main_window.py  # MainWindow
  ui/app.py          # run_gui()
tests/               # 與上面一一對應；tests/fakes.py 放共用假元件
tests/fixtures/      # 3 段 FLEURS 英文音檔 + ATTRIBUTION.md
eval/                # fleurs.py, run_eval.py, results/
packaging/           # livetranslate.spec, build.ps1, vendor/（不進 git）
spikes/gpu_check.py
docs/notes/          # 實驗紀錄
```

共用資料型別（Task 1 定義，之後所有 Task 都使用這些名稱）：

```python
@dataclass(frozen=True)
class Segment:            # 一句話的音訊
    audio: np.ndarray     # float32, 16 kHz, mono
    start: float          # 秒，相對於開始擷取
    end: float
    ended_at: float       # time.monotonic()：segmenter 切出這句的時刻，用來算延遲

@dataclass(frozen=True)
class Transcript:
    text: str
    language: str         # ISO 639-1，例如 "en"、"zh"
    start: float
    end: float
    ended_at: float

@dataclass(frozen=True)
class SubtitleLine:
    source: str
    translation: str | None   # None = 翻譯失敗
    language: str
    start: float
    end: float
    latency: float            # 秒 = 顯示時 monotonic - ended_at

@dataclass
class PipelineStatus:
    state: Literal["idle", "running", "stopping", "error"]
    message: str = ""
    skipped: int = 0          # 因延遲過大而丟掉的句子數
    latencies: list[float] = field(default_factory=list)  # 最近 20 句
```

---

### Task 0: 環境與硬體相容性實驗（12/15 上午）

這是決策關卡，不走 TDD。目標是確認 spec §9 的第一個風險。

**Files:**
- Create: `pyproject.toml`, `spikes/gpu_check.py`, `docs/notes/2026-12-15-gpu-spike.md`, `tests/fixtures/*.wav`, `tests/fixtures/ATTRIBUTION.md`, `.gitignore`

- [ ] **Step 1:** `uv init --package --python 3.12 --name livetranslate`，加入依賴 `faster-whisper PyAudioWPatch soxr numpy httpx opencc PySide6 huggingface_hub`，dev 依賴 `pytest jiwer sacrebleu pyinstaller`。`.gitignore` 要排除 `.venv/`、`packaging/vendor/`、`dist/`、`build/`、`eval/data/`。在 `pyproject.toml` 註冊 pytest marker `slow`，預設不跑（`addopts = "-m 'not slow'"`）。
  - 如果 `opencc` 沒有 Windows 的 wheel，改用 `opencc-python-reimplemented`，並記錄在 spike 筆記。
- [ ] **Step 2:** 下載 llama.cpp 最新 release 的 Windows CUDA 12 版和 CPU（AVX2）版 zip，分別解壓到 `packaging/vendor/llama-cuda/` 和 `packaging/vendor/llama-cpu/`。
- [ ] **Step 3:** 寫 `spikes/gpu_check.py`，依序執行並印出結果和耗時：
  1. `ctranslate2.get_cuda_device_count()`
  2. 用 `WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")` 辨識一段英文 fixture
  3. 同一段改用 `small`、`cpu`、`int8`
  4. 用 PyAudioWPatch 錄 5 秒預設喇叭的 loopback，存成 WAV，並印出取樣率和聲道數
- [ ] **Step 4:** 從 HuggingFace `google/fleurs` 的 `en_us` 測試集取 3 段音檔（5–10 秒），轉成 16 kHz 單聲道 WAV，放進 `tests/fixtures/en_1.wav`～`en_3.wav`。參考英文和中文譯文寫進 `tests/fixtures/expected.json`；中文譯文取 `cmn_hans_cn` 的同 id 句子再轉繁體。在 `ATTRIBUTION.md` 註明 CC BY 4.0 授權。
- [ ] **Step 5:** 執行 `uv run python spikes/gpu_check.py`，另外手動用 `llama-server.exe -m <任一小 GGUF> -ngl 99` 確認 CUDA 版可以把模型載進顯示卡（看 log 裡的 `offloaded`）。
- [ ] **Step 6:** 把結果寫進 `docs/notes/2026-12-15-gpu-spike.md`：每一項成功或失敗、實際耗時、錯誤訊息。
  - **決策**：如果 faster-whisper 在 CUDA 上失敗，先試 `pip install` 對應的 `nvidia-cublas-cu12`、`nvidia-cudnn-cu12`，並把它們的 DLL 路徑加入 `os.add_dll_directory`。還是不行，就停下來回報使用者，不要自行換引擎。
- [ ] **Step 7:** Commit：`chore: 建立專案環境並驗證 RTX 5060 Ti 的 CUDA 相容性`

### Task 1: 資料型別與設定

**Files:** Create `src/livetranslate/types.py`, `config.py`, `paths.py`；Test `tests/test_config.py`

**Interfaces:**
- Produces: 上面的四個 dataclass；`paths.app_dir() -> Path`（不存在就建立；可用環境變數 `LIVETRANSLATE_HOME` 覆寫，給測試用）；`paths.models_dir() -> Path`
- Produces: `AppConfig` dataclass，欄位與預設值：`device="auto"`（`auto|cuda|cpu`）、`whisper_model_gpu="large-v3-turbo"`、`whisper_model_cpu="small"`、`auto_language=False`、`translator_mode="builtin"`（`builtin|external`）、`external_url="http://127.0.0.1:1234/v1"`、`external_model=""`、`overlay_font_size=28`、`overlay_opacity=0.75`、`overlay_geometry: list[int] | None = None`、`audio_device: str | None = None`
- Produces: `load_config(path: Path) -> AppConfig`、`save_config(cfg: AppConfig, path: Path) -> None`

- [ ] **Step 1: 寫失敗測試**

```python
def test_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    cfg = AppConfig(overlay_font_size=40, auto_language=True)
    save_config(cfg, p)
    assert load_config(p) == cfg

def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "nope.json") == AppConfig()

def test_corrupt_config_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    assert load_config(p) == AppConfig()
    assert (tmp_path / "config.json.bad").exists()   # 保留壞檔方便除錯

def test_unknown_and_wrong_type_keys_ignored(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"overlay_font_size": "big", "foo": 1, "auto_language": true}', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.overlay_font_size == 28 and cfg.auto_language is True
```

- [ ] **Step 2:** `uv run pytest tests/test_config.py -v` → FAIL（ImportError）
- [ ] **Step 3:** 實作。型別不符的欄位改用預設值；寫檔時先寫暫存檔再 `os.replace`，避免寫一半就損壞。
- [ ] **Step 4:** 測試 PASS
- [ ] **Step 5:** Commit：`feat: 資料型別與設定檔（損壞時自動回到預設值）`

### Task 2: 繁體化與逐字稿匯出

**Files:** Create `src/livetranslate/postprocess.py`, `transcript.py`；Test `tests/test_postprocess.py`, `tests/test_transcript.py`

**Interfaces:**
- Produces: `to_traditional(text: str) -> str`（OpenCC `s2twp`，converter 只建立一次）
- Produces: `TranscriptLog`：`add(line: SubtitleLine)`、`lines: list[SubtitleLine]`、`to_txt() -> str`、`to_srt() -> str`、`save(path: Path)`（依副檔名 `.txt`／`.srt` 決定格式，UTF-8 with BOM，讓記事本能正確顯示）

- [ ] **Step 1: 寫失敗測試**

```python
def test_s2twp_vocabulary():
    assert to_traditional("软件和网络") == "軟體和網路"

def test_traditional_input_unchanged():
    assert to_traditional("我們來看看") == "我們來看看"

def _line(src, tr, s, e):
    return SubtitleLine(src, tr, "en", s, e, 1.0)

def test_srt_format():
    log = TranscriptLog()
    log.add(_line("Hello world.", "你好，世界。", 1.0, 3.5))
    log.add(_line("Bye.", None, 61.25, 62.0))
    assert log.to_srt() == (
        "1\n00:00:01,000 --> 00:00:03,500\nHello world.\n你好，世界。\n\n"
        "2\n00:01:01,250 --> 00:01:02,000\nBye.\n（翻譯失敗）\n"
    )

def test_txt_format():
    log = TranscriptLog()
    log.add(_line("Hello world.", "你好，世界。", 1.0, 3.5))
    assert log.to_txt() == "[00:00:01] Hello world.\n           你好，世界。\n"
```

- [ ] **Step 2:** 跑測試 → FAIL
- [ ] **Step 3:** 實作
- [ ] **Step 4:** 跑測試 → PASS
- [ ] **Step 5:** Commit：`feat: 繁體台灣用語轉換與逐字稿 txt/srt 匯出`

### Task 3: 音訊來源

**Files:** Create `src/livetranslate/audio/source.py`, `audio/loopback.py`；Test `tests/test_audio_source.py`

**Interfaces:**
- Produces: `class AudioSource(Protocol)`：`start() -> None`、`read(timeout: float) -> np.ndarray | None`（16 kHz 單聲道 float32；逾時回傳 None）、`stop() -> None`、屬性 `finished: bool`。擷取失敗時，`read` 拋出 `AudioSourceError`。
- Produces: `resample_to_16k_mono(data: np.ndarray, sr: int, channels: int) -> np.ndarray`（用 soxr）
- Produces: `WavFileSource(path: Path, realtime: bool = False, chunk_ms: int = 100)`：`realtime=True` 時照實際時間的速度送出區塊（評測延遲用）。讀完後 `finished=True`，`read` 回傳 None。
- Produces: `LoopbackSource(device_name: str | None = None)`：用 PyAudioWPatch 擷取預設或指定喇叭的 loopback，在 callback 裡放進 `queue.Queue`；`list_output_devices() -> list[str]`

- [ ] **Step 1: 寫失敗測試**

```python
def test_resample_48k_stereo_to_16k_mono():
    t = np.arange(48000) / 48000
    stereo = np.stack([np.sin(2*np.pi*440*t)]*2, axis=1).astype(np.float32).reshape(-1)
    out = resample_to_16k_mono(stereo, 48000, 2)
    assert out.dtype == np.float32 and abs(len(out) - 16000) <= 16

def test_wav_source_reads_all_samples(fixture_wav):   # tests/fixtures/en_1.wav
    src = WavFileSource(fixture_wav); src.start()
    chunks = []
    while (c := src.read(0.1)) is not None:
        chunks.append(c)
    assert src.finished
    assert abs(sum(map(len, chunks)) - expected_samples(fixture_wav)) <= 16
```

- [ ] **Step 2:** 跑測試 → FAIL
- [ ] **Step 3:** 實作。`LoopbackSource` 在 PyAudio 回報錯誤或裝置消失時，讓下一次 `read` 拋出 `AudioSourceError("找不到播放裝置，請重新選擇音源")`。
- [ ] **Step 4:** 跑測試 → PASS；再手動確認：播 YouTube，執行 `uv run python -c "..."` 錄 3 秒，RMS 大於 0。
- [ ] **Step 5:** Commit：`feat: WAV 與系統聲音 loopback 音訊來源`

### Task 4: 切句（VAD）

**Files:** Create `src/livetranslate/segmenter.py`；Test `tests/test_segmenter.py`；`tests/fakes.py` 加入 `EnergyVad`

**Interfaces:**
- Consumes: `Segment`（Task 1）
- Produces: `class VadModel(Protocol)`：`frame_size: int`（16 kHz 下取 512）、`speech_prob(frame: np.ndarray) -> float`、`reset() -> None`
- Produces: `SileroVad()`：載入 faster-whisper 套件內附的 Silero ONNX 模型（`faster_whisper/assets/` 底下），用 onnxruntime 逐 frame 推論並保留狀態
- Produces: `Segmenter(vad: VadModel, threshold=0.5, silence_ms=500, max_seconds=8.0, min_seconds=0.3, pad_ms=200)`；`feed(chunk: np.ndarray) -> list[Segment]`；`flush() -> list[Segment]`

`tests/fakes.py` 的 `EnergyVad`：frame RMS > 0.01 回傳 0.9，否則回傳 0.0。

- [ ] **Step 1: 寫失敗測試**（用 `EnergyVad`，每次餵 100 ms）

```python
def test_silence_yields_no_segments():
    segs = feed_all(Segmenter(EnergyVad()), np.zeros(16000*30, np.float32))
    assert segs == []

def test_speech_then_pause_yields_one_segment():
    segs = feed_all(Segmenter(EnergyVad()), concat(sine(2.0), silence(1.0)))
    assert len(segs) == 1 and 2.0 <= segs[0].end - segs[0].start <= 2.6

def test_long_speech_cut_at_max_seconds():
    segs = feed_all(Segmenter(EnergyVad()), sine(20.0))   # feed_all 最後會呼叫 flush()
    assert all(s.end - s.start <= 8.0 + 1e-6 for s in segs)
    assert sum(s.end - s.start for s in segs) >= 19.0

def test_short_blip_ignored():
    assert feed_all(Segmenter(EnergyVad()), concat(sine(0.1), silence(1.0))) == []

@pytest.mark.slow
def test_silero_detects_real_speech(fixture_wav):
    assert len(feed_all(Segmenter(SileroVad()), load(fixture_wav))) >= 1
```

- [ ] **Step 2:** 跑測試 → FAIL
- [ ] **Step 3:** 實作。用狀態機：靜音 → 說話中 → 連續靜音達 `silence_ms` 就輸出一句；說話中達到 `max_seconds` 就強制切。切出的片段前後各補 `pad_ms` 的音訊；`ended_at=time.monotonic()`。
- [ ] **Step 4:** `uv run pytest tests/test_segmenter.py -v` 和 `uv run pytest -m slow tests/test_segmenter.py` 都 PASS
- [ ] **Step 5:** Commit：`feat: VAD 切句（停頓 0.5 秒、最長 8 秒）`

### Task 5: 語音辨識

**Files:** Create `src/livetranslate/hardware.py`, `transcriber.py`；Test `tests/test_transcriber.py`

**Interfaces:**
- Consumes: `Segment`、`Transcript`
- Produces: `detect_device() -> Literal["cuda", "cpu"]`（使用 `ctranslate2.get_cuda_device_count() > 0`，任何例外都視為 cpu）
- Produces: `Transcriber(model: str, device: str, compute_type: str, language: str | None = "en", download_root: Path | None = None)`；`transcribe(seg: Segment) -> Transcript | None`

- [ ] **Step 1: 寫失敗測試**

```python
@pytest.mark.slow
def test_transcribes_fixture():
    t = Transcriber("tiny.en", "cpu", "int8")
    out = t.transcribe(segment_from(fixture("en_1.wav")))
    assert jiwer.wer(expected("en_1").lower(), normalize(out.text)) < 0.5
    assert out.language == "en"

@pytest.mark.slow
def test_empty_text_returns_none():
    t = Transcriber("tiny.en", "cpu", "int8")
    assert t.transcribe(segment_from(np.zeros(16000, np.float32))) is None

@pytest.mark.slow
def test_auto_language_reports_language():
    t = Transcriber("tiny", "cpu", "int8", language=None)
    assert t.transcribe(segment_from(fixture("en_1.wav"))).language == "en"
```

- [ ] **Step 2:** `uv run pytest -m slow tests/test_transcriber.py` → FAIL
- [ ] **Step 3:** 實作。參數：`beam_size=1`、`condition_on_previous_text=False`、`vad_filter=False`（已經切過句）。把 segments 的文字合併後 strip；空字串，或只有常見幻覺句（例如 `"Thank you."`、`"Thanks for watching!"`）**而且**音訊 RMS < 0.005 時，回傳 None。
- [ ] **Step 4:** 跑測試 → PASS
- [ ] **Step 5:** Commit：`feat: faster-whisper 語音辨識與 CUDA 偵測`

### Task 6: 翻譯與 llama-server

**Files:** Create `src/livetranslate/translator.py`, `llama_server.py`；Test `tests/test_translator.py`, `tests/test_llama_server.py`

**Interfaces:**
- Produces: `class TranslationError(Exception)`
- Produces: `build_messages(text: str, context: list[str]) -> list[dict]`
- Produces: `parse_response(data: dict) -> str`：取 `choices[0].message.content`，移除 `<think>...</think>`，strip；內容為空或格式錯誤時拋出 `TranslationError`
- Produces: `Translator(base_url: str, model: str = "", timeout: float = 15.0, context_size: int = 3)`；`translate(text: str) -> str`。成功後把原文加進上下文；HTTP 錯誤或逾時拋出 `TranslationError`。請求參數：`temperature=0.2`、`max_tokens=256`、`stream=False`。
- Produces: `LlamaServer(exe: Path, model: Path, port: int = 0, n_gpu_layers: int = 0, ctx_size: int = 2048)`；`start()`（port=0 時自己挑一個空的 port）、`wait_ready(timeout: float = 120) -> None`（輪詢 `/health`；行程中途結束就拋出 `RuntimeError`，訊息附上 stderr 的最後 20 行）、`stop()`、`base_url -> str`（`http://127.0.0.1:<port>/v1`）。啟動時用 `CREATE_NO_WINDOW`，避免跳出黑色視窗。

系統提示詞（固定文字）：

```
你是即時字幕翻譯員。把使用者給的英文句子翻成自然的繁體中文（台灣用語）。
只輸出翻譯結果，不要解釋、不要加引號。人名、品牌、程式碼保留原文。
以下是前文，只供理解上下文，不要翻譯：
<前文逐行列出>
```

- [ ] **Step 1: 寫失敗測試**

```python
def test_build_messages_has_rules_and_context():
    msgs = build_messages("Hi.", ["a", "b", "c", "d"])
    assert msgs[0]["role"] == "system" and "台灣" in msgs[0]["content"] and "只輸出翻譯" in msgs[0]["content"]
    assert "b\nc\nd" in msgs[0]["content"] and "a\n" not in msgs[0]["content"]
    assert msgs[-1] == {"role": "user", "content": "Hi."}

def test_parse_strips_think():
    data = {"choices": [{"message": {"content": "<think>x</think>\n 你好 "}}]}
    assert parse_response(data) == "你好"

def test_parse_empty_raises():
    with pytest.raises(TranslationError):
        parse_response({"choices": [{"message": {"content": "  "}}]})

def test_connection_refused_raises():
    with pytest.raises(TranslationError):
        Translator("http://127.0.0.1:9/v1", timeout=1).translate("hi")

def test_translate_with_mock_server(httpx_mock_transport):   # 用 httpx.MockTransport
    ...  # 回傳固定 JSON，斷言 translate() 的結果，且第二次請求帶有第一句當上下文

@pytest.mark.slow
def test_llama_server_starts_and_stops(tmp_path):            # 需要 packaging/vendor 和一個小 GGUF
    srv = LlamaServer(CPU_EXE, SMALL_GGUF); srv.start(); srv.wait_ready(120)
    assert httpx.get(srv.base_url.replace("/v1", "/health")).status_code == 200
    srv.stop(); assert srv.process.poll() is not None
```

- [ ] **Step 2:** 跑測試 → FAIL
- [ ] **Step 3:** 實作（`Translator` 接受可選的 `transport` 參數，方便測試注入）
- [ ] **Step 4:** 跑測試 → PASS
- [ ] **Step 5:** Commit：`feat: OpenAI 相容翻譯客戶端與 llama-server 行程管理`

### Task 7: Pipeline 與命令列版（里程碑：12/16 結束前完成）

**Files:** Create `src/livetranslate/pipeline.py`, `src/livetranslate/__main__.py`；Test `tests/test_pipeline.py`；`tests/fakes.py` 加入 `ListSource`、`FakeTranscriber`、`FakeTranslator`

**Interfaces:**
- Consumes: Tasks 1–6 的所有 Produces
- Produces: `Pipeline(source: AudioSource, segmenter: Segmenter, transcriber, translator, on_line: Callable[[SubtitleLine], None], on_status: Callable[[PipelineStatus], None], max_pending: int = 3)`
  - `start()`、`stop(timeout: float = 5.0) -> None`、`status -> PipelineStatus`
  - `translator` 可以是 None，代表只顯示原文。
- 執行緒：`capture`（source → segmenter → 佇列 A）、`asr`（A → transcriber → 佇列 B）、`mt`（B → translator → to_traditional → on_line）。A 和 B 的上限都是 `max_pending`；滿了就丟掉最舊的一句並讓 `skipped += 1`。
- `language == "zh"`：不翻譯，`translation = to_traditional(source)`。
- 翻譯失敗：`translation=None`，status 的 message 改成「翻譯失敗：…」，但流程繼續。
- source 拋出 `AudioSourceError`：state 改成 `"error"`，自動停止。
- `stop()`：設定停止旗標，用 sentinel 喚醒佇列，join 時共用同一個 `timeout`。超過時間還沒結束的 daemon 執行緒就放著，**不要讓 stop 卡住**。WAV 來源讀完時，自動 flush 並結束。
- `__main__.py`：`--wav PATH`、`--loopback`、`--device {auto,cpu,cuda}`、`--translator-url URL`（沒給就只辨識不翻譯）。每產生一行就印出 `[延遲 1.8s] 英文 ⏎ 中文`。不帶參數時呼叫 `ui.app.run_gui()`（Task 9 才實作；在那之前印出提示並結束）。

- [ ] **Step 1: 寫失敗測試**（用假元件，每個測試都要在 10 秒內結束）

```python
def test_lines_emitted_in_order(): ...               # 3 句 → on_line 依序收到 source "seg0","seg1","seg2"，translation "譯:seg0"...
def test_translation_failure_emits_source_only(): ...# FakeTranslator(fail=True) → translation is None，status.message 以 "翻譯失敗" 開頭
def test_chinese_skips_translation(): ...            # FakeTranscriber 回傳 language="zh"、text="软件" → translation == "軟體"，FakeTranslator 沒有被呼叫
def test_backlog_drops_oldest(): ...                 # 每次翻譯睡 0.5 秒，快速送 8 句，max_pending=2 → skipped >= 1，而且最後一句有出現
def test_stop_returns_within_timeout(): ...          # FakeTranscriber 每句睡 3 秒 → 0.5 秒後 stop(timeout=5) 在 5.5 秒內返回，state 不是 "running"
def test_source_error_sets_error_status(): ...       # ListSource 第 3 次 read 拋出 AudioSourceError → state == "error"
def test_latency_recorded(): ...                     # 每一行的 latency >= 0，status.latencies 最多 20 筆
```

- [ ] **Step 2:** `uv run pytest tests/test_pipeline.py -v` → FAIL
- [ ] **Step 3:** 實作
- [ ] **Step 4:** 跑測試 → PASS
- [ ] **Step 5: 端到端手動驗證**
  - 先手動啟動 `packaging/vendor/llama-cuda/llama-server.exe -m <GGUF> -ngl 99 --port 8081`。
  - 執行 `uv run python -m livetranslate --wav tests/fixtures/en_1.wav --translator-url http://127.0.0.1:8081/v1`，應該印出合理的中文翻譯。
  - 再用 `--loopback` 播一段 YouTube 英文影片，持續 2 分鐘不當掉，按 Ctrl+C 能正常結束。
  - 輸出結果記到 `docs/notes/`。
- [ ] **Step 6:** Commit：`feat: 多執行緒 pipeline 與命令列版（端到端可用）`

### Task 8: 模型下載管理

**Files:** Create `src/livetranslate/models.py`；Test `tests/test_models.py`

**Interfaces:**
- Produces: `ModelSpec(id: str, kind: Literal["whisper","gguf"], repo: str, filename: str | None, size: int | None, sha256: str | None)`
- Produces: `MODEL_REGISTRY: dict[str, ModelSpec]`，至少包含：`whisper-large-v3-turbo`、`whisper-small`、`mt-gpu`、`mt-cpu`。GGUF 的 repo、檔名、大小、sha256 由 Task 10 評測選定後才填，在那之前先填候選中最好的一個，並加上 `# TODO(Task 10)`。
- Produces: `models_for(device: str) -> list[ModelSpec]`
- Produces: `ensure_model(spec: ModelSpec, dest: Path, progress: Callable[[int, int], None], download: Callable = default_download) -> Path`
  - GGUF：檔案存在且大小正確（有 sha256 時也要比對）就直接回傳，否則下載到 `.part` 檔，完成並驗證後才改名。
  - Whisper：用 `huggingface_hub.snapshot_download(repo, local_dir=...)`。
- Produces: `is_ready(spec, dest) -> bool`

- [ ] **Step 1: 寫失敗測試**（注入假的 `download`，不連網）

```python
def test_existing_valid_file_not_redownloaded(tmp_path): ...  # 假 download 的呼叫次數為 0
def test_size_mismatch_redownloads(tmp_path): ...             # 先放一個大小錯誤的檔案 → download 被呼叫一次，結果大小正確
def test_failed_download_leaves_no_final_file(tmp_path): ...  # download 拋出例外 → 最終檔名不存在，例外往外傳
def test_models_for_cpu_has_small_whisper(): ...              # models_for("cpu") 包含 whisper-small 和 mt-cpu，不含 large
```

- [ ] **Step 2:** 跑測試 → FAIL；**Step 3:** 實作；**Step 4:** PASS
- [ ] **Step 5:** Commit：`feat: 模型首次下載、續傳失敗保護與完整性檢查`

### Task 9: 介面（12/17）

**Files:** Create `src/livetranslate/ui/overlay.py`, `ui/main_window.py`, `ui/app.py`；Test `tests/test_ui.py`（使用 `QT_QPA_PLATFORM=offscreen`）

**Interfaces:**
- Consumes: `Pipeline`、`AppConfig`、`ensure_model`、`LlamaServer`、`TranscriptLog`、`detect_device`、`list_output_devices`
- Produces: `SubtitleOverlay(QWidget)`：`show_line(line: SubtitleLine)`、`set_style(font_size: int, opacity: float)`。視窗旗標要有 `FramelessWindowHint | WindowStaysOnTopHint | Tool`，加上 `WA_TranslucentBackground`。顯示最近 2 句，每句英文一行、中文一行；中文字級是英文的 1.2 倍；翻譯失敗時中文那行顯示灰色的「（翻譯失敗）」。可以用滑鼠拖曳，關閉時把位置存進設定。
- Produces: `MainWindow(QMainWindow)`：照 spec §5.4 的草圖。延遲顯示最近 20 句的平均。另外加一個「自動判斷語言」勾選框（對應 `auto_language`；勾選時建立 `Transcriber(language=None)`；`large-v3-turbo` 和 `small` 本來就是多語模型，不用換模型）。外部伺服器模式使用 `external_url` 和 `external_model`，不啟動 LlamaServer。
- `run_gui()` 流程：
  1. 讀設定 → 決定 device → 檢查 `models_for(device)`，缺模型就顯示下載對話框（進度條、取消、失敗時可重試）。
  2. builtin 模式下啟動 `LlamaServer`（GPU 用 `n_gpu_layers=99`）。
  3. 按開始就建立 Pipeline。
  4. 關閉視窗時依序停止 pipeline、llama-server，並存設定。
- 跨執行緒：pipeline 的 callback 只能透過 Qt Signal 更新介面。

- [ ] **Step 1: 寫失敗測試**

```python
def test_overlay_shows_latest_two_lines(qapp): ...     # 送 3 句 → 文字只包含第 2、3 句
def test_overlay_failed_translation_text(qapp): ...    # translation=None → 包含 "（翻譯失敗）"
def test_main_window_start_stop_with_fakes(qapp): ...  # 注入假的 pipeline factory → 按開始後狀態顯示「辨識中」，按停止後顯示「已停止」，factory 的 stop 被呼叫
```

- [ ] **Step 2:** FAIL；**Step 3:** 實作；**Step 4:** PASS
- [ ] **Step 5: 手動驗證**：`uv run python -m livetranslate` → 第一次下載模型 → 播 YouTube 英文影片 5 分鐘：字幕跟得上、可以拖曳、匯出 srt 用記事本打開正常、關閉後工作管理員裡沒有殘留的 `llama-server.exe`。截圖存到 `docs/notes/`。
- [ ] **Step 6:** Commit：`feat: 主視窗、浮動字幕視窗與首次下載流程`

### Task 10: 評測（12/19 上午，模型選擇可以提前到 12/16 晚上）

**Files:** Create `eval/fleurs.py`, `eval/run_eval.py`, `eval/results/*.md`；Test `tests/test_eval_metrics.py`

**Interfaces:**
- Produces: `load_fleurs_pairs(n: int, seed: int = 0) -> list[EvalItem(id, wav: Path, en: str, zh_ref: str)]`：下載 `google/fleurs` 的 `en_us` 和 `cmn_hans_cn` 測試集到 `eval/data/`，用 id 配對，`zh_ref` 先轉繁體
- Produces: `run_eval.py --device {cpu,cuda} --asr MODEL --mt-url URL --n 100 --latency-n 30 --out eval/results/<name>.md`

- [ ] **Step 1:** 對 metrics 包裝寫單元測試：`normalize_en`（小寫、去標點），`chrf("你好世界", "你好世界") == 100`
- [ ] **Step 2:** 實作。
  - WER 和 chrF 用 100 句離線計算：直接呼叫 transcriber 和 translator，不經過 pipeline。
  - 延遲用 30 句，以 `WavFileSource(realtime=True)` 經過完整 pipeline，記錄中位數和第 90 百分位數。
  - 結果表格要寫明機器、device、模型和日期。
- [ ] **Step 3:** 跑以下組合，結果各存成一個檔案：
  - 辨識：`small`／cpu、`large-v3-turbo`／cuda
  - 翻譯：GPU 從 2 個約 4B 的候選中選（例如 Qwen3-4B-Instruct-2507 Q4_K_M，以及一個翻譯專用模型如 Hunyuan-MT 系列，有適合的量化版本才列入）；CPU 從 2 個約 1.5B 的候選中選。候選的實際 repo 要在 HuggingFace 上確認存在，並記錄授權。
- [ ] **Step 4:** 依 chrF 和延遲（必須符合 Global Constraints 的延遲上限）選出 `mt-gpu`、`mt-cpu`，回填 Task 8 的 `MODEL_REGISTRY`（含 size 和 sha256），移除 TODO。
- [ ] **Step 5:** 產生 `eval/results/human_check.csv`：20 句，欄位為英文、參考譯文、模型譯文、`正確(是/否)`、備註。**交給使用者人工填寫**，填完後統計正確率寫進 README。
- [ ] **Step 6:** Commit：`eval: FLEURS 評測結果與翻譯模型選擇依據`

### Task 11: 打包（12/18）

**Files:** Create `packaging/livetranslate.spec`, `packaging/build.ps1`, `docs/notes/2026-12-18-packaging.md`

- [ ] **Step 1:** 撰寫 `build.ps1 -Variant cpu|gpu`：執行 PyInstaller `onedir`，把對應的 `packaging/vendor/llama-*` 複製到 `dist/LiveTranslate/llama/`；GPU 版還要帶上 CUDA 執行階段 DLL（依 Task 0 的結論）。最後壓成 `LiveTranslate-<variant>-v1.0.zip`。
  - `.spec` 必須收進 faster-whisper 的 assets（Silero ONNX）、opencc 的設定檔，以及 PySide6 的 plugins。
- [ ] **Step 2:** 程式要用 `sys._MEIPASS` 或 exe 旁的路徑找到 `llama/llama-server.exe`。開發模式則找 `packaging/vendor/`。
- [ ] **Step 3:** 驗證 CPU 版：在 **Windows Sandbox**（沒有 Python 和 CUDA 的乾淨環境）解壓並執行 → 下載模型 → 用 `--wav` 模式和 GUI 各跑一次成功。記錄 zip 大小、首次下載大小和時間。
- [ ] **Step 4:** 驗證 GPU 版：在本機把 `.venv` 改名後執行，確認沒有依賴開發環境。
- [ ] **Step 5:** 確認兩個 zip 都小於 2 GB。Commit：`build: PyInstaller CPU/GPU 版打包腳本`

### Task 12: 文件與發佈（12/19–12/20）

**Files:** Create `README.md`, `LICENSE`（MIT）, `THIRD_PARTY_LICENSES.md`, `examples/`（可查驗範例）

- [ ] **Step 1:** `examples/`：3 組「輸入音檔 → 預期英文與參考譯文 → 實際輸出」，用 `uv run python -m livetranslate --wav examples/en_1.wav ...` 實際產生，輸出存成文字檔。
- [ ] **Step 2:** README 照 spec §7 的清單寫，並加上：
  - 評測結果表（從 `eval/results` 貼上），每個數字都寫明比較基準
  - 人工檢查的正確率
  - 開發過程：連到設計文件、計畫和 git 歷史，說明「需求怎麼轉成功能」與「怎麼修正」，對應 Vibe Coding 專業指標
- [ ] **Step 3:** 推上 GitHub 前做秘密掃描：`git grep -nIiE "api[_-]?key|token|password|secret"` 沒有結果，並確認沒有個資。
- [ ] **Step 4:**（**先問使用者**：建立公開 repo 和發佈 Release 都屬於對外動作）`gh auth login` → `gh repo create --public` → push → `gh release create v1.0` 附上兩個 zip。
- [ ] **Step 5:** 產生繳交用的 `submission/code.zip`（只含原始碼、README、examples、eval/results），確認小於 100 MB。
- [ ] **Step 6: 交給使用者的事項**（不是程式）：錄示範影片（≤100 MB）、做說明簡報 PDF（≤30 MB）、填報名表、**12/20 白天正式送件**，並確認網站顯示新的送件版本。我可以幫忙產生簡報大綱和影片腳本。
