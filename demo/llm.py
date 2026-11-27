# -*- coding: utf-8 -*-
"""模型调用层：OpenAI 兼容接口 + 无 key 时的确定性兜底。

设计原则：模型只负责"把已经确定的事实说得像人话"，
不负责决定结论、不负责拒答判定、不负责枚举取值。
"""
import json
import os
import pathlib
import urllib.error
import urllib.request

_ENV_PATH = pathlib.Path(__file__).parent / ".env"


def _load_env():
    if not _ENV_PATH.exists():
        return
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

API_KEY = os.environ.get("LLM_API_KEY", "").strip()
BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").strip()
MODEL = os.environ.get("LLM_MODEL", "deepseek-chat").strip()
MOCK = not API_KEY


def status():
    return {"mock": MOCK, "model": MODEL, "base_url": BASE_URL}


def _post(payload, timeout):
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {API_KEY}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def chat(system, user, timeout=45, json_mode=False):
    """返回文本；失败返回 None（调用方必须走模板兜底）。"""
    if MOCK:
        return None
    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": 0.3,
        "max_tokens": 700,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        return _post(payload, timeout)
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError,
            TimeoutError, json.JSONDecodeError, OSError):
        return None


def chat_json(system, user, timeout=45):
    raw = chat(system, user, timeout=timeout, json_mode=True)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(raw[start:end + 1])
            except json.JSONDecodeError:
                return None
    return None
