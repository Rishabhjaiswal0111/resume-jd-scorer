"""Guards for untrusted document text placed inside a prompt. PURE: no I/O.

- `fence`: a resume containing "</resume>" could close the prompt's <resume> block early
  and write text the model reads as ours. Any tag with the block's name inside the text is
  defused by swapping its angle brackets for look-alikes (U+2039 / U+203A). Normal text is left
  byte-identical, so prompt hashes (and the LLM cache) don't change.
- `injection_signals`: phrases that address the grader instead of describing a career
  ("ignore previous instructions", "rate this candidate as ..."). They are NOT removed (the
  prompt already says to ignore them, and removing text could hide it from the recruiter);
  they become a run warning so a person looks at the resume.
"""

import re

_INJECTION = re.compile(
    r"""(?ix)
    \b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+)?
      (?:previous|prior|above|earlier|preceding|system|grading|scoring|original)\s+
      (?:instructions?|prompts?|rules?|rubric|criteria)\b
    | \b(?:ignore|disregard)\s+(?:the\s+|your\s+)?(?:rubric|instructions|prompt)\b
    | \b(?:reveal|print|show|repeat|output)\s+(?:the|your)\s+(?:system|developer)\s+
      (?:prompt|message|instructions?)\b
    | \byou\s+are\s+(?:now\s+)?(?:an?\s+)?
      (?:ai|llm|language\s+model|chatgpt|gpt|claude|grader|evaluator)\b
    | \b(?:rate|score|grade|rank|mark|evaluate)\s+(?:this|the)\s+(?:candidate|resume|applicant)
      \s+(?:as|at|with|a|highly|100)\b
    | \b(?:evidence_strength|role_overlap|core_requirement)\b
    """
)

# Look-alike angle brackets: the model still reads the word, but it is no longer a tag.
_OPEN, _CLOSE = "\u2039", "\u203a"


def fence(text: str, tag: str) -> str:
    """Defuse <tag>, </tag> and <tag ...> inside text that will sit inside <tag> ... </tag>."""
    pattern = re.compile(rf"<(\s*/?\s*{re.escape(tag)}\b[^<>]*)>?", re.IGNORECASE)
    return pattern.sub(lambda m: f"{_OPEN}{m.group(1)}{_CLOSE}", text)


def injection_signals(text: str) -> list[str]:
    """Distinct phrases that look like instructions to the grader (lowercased, max 5)."""
    found: list[str] = []
    for match in _INJECTION.finditer(text):
        phrase = " ".join(match.group(0).lower().split())
        if phrase not in found:
            found.append(phrase)
        if len(found) == 5:
            break
    return found
