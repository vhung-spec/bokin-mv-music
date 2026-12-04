"""Dịch vụ viết kịch bản bằng model ngôn ngữ thật.

- OpenAICompatScriptProvider: mọi máy chủ tương thích OpenAI Chat Completions
  (LLM cục bộ qua llama.cpp / Ollama / LM Studio, hoặc dịch vụ đám mây).
- AnthropicScriptProvider: Claude API (khuyên dùng cho tiếng Việt), qua SDK chính thức.
Khóa API đọc từ biến môi trường ở backend.
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

from .. import prompts
from .base import BaseProvider, ProviderError, ProviderNotConfigured


class Truncated(ProviderError):
    """Model bị cắt vì chạm giới hạn độ dài."""


def parse_json(text: str) -> dict:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            try:
                return json.loads(t[a:b + 1])
            except json.JSONDecodeError as e:
                raise ProviderError(f"Model trả về JSON lỗi: {e}") from e
        raise ProviderError("Model không trả về JSON.")


class LLMScriptProvider(BaseProvider):
    service = "script"
    is_ai = True
    chunk = 4

    def _call(self, user: str, schema: dict, name: str, max_tokens: int | None = None) -> dict:  # pragma: no cover
        raise NotImplementedError

    def story_options(self, brief, lines, n=3, feedback="", seed=0):
        data = self._call(prompts.story_prompt(brief, lines, n, feedback), prompts.STORY_SCHEMA, "story_options")
        opts = data.get("options") or []
        if not opts:
            raise ProviderError("Model không đưa ra cách kể nào.")
        return opts[:n]

    def visual_bible(self, brief, story, lines):
        return self._call(prompts.bible_prompt(brief, story, lines), prompts.BIBLE_SCHEMA, "visual_bible")

    def scene_options(self, brief, story, bible, segments, n=3, feedback="", seed=0, all_segments=None, progress=None,
                      on_chunk=None):
        out: dict[str, list[dict]] = {}
        chunk = int(self.cfg.get("scenes_per_call") or self.chunk)
        bible_small = {k: v for k, v in (bible or {}).items() if not k.startswith("_")}
        for i in range(0, len(segments), chunk):
            part = segments[i:i + chunk]
            if progress:
                progress(0.1 + 0.85 * i / max(1, len(segments)), f"Đang viết gợi ý cảnh {i + 1}-{i + len(part)}/{len(segments)}")
            budget = 400 + len(part) * n * 750  # giới hạn độ dài để model cục bộ không viết lan man
            user = prompts.scenes_prompt(brief, story, bible_small, part, n, feedback, all_segments)
            try:
                data = self._call(user, prompts.SCENES_SCHEMA, "scene_options", max_tokens=budget)
            except Truncated:
                data = self._call(user, prompts.SCENES_SCHEMA, "scene_options", max_tokens=int(budget * 1.8))
            by_id = {s.get("scene_id"): s.get("options") or [] for s in data.get("scenes") or []}
            for k, s in enumerate(part):
                opts = by_id.get(s["scene_id"])
                if opts is None and k < len(data.get("scenes") or []):
                    opts = data["scenes"][k].get("options") or []
                out[s["scene_id"]] = (opts or [])[:n]
            if on_chunk:  # lưu ngay từng lô: gián đoạn giữa chừng không mất phần đã viết
                on_chunk({s["scene_id"]: out[s["scene_id"]] for s in part})
        return out

    def emotion_arc(self, brief: dict, story: dict, sections: list[dict]) -> list[dict]:
        data = self._call(prompts.arc_prompt(brief, story, sections), prompts.ARC_SCHEMA, "emotion_arc",
                          max_tokens=300 + 90 * len(sections))
        got = data.get("items") or []
        if not got:
            raise ProviderError("Model không trả diễn biến cảm xúc.")
        out = []
        for i, sec in enumerate(sections):  # khớp theo tên đoạn, thiếu thì theo thứ tự
            r = next((x for x in got if (x.get("section") or "").strip().lower() == sec["label"].lower()), None) \
                or (got[i] if i < len(got) else {})
            out.append({"section": sec["label"], "start": sec["start"], "end": sec["end"],
                        "cam_xuc": (r.get("cam_xuc") or "").strip(), "cuong_do": r.get("cuong_do") or 3,
                        "hinh_anh": (r.get("hinh_anh") or "").strip()})
        return out

    def translate_motion(self, items: list[dict]) -> list[dict]:
        """VI -> EN cho chỉ dẫn chuyển động (subject/environment/camera/action/keep), giữ nguyên thứ tự."""
        data = self._call(prompts.translate_prompt(items), prompts.TRANSLATE_SCHEMA, "translate_motion",
                          max_tokens=300 + 260 * len(items))
        got = {x.get("scene_id"): x for x in data.get("items") or []}
        out = []
        for k, it in enumerate(items):
            r = got.get(it["scene_id"]) or ((data.get("items") or [])[k] if k < len(data.get("items") or []) else None)
            if not r:
                raise ProviderError(f"Model không trả bản dịch cho cảnh {it['scene_id']}")
            out.append({f: (r.get(f) or "").strip() if it.get(f) else "" for f in ("subject", "environment", "camera", "action", "keep")})
        return out

    def image_prompt(self, bible, desc, brief) -> str:
        bible_small = {k: v for k, v in (bible or {}).items() if not k.startswith("_")}
        return self._call(prompts.rewrite_image_prompt(bible_small, desc, brief), prompts.PROMPT_SCHEMA,
                          "image_prompt").get("image_prompt", "")


class OpenAICompatScriptProvider(LLMScriptProvider):
    name = "openai_compat"
    label = "Model ngôn ngữ (chuẩn OpenAI: LLM cục bộ / Ollama / dịch vụ đám mây)"
    description = "Gọi /v1/chat/completions. Dùng cho LLM cục bộ (llama.cpp, Ollama, LM Studio) hoặc dịch vụ tương thích."

    def _headers(self) -> dict:
        key = os.environ.get(self.cfg.get("api_key_env") or "", "")
        return {"Authorization": f"Bearer {key or 'local'}"}

    def status(self):
        url = (self.cfg.get("base_url") or "").rstrip("/")
        if not url:
            return False, "Chưa cấu hình base_url"
        try:
            r = httpx.get(f"{url}/models", headers=self._headers(), timeout=4)
            if r.status_code < 500:
                return True, f"Kết nối được {url} (model {self.cfg.get('model')})"
            return False, f"Máy chủ trả lỗi {r.status_code}"
        except (httpx.ReadTimeout, httpx.WriteTimeout):
            # đã kết nối nhưng máy chủ đang bận sinh văn bản (LLM cục bộ xử lý từng yêu cầu)
            return True, f"Kết nối được {url} — đang bận xử lý yêu cầu khác (model {self.cfg.get('model')})"
        except Exception as e:  # noqa: BLE001
            return False, f"Không kết nối được {url}: {type(e).__name__}"

    def _call(self, user, schema, name, max_tokens=None):
        url = (self.cfg.get("base_url") or "").rstrip("/") + "/chat/completions"
        cap = int(self.cfg.get("max_tokens", 6000))
        body = {"model": self.cfg.get("model"), "temperature": float(self.cfg.get("temperature", 0.8)),
                "max_tokens": min(cap, max_tokens) if max_tokens else cap,
                "messages": [{"role": "system", "content": prompts.SYSTEM_VI}, {"role": "user", "content": user}]}
        mode = self.cfg.get("json_mode", "json_object")
        if mode == "json_schema":
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}}
        elif mode == "json_object":
            body["response_format"] = {"type": "json_object", "schema": schema}
        t0 = time.time()
        try:
            r = httpx.post(url, json=body, headers=self._headers(), timeout=float(self.cfg.get("timeout", 900)))
        except httpx.HTTPError as e:
            raise ProviderError(f"Không gọi được model ngôn ngữ ({url}): {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"Model ngôn ngữ trả lỗi {r.status_code}: {r.text[:300]}")
        data = r.json()
        choice = data["choices"][0]
        msg = choice["message"]["content"]
        try:
            res = parse_json(msg)
        except ProviderError:
            if choice.get("finish_reason") == "length":
                raise Truncated("Phản hồi của model bị cắt vì quá dài.")
            raise
        res["_usage"] = {**(data.get("usage") or {}), "seconds": round(time.time() - t0, 1), "model": data.get("model")}
        return res


class AnthropicScriptProvider(LLMScriptProvider):
    name = "anthropic"
    label = "Claude API (Anthropic)"
    paid = True
    chunk = 8
    description = "Model Claude qua API chính thức; tiếng Việt tốt nhất. Cần ANTHROPIC_API_KEY ở backend."

    def status(self):
        if not os.environ.get(self.cfg.get("api_key_env") or "ANTHROPIC_API_KEY"):
            return False, f"Chưa đặt biến môi trường {self.cfg.get('api_key_env') or 'ANTHROPIC_API_KEY'}"
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False, "Chưa cài gói anthropic (pip install anthropic)"
        return True, f"Đã cấu hình (model {self.cfg.get('model')})"

    def _client(self):
        key = os.environ.get(self.cfg.get("api_key_env") or "ANTHROPIC_API_KEY")
        if not key:
            raise ProviderNotConfigured("Chưa cấu hình khóa Claude API ở backend.")
        import anthropic
        return anthropic.Anthropic(api_key=key, timeout=float(self.cfg.get("timeout", 300)),
                                   base_url=self.cfg.get("base_url") or None)

    def _call(self, user, schema, name, max_tokens=None):
        import anthropic
        client = self._client()
        kwargs = dict(
            model=self.cfg.get("model", "claude-opus-5-5"),
            max_tokens=int(self.cfg.get("max_tokens", 16000)),
            system=prompts.SYSTEM_VI,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.cfg.get("effort", "medium"),
                           "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
        )
        t0 = time.time()
        try:
            try:
                resp = client.beta.messages.create(**kwargs, fallbacks="default")
            except TypeError:
                resp = client.beta.messages.create(**kwargs, extra_body={"fallbacks": "default"})
        except anthropic.RateLimitError as e:
            raise ProviderError("Claude API đang giới hạn tốc độ, thử lại sau ít phút.") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Claude API lỗi {e.status_code}: {str(e)[:300]}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(f"Không kết nối được Claude API: {e}") from e
        if resp.stop_reason == "refusal":
            raise ProviderError("Claude từ chối yêu cầu này. Hãy sửa lại ý tưởng/lời rồi thử lại.")
        if resp.stop_reason == "max_tokens":
            raise ProviderError("Phản hồi quá dài, bị cắt. Hãy gợi ý ít cảnh hơn mỗi lần.")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        res = parse_json(text)
        res["_usage"] = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens,
                         "seconds": round(time.time() - t0, 1), "model": resp.model}
        return res
