"""Chinese text for exported V2 reports. Same dictionary and rules as frontend/src/i18n/core.ts."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DICT: dict[str, str] = json.loads((Path(__file__).parent / "zh.json").read_text(encoding="utf-8"))
_TOKEN = re.compile(r"(\{#?\d\}|\[s\])")
_ANY = r"((?:(?![.!?]\s| = ).)+?)"      # never runs across a sentence end
_NUM = r"((?:[^A-Za-z]|x\b|[KM]\b|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)+?)"


def _compile(k: str) -> tuple[re.Pattern[str], list[str], str]:
    parts = ["s?" if p == "[s]" else _NUM if re.fullmatch(r"\{#\d\}", p) else _ANY if re.fullmatch(r"\{\d\}", p) else re.escape(p) for p in _TOKEN.split(k)]
    return re.compile("".join(parts), re.S), re.findall(r"\{#?(\d)\}", k), DICT[k].replace("{#", "{")


_PATTERNS = [_compile(k) for k in sorted((k for k in DICT if _TOKEN.search(k)), key=lambda k: -len(_TOKEN.sub("", k)))]
_SEPS = (("; ", "；"), (", ", "，"), (" · ", " · "), (" → ", " → "), (": ", "："), (" = ", " = "))


def _plain(s: str) -> bool:
    return not re.search(r"[A-Za-z]{2}", s)


def _match(s: str, depth: int) -> str | None:
    for rx, ids, out in _PATTERNS:
        m = rx.fullmatch(s)
        if m:
            vals = {i: _run(v, depth + 1) for i, v in zip(ids, m.groups())}
            return re.sub(r"\{(\d)\}", lambda x: vals[x.group(1)], out)
    return None


def _find(s: str, depth: int) -> str | None:
    hit = DICT.get(s) or _match(s, depth)
    if hit is not None:
        return hit
    parts = re.split(r"(?<=[.!?])\s+", s)
    if len(parts) > 1:
        out: list[str] = []
        found = False
        i = 0
        while i < len(parts):          # longest known run of sentences first
            j = min(len(parts), i + 4)
            while j > i + 1 and " ".join(parts[i:j]) not in DICT:
                j -= 1
            one = " ".join(parts[i:j])
            done = DICT[one] if j > i + 1 else _find(one, depth + 1)
            found = found or done is not None
            out.append(done if done is not None else one)
            i = j
        if found:                      # otherwise the full stop may belong to an abbreviation such as "est."
            return _join(out)
    if s.endswith(".") and len(s) > 1:
        t1 = _find(s[:-1], depth + 1)
        if t1:
            return t1 + "。"
    tail = re.fullmatch(r"(.+) ([-+]?\$?\d[\d.,]*[%x]?)", s)      # "Add-to-cart rate -23.8%"
    if tail and tail.group(1) in DICT:
        return f"{DICT[tail.group(1)]} {tail.group(2)}"
    for sep, to in _SEPS:
        q = s.split(sep)
        if len(q) < 2 or len(s) > 200:
            continue
        r = [p if _plain(p) else _find(p, depth + 1) for p in q]
        if any(x is not None and x != p for x, p in zip(r, q)):
            return to.join(x if x is not None else p for x, p in zip(r, q))
    return None


def _join(parts: list[str]) -> str:
    """No space after Chinese punctuation, one space between English sentences."""
    return "".join(p if i == 0 or parts[i - 1][-1:] in "。！？；" else " " + p for i, p in enumerate(parts))


def _run(s: str, depth: int = 0) -> str:
    core = s.strip()
    if not core or depth > 6:
        return s
    if _plain(core):
        return DICT.get(core, s)
    hit = _find(core, depth)
    lead = re.match(r"^([.,;:—·]) +(?=\S)", core)
    if hit is None and lead:       # text that follows a bold label
        rest = core[lead.end():]
        done = _run(rest, depth + 1)
        if done != rest or lead.group(1) in ".,;:":
            hit = {".": "。", ",": "，", ";": "；", ":": "："}.get(lead.group(1), lead.group(1) + " ") + done
    return s if hit is None else s.replace(core, hit, 1)


@lru_cache(maxsize=4096)
def translate(s: str) -> str:
    out = _run(s)
    if out == s:
        return s
    return re.sub(r"([\u4e00-\u9fff])([A-Za-z])", r"\1 \2", re.sub(r"([A-Za-z])([\u4e00-\u9fff])", r"\1 \2", out))


def translate_markdown(text: str) -> str:
    """Line by line, keeping headings, bullets, tables, quotes and bold."""
    def inline(s: str) -> str:
        return "".join(f"**{translate(p[2:-2])}**" if p.startswith("**") and p.endswith("**") and len(p) > 4 else translate(p) for p in re.split(r"(\*\*[^*]+\*\*)", s))

    out = []
    for line in text.split("\n"):
        if line.startswith("|"):
            out.append(line if set(line) <= set("|-") else "| " + " | ".join(inline(c.strip()) for c in line.strip("|").split(" | ")) + " |")
        else:
            m = re.match(r"^(#+ |- |> )?(.*)$", line)
            out.append((m.group(1) or "") + inline(m.group(2)))
    return "\n".join(out)
