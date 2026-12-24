"""记住用户的选择：界面语言、钢琴音源。"""
import json

from .system import app_folder


def get(key):
    try:
        return json.loads((app_folder() / "settings.json").read_text("utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return None


def put(key, value):
    path = app_folder() / "settings.json"
    try:
        try:
            data = dict(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError, TypeError):
            data = {}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data | {key: value}, ensure_ascii=False), "utf-8")
    except OSError:
        pass                                 # 存不了设置不影响使用
