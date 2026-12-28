"""Optional: let the writer agent use Claude. Everything works without this.

Set USE_CLAUDE=1, install the `anthropic` package and sign in (see README).
If anything goes wrong the writer falls back to its template.
"""
import json
import os

PROMPT = """Write a three-sentence sales report for a manager, using only these facts.
Include the grand total and the best region. Copy each number exactly and add no other
numbers, percentages or dates. Reply with the report only.

"""


def write_with_claude(facts: dict) -> str | None:
    if os.environ.get("USE_CLAUDE") != "1":
        return None
    try:
        import anthropic
    except ImportError:
        print("USE_CLAUDE is set, but the 'anthropic' package is not installed. Using the template.")
        return None
    try:
        response = anthropic.Anthropic().messages.create(
            model="claude-opus-5-6",
            max_tokens=16000,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": PROMPT + json.dumps(facts)}],
        )
    except (anthropic.AnthropicError, TypeError) as error:  # TypeError: no credentials found
        print(f"Claude was not available ({type(error).__name__}). Using the template.")
        return None
    if response.stop_reason != "end_turn":
        return None
    return "".join(block.text for block in response.content if block.type == "text").strip() or None
