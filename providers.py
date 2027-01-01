"""Outbound traffic is explicitly enabled per installation. No SQL execution tools."""

import os, json, time, threading, re, math
import httpx
from monitor import reserve, settle

# Conservative USD estimates as if the free requests were billable.
RATES = {
    "gemini-3.8-flash": (1.5, 7.5),
    "gemini-3.5-flash-lite": (0.30, 2.5),
    "openai/gpt-oss-20b": (0.17, 0.36),
    "openai/gpt-oss-120b": (0.33, 0.71),
}


class Unavailable(Exception):
    pass


class Refused(Exception):
    pass


class Invalid(Exception):
    pass


class Limited(Unavailable):
    pass


def model(name):
    if name == "gemini":
        return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    return os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


def active():
    chain = os.getenv("QC_PROVIDERS", "local").split(",")
    return list(
        dict.fromkeys(
            n for n in chain if n in ("gemini", "groq") and os.getenv(n.upper() + "_API_KEY")
        )
    )


def safe(q):
    return not re.search(
        r"@|\b\d{7,}\b|(?:sk-|gsk_|AIza)[a-zA-Z0-9_-]{8,}|\b(?:api[ _-]?key|ssn|phone number|address|token)\b",
        q,
        re.I,
    )


pause = {}
lock = threading.Lock()


def post(name, endpoint, headers, body, t, rate, output=1200):
    with lock:
        if pause.get(name, 0) > time.monotonic():
            raise Limited()
    if t.remaining() < 4:
        raise Unavailable()
    bound = ((len(json.dumps(body).encode()) + 512) * rate[0] + output * rate[1]) / 1e6
    try:
        key = reserve(t, bound)
    except RuntimeError:
        raise Limited() from None
    t.calls.append(name)
    try:
        with t.stage(name):
            response = httpx.post(
                endpoint, headers=headers, json=body, timeout=min(8, t.remaining() - 2)
            )
        if response.status_code == 429:
            delay = response.headers.get("retry-after", "60")
            with lock:
                pause[name] = time.monotonic() + min(3600, int(delay) if delay.isdigit() else 60)
            raise Limited()
        if response.status_code in (401, 403, 404) or response.status_code >= 500:
            raise Unavailable()
        if response.status_code != 200:
            raise Invalid()
        result = response.json()
        if not isinstance(result, dict):
            raise Invalid()
        if name == "embedding":
            t.embedding_cost += bound
            return result
        usage = result.get("usageMetadata", {}) if name == "gemini" else result.get("usage", {})
        inp = usage.get("promptTokenCount", usage.get("prompt_tokens"))
        total = usage.get("totalTokenCount", usage.get("total_tokens"))
        out = total - inp if total is not None else usage.get("completion_tokens")
        if type(inp) == int and type(out) == int and min(inp, out) >= 0:
            t.tokens += inp
            t.output += out
            settle(t, key, bound, (inp * rate[0] + out * rate[1]) / 1e6)
        return result
    except httpx.RequestError:
        raise Unavailable() from None
    except (TypeError, AttributeError, ValueError):
        raise Invalid() from None


def generate(name, instruction, payload, schema, t):
    mid = model(name)
    if mid not in RATES or mid.startswith("gemini") != (name == "gemini"):
        raise Invalid()
    secret = os.getenv(name.upper() + "_API_KEY")
    if not secret:
        raise Unavailable()
    question = json.dumps(payload, separators=(",", ":"))
    try:
        if name == "gemini":
            body = {
                "systemInstruction": {"parts": [{"text": instruction}]},
                "contents": [{"role": "user", "parts": [{"text": question}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": schema,
                    "maxOutputTokens": 1200,
                },
            }
            result = post(
                name,
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + mid
                + ":generateContent",
                {"x-goog-api-key": secret},
                body,
                t,
                RATES[mid],
            )
            if result.get("promptFeedback", {}).get("blockReason"):
                raise Refused()
            item = result["candidates"][0]
            if item.get("finishReason") in (
                "SAFETY",
                "BLOCKLIST",
                "PROHIBITED_CONTENT",
                "RECITATION",
                "SPII",
            ):
                raise Refused()
            if item.get("finishReason") != "STOP":
                raise Invalid()
            content = "".join(
                p.get("text", "") for p in item["content"]["parts"] if not p.get("thought")
            )
        else:
            body = {
                "model": mid,
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": question},
                ],
                "reasoning_effort": "low",
                "max_completion_tokens": 1200,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "decision", "strict": True, "schema": schema},
                },
            }
            result = post(
                name,
                "https://api.groq.com/openai/v1/chat/completions",
                {"Authorization": "Bearer " + secret},
                body,
                t,
                RATES[mid],
            )
            item = result["choices"][0]
            if item["message"].get("refusal") or item.get("finish_reason") == "content_filter":
                raise Refused()
            if item.get("finish_reason") != "stop":
                raise Invalid()
            content = item["message"]["content"]
        value = json.loads(content)
        if not isinstance(value, dict):
            raise Invalid()
        t.model = mid
        return value
    except (KeyError, IndexError, AttributeError, TypeError, ValueError):
        raise Invalid() from None


def embed(text, t):
    key = os.getenv("GEMINI_API_KEY")
    if not key or "gemini" not in active():
        raise Unavailable()
    result = post(
        "embedding",
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:embedContent",
        {"x-goog-api-key": key},
        {"content": {"parts": [{"text": text}]}, "outputDimensionality": 768},
        t,
        (0.2, 0),
        0,
    )
    values = result.get("embedding", {}).get("values", [])
    if len(values) != 768 or not all(
        isinstance(x, (int, float)) and math.isfinite(x) for x in values
    ):
        raise Invalid()
    size = math.sqrt(sum(x * x for x in values))
    if not size:
        raise Invalid()
    return [x / size for x in values]
