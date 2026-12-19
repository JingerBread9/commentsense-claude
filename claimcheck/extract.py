"""Step 1: pull check-worthy factual claims out of a comment.

Uses a forced tool call so the output is always valid JSON. (Citations are
not used in this step, so there is no conflict with structured output.)
"""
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

TOOL = {
    "name": "record_claims",
    "description": "Record the check-worthy factual claims found in the comment.",
    "input_schema": {
        "type": "object",
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": "Self-contained factual statement in English.",
                        },
                        "span": {
                            "type": "string",
                            "description": "Exact substring of the comment the claim came from.",
                        },
                    },
                    "required": ["claim", "span"],
                },
            }
        },
        "required": ["claims"],
    },
}


def extract_claims(client, comment: str, usage: dict, max_claims: int = config.MAX_CLAIMS):
    response = client.messages.create(
        model=config.MODEL,
        max_tokens=1024,
        system=SYSTEM,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "record_claims"},
        messages=[{"role": "user", "content": f"<comment>\n{comment}\n</comment>"}],
    )
    config.add_usage(usage, response)
    return parse_claims(response, max_claims)


def parse_claims(response, max_claims: int):
    for block in response.content:
        if getattr(block, "type", None) == "tool_use" and block.name == "record_claims":
            claims = block.input.get("claims", [])
            return [c for c in claims if c.get("claim", "").strip()][:max_claims]
    return []
