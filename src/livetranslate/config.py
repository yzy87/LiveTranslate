"""使用者設定：JSON 檔。損壞或欄位不合法時回到預設值，絕不讓程式因設定檔打不開。"""
import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)

_CHOICES = {
    "device": ("auto", "cuda", "cpu"),
    "translator_mode": ("builtin", "external"),
}


@dataclass
class AppConfig:
    device: str = "auto"  # auto | cuda | cpu
    whisper_model_gpu: str = "large-v3-turbo"
    whisper_model_cpu: str = "small"
    auto_language: bool = False
    translator_mode: str = "builtin"  # builtin | external
    external_url: str = "http://127.0.0.1:1234/v1"
    external_model: str = ""
    overlay_font_size: int = 28
    overlay_opacity: float = 0.75
    overlay_geometry: list[int] | None = None
    audio_device: str | None = None


def _valid(name: str, value, default) -> bool:
    if name in _CHOICES:
        return value in _CHOICES[name]
    if default is None:  # 可為 None 的欄位
        if value is None:
            return True
        if name == "overlay_geometry":
            return isinstance(value, list) and len(value) == 4 and all(
                isinstance(v, int) and not isinstance(v, bool) for v in value
            )
        return isinstance(value, str)
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def load_config(path: Path) -> AppConfig:
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("設定檔最外層不是物件")
    except (OSError, ValueError) as e:
        log.warning("設定檔損壞，改用預設值：%s", e)
        try:
            os.replace(path, path.with_name(path.name + ".bad"))
        except OSError:
            pass
        return AppConfig()
    defaults = AppConfig()
    kwargs = {}
    for f in fields(AppConfig):
        if f.name in data:
            default = getattr(defaults, f.name)
            if _valid(f.name, data[f.name], default):
                value = data[f.name]
                kwargs[f.name] = float(value) if isinstance(default, float) else value
            else:
                log.warning("設定 %s 的值不合法，改用預設值", f.name)
    return AppConfig(**kwargs)


def save_config(cfg: AppConfig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
