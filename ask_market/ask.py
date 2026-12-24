"""Question in, test card out. The AI sees the question and the card rules, and nothing else."""
import json
import re
import subprocess
import tempfile

from . import card, prompt

MODEL = "sonnet"


class AskError(Exception):
    pass


def claude(question, model):
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
           "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", prompt.text()]
    try:  # an empty folder, so no project notes leak into the question
        with tempfile.TemporaryDirectory() as d:
            run = subprocess.run(cmd, input=question, capture_output=True, text=True, timeout=120, cwd=d)
        out = json.loads(run.stdout)
    except FileNotFoundError:
        raise AskError("Claude Code is not installed: https://claude.com/claude-code")
    except (subprocess.TimeoutExpired, ValueError):
        raise AskError("Claude did not answer. Check that `claude` works on its own.")
    if out.get("is_error"):
        raise AskError(str(out.get("result"))[:200])
    return out["result"]


def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m[0]) if m else None
    except ValueError:
        return None


def to_card(question, model=MODEL, ask=claude):
    """One retry if the card breaks a rule, with the rule quoted back."""
    raw = parse(ask(question, model))
    try:
        return card.check(raw), (raw or {}).get("assumed") or []
    except card.CardError as e:
        problem = e
    raw = parse(ask(f"{question}\n\n(Your last card was rejected: {problem}. Card: {json.dumps(raw)}. "
                    "Send a corrected card, or refuse with other_data if it can't be done.)", model))
    try:
        return card.check(raw), (raw or {}).get("assumed") or []
    except card.CardError as e:
        raise AskError(f"I couldn't turn that into a test: {e}")
