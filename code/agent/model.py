"""One shared run budget. Serial calls, no implicit SDK retries or redirects."""
import json
import time
from dataclasses import dataclass
from decimal import Decimal as D
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from .prompts import Draft, SYSTEM, VERSION, LEADS

MODEL = "gpt-4.1-mini-2025-04-14"
MAX_OUTPUT = 384
MAX_INPUT = 24000
# Configured USD per million tokens. Verify against the provider before enabling.
INPUT_RATE, OUTPUT_RATE = D("0.40"), D("1.60")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send(body, key):
    req = Request("https://api.openai.com/v1/chat/completions", data=body,
                  headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with build_opener(NoRedirect).open(req, timeout=30) as response:
        return json.load(response)


def cost(i, o):
    return (i * INPUT_RATE + o * OUTPUT_RATE) / 1000000


@dataclass
class Budget:
    tokens: int = 350000
    usd: D = D("1.00")

    def reserve(self, n):
        charge = cost(n, MAX_OUTPUT)
        if n > MAX_INPUT or n + MAX_OUTPUT > self.tokens or charge > self.usd:
            return False
        self.tokens -= n + MAX_OUTPUT
        self.usd -= charge
        return True


def check(draft, facts):
    # Closed grammar rejects even valid IDs or amounts placed in the wrong slot.
    for field, leads in LEADS.items():
        if getattr(draft, field) not in [lead + "{" + field + "}" for lead in leads]:
            raise ValueError("unsupported text")
    if draft.test_change not in (facts["options"] or [None]) or draft.what_if not in facts["conditions"]:
        raise ValueError("unsupported test or condition")
    return draft


def fallback(facts):
    return Draft(**{k: "{" + k + "}" for k in LEADS},
                 test_change=(facts["options"] or [None])[0], what_if=facts["conditions"][0])


def write(facts, budget, key, log, transport=send):
    base = dict(case_id=facts["case_id"], model=MODEL, prompt=VERSION, temperature=0)
    if not key:
        log.append(dict(base, status="offline", calls=0))
        return fallback(facts)
    for attempt in (1, 2):
        system = SYSTEM + (" Regenerate using only the exact allowed strings." if attempt == 2 else "")
        payload = dict(model=MODEL, temperature=0, max_completion_tokens=MAX_OUTPUT,
                       messages=[dict(role="system", content=system),
                                 dict(role="user", content=json.dumps(dict(facts, leads=LEADS)))],
                       response_format={"type": "json_schema", "json_schema": {
                           "name": "campaign_rationale", "strict": True, "schema": Draft.model_json_schema()}})
        body = json.dumps(payload).encode()
        # UTF-8 bytes upper-bound ordinary BPE text. Allow extra framing and schema overhead.
        bound = len(body) + 2048
        if not budget.reserve(bound):
            log.append(dict(base, status="cap", calls=0))
            break
        event = dict(base, attempt=attempt, calls=1, reserved_input=bound,
                     reserved_output=MAX_OUTPUT, reserved_usd=str(cost(bound, MAX_OUTPUT)))
        log.append(event)
        try:
            result = transport(body, key)
            usage = result["usage"]
            i, o = usage["prompt_tokens"], usage["completion_tokens"]
            if not (type(i) is type(o) is int and 0 <= i <= bound and 0 <= o <= MAX_OUTPUT):
                budget.tokens = 0
                raise ValueError("usage outside reservation")
            event.update(input_tokens=i, output_tokens=o, estimated_usd=str(cost(i, o)))
            choice = result["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError("incomplete")
            draft = check(Draft.model_validate_json(choice["message"]["content"]), facts)
            event["status"] = "accepted"
            return draft
        except HTTPError as exc:
            event["status"] = "http_" + str(exc.code)
            if exc.code not in (408, 429) and exc.code < 500:
                break
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            event["status"] = type(exc).__name__
        if attempt == 1:
            time.sleep(0.15)
    return fallback(facts)
