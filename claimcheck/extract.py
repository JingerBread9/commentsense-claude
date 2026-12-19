"""Step 1: pull check-worthy factual claims out of a comment.

Uses structured outputs (JSON schema), so the result always parses. Citations
are not used in this step, so there is no conflict between the two features.
"""
import json

from . import config

SYSTEM = """You extract check-worthy factual claims from social media comments.

Rules:
- Keep only statements that could be verified or refuted with public evidence
  (numbers, events, dates, scientific or historical facts, attributed quotes).
- Skip opinions, predictions, jokes, questions, and personal experiences.
- Rewrite each claim so it stands alone: resolve pronouns, add the subject,
  keep the original meaning. Do not make it stronger or weaker.
- Write claims in English even if the comment is in another language.
- `span` must be copied exactly from the comment.
- If there are no check-worthy claims, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "span": {"type": "string"},
                },
                "required": ["claim", "span"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["claims"],
    "additionalProperties": False,
}


def extract_claims(client, comment: str, usage: dict, max_claims: int = config.MAX_CLAIMS):
    # Structured outputs (JSON schema). Sent via extra_body so it works across SDK versions.
    response = client.messages.create(
        model=config.MODEL,
        max_tokens=1024,
        system=SYSTEM,
        messages=[{"role": "user", "content": f"<comment>\n{comment}\n</comment>"}],
        extra_body={"output_config": {"format": {"type": "json_schema", "schema": SCHEMA}}},
    )
    config.add_usage(usage, response)
    return parse_claims(response, max_claims)


def parse_claims(response, max_claims: int):
    if getattr(response, "stop_reason", "end_turn") != "end_turn":
        return []  # refusal or max_tokens: output may not match the schema
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        claims = json.loads(text).get("claims", [])
    except (json.JSONDecodeError, AttributeError):
        return []
    return [c for c in claims if isinstance(c, dict) and c.get("claim", "").strip()][:max_claims]
