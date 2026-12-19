"""Optional: Claude on Amazon Bedrock ranks nothing and decides nothing. It rewrites the
template sentences into plainer English, one or two sentences per vessel.

Guardrails, in order:
1. Off unless config/model.yml or MW_MODEL_ENABLED turns it on.
2. The model only sees the evidence JSON we already stored.
3. Every number in its sentence must appear in that evidence (`numbers_ok`), otherwise
   that vessel keeps the template sentence. Same if the call fails or times out.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from mw.config import Config
from mw.records import Incident

log = logging.getLogger("brief.model")

SYSTEM = (
    "You write a daily operations brief about container ships approaching US ports. "
    "For each vessel you receive the detector evidence as JSON. Write one or two plain "
    "English sentences per vessel saying what is happening and why it matters for "
    "arrival timing. Use only facts and numbers present in that vessel's evidence. Do not "
    "speculate about causes that are not in the evidence. Do not use em dashes. "
    "Reply with JSON only: {\"<mmsi>\": \"<sentence>\", ...}."
)

_NUM = re.compile(r"\d+(?:\.\d+)?")


def _numbers(obj: Any) -> set[str]:
    text = json.dumps(obj)
    found = set(_NUM.findall(text))
    # Allow common derived forms: 31.0 -> 31, and day numbers inside ISO dates.
    found |= {n.rstrip("0").rstrip(".") for n in found if "." in n}
    found |= {str(int(n)) for n in found if n.isdigit()}
    return found


def numbers_ok(sentence: str, evidence: Any) -> bool:
    allowed = _numbers(evidence)
    return all(n in allowed or n.rstrip("0").rstrip(".") in allowed
               for n in _NUM.findall(sentence))


def _payload(inc: Incident, template: str) -> dict[str, Any]:
    return {"name": inc.name, "port": inc.port, "primary": inc.primary,
            "template_sentence": template,
            "signals": [{"kind": s.kind, **s.evidence} for s in inc.signals]}


def rewrite(incidents: list[Incident], templates: dict[int, str], cfg: Config,
            client: Any | None = None) -> dict[int, tuple[str, str]]:
    """Return {mmsi: (sentence, source)} for the incidents the model handled cleanly."""
    if not incidents:
        return {}
    payload = {str(i.mmsi): _payload(i, templates[i.mmsi]) for i in incidents}
    model_id = cfg.model["model_id"]
    try:
        if client is None:
            from anthropic import AnthropicBedrockMantle

            client = AnthropicBedrockMantle(aws_region=cfg.model.get("region", "us-east-1"))
        resp = client.messages.create(
            model=model_id, max_tokens=int(cfg.model.get("max_tokens", 2000)), system=SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload)}],
        )
        blocks = [b for b in resp.content if getattr(b, "type", "") == "text"]
        text = "".join(getattr(b, "text", "") for b in blocks)
        start, end = text.find("{"), text.rfind("}")
        parsed = json.loads(text[start:end + 1]) if start >= 0 else {}
    except Exception as exc:  # noqa: BLE001 - any failure means "use templates"
        log.warning("model call failed, using templates: %s", type(exc).__name__)
        return {}
    out: dict[int, tuple[str, str]] = {}
    for i in incidents:
        s = parsed.get(str(i.mmsi))
        if not isinstance(s, str) or not s.strip() or "—" in s:
            continue
        if cfg.model.get("strict_numbers", True) and not numbers_ok(s, payload[str(i.mmsi)]):
            log.info("model sentence for %s cites a number not in evidence, kept template",
                     i.mmsi)
            continue
        out[i.mmsi] = (s.strip(), model_id)
    return out
