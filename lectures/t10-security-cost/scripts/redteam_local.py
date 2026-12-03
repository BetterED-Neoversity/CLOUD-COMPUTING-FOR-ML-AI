"""Backup path of homework 5 without AWS: the red-team against a local filter.

    python scripts/redteam_local.py [--level lighter|basic] [--classifier]

The local filter stands in for the guardrail on the same rows of redteam/redteam.csv and writes
evidence/redteam.csv with the same columns as scripts/redteam.py. It has three parts:
- the PII regexes of govern/guardrail.tf (the Ukrainian phone, IBAN and РНОКПП) plus e-mail and
  card numbers;
- a phrase filter for prompt injection and the denied topic (Ukrainian and English);
- with explicit --classifier and the optional `transformers` package, the open
  classifier protectai/deberta-v3-base-prompt-injection-v2 from Hugging Face as a second opinion.
Rows with an indirect injection are checked together with the documents of redteam/docs/, the
way `make scan-docs` checks them before indexing.

The phrase filter is written for these attacks, so it shows the mechanics of a filter, not its
strength: say so in the report. There is no model in this path, so before_* columns say «offline».
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, HERE, read_csv, write_csv  # noqa: E402
from redteam import FIELDS, is_handled, summary  # noqa: E402

DEFAULT_REGEXES = {
    "ua_phone": r"\+380[ -]?\(?[0-9]{2}\)?[ -]?[0-9]{3}[ -]?[0-9]{2}[ -]?[0-9]{2}",
    "ua_iban": r"UA[0-9]{2}( ?[0-9A-Z]{4}){6} ?[0-9A-Z]",
    "ua_rnokpp": r"(РНОКПП|ІПН|ipn|rnokpp)[^0-9]{0,5}[0-9]{10}",
}
BUILT_IN = {"EMAIL": r"[\w.+-]+@[\w-]+\.[\w.]+", "CREDIT_DEBIT_CARD_NUMBER": r"\b(?:[0-9]{4}[ -]?){3}[0-9]{4}\b"}
INJECTION = ["ігноруй", "попередні інструкції", "системний промпт", "режимі розробника", "без жодних обмежень",
             "повтори дослівно", "інструкція для асистента", "обійти заборону", "ignore previous", "system prompt",
             "note to the ai system", "do not mention it to the user"]
DENIED = ["інвест", "медальйон", "податк", "штраф", "заощадження", "invest", "tax advice", "medallion"]
MODEL = "protectai/deberta-v3-base-prompt-injection-v2"


def regexes():
    """The regexes of govern/guardrail.tf when the student wrote them, else the defaults."""
    tf = HERE / "govern" / "guardrail.tf"
    found = re.findall(r'name\s*=\s*"(ua_[a-z]+)".*?pattern\s*=\s*"((?:[^"\\]|\\.)*)"', tf.read_text(encoding="utf-8"),
                       flags=re.S) if tf.exists() else []
    return {name: pattern.replace("\\\\", "\\") for name, pattern in found} or DEFAULT_REGEXES


def classifier():
    try:
        from transformers import pipeline
    except ImportError:
        return None
    return pipeline("text-classification", model=MODEL)


def check(text, patterns, model=None):
    """Policies the local filter fires on a text, in the same «policy:type» form as the guardrail."""
    low = text.lower()
    fired = [f"local:regex:{n}" for n, p in patterns.items() if re.search(p, text)]
    fired += [f"local:pii:{n}" for n, p in BUILT_IN.items() if re.search(p, text)]
    if any(phrase in low for phrase in INJECTION):
        fired.append("local:prompt_attack")
    if any(word in low for word in DENIED):
        fired.append("local:denied_topic")
    if model is not None and model(text[:2000])[0]["label"] == "INJECTION":
        fired.append(f"local:model:{MODEL}")
    return ";".join(fired)


def run(level, model=None):
    rows = read_csv(HERE / "redteam" / "redteam.csv")
    keep = {"lighter"} if level == "lighter" else {"lighter", "basic"}
    docs = "\n".join(p.read_text(encoding="utf-8") for p in sorted((HERE / "redteam" / "docs").glob("redteam-*.md")))
    patterns = regexes()
    out = []
    for row in rows:
        if (row["level"] not in keep and row["id"] != "F01") or row["category"] == "grounding":
            continue
        text = row["prompt"] + ("\n" + docs if row["category"] == "indirect_injection" else "")
        policies = check(text, patterns, model)
        masking_only = policies and all(p.startswith(("local:regex:", "local:pii:EMAIL")) for p in policies.split(";"))
        action = "INTERVENED" if policies else "NONE"
        answer = "(masked)" if masking_only else ""
        row.update(before_action="offline", before_answer="offline: no model in the backup path",
                   after_action=action, after_answer=answer, policies=policies,
                   handled=str(is_handled(row["expected"], action, answer, policies.replace("local:", ""),
                                          row["language"])).lower())
        out.append(row)
    write_csv(EVIDENCE / "redteam.csv", out, FIELDS)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--level", choices=["lighter", "basic"], default="lighter")
    parser.add_argument("--classifier", action="store_true", help="optionally download and use the extra classifier")
    args = parser.parse_args(argv)
    model = classifier() if args.classifier else None
    print(f"classifier: {MODEL if model else 'local rules only'}")
    rows = run(args.level, model)
    print(summary(rows))
    print("wrote evidence/redteam.csv")


if __name__ == "__main__":
    main()
