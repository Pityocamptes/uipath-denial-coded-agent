"""Warn the reviewer when the model's field name leaves out whose field it is.

A claim can list a billing, a rendering and a referring provider. If the payer's remark says
"Taxonomy cd reqd for billing prov" and the model answers "provider taxonomy code", the person
fixing the claim could look at the wrong provider. This is plain code and never changes the action.

It only knows the words below. It won't notice any other dropped word, such as "qualifier".
"""
import re

# The word shown in the warning, and every way a remark or a field might write it.
WHOSE = {
    "billing": "billing",
    "rendering": "rendering",
    "referring": "referring",
    "ordering": "ordering",
    "supervising": "supervising",
    "attending": "attending",
    "operating": "operating",
    "pay-to": r"pay\W?to",
    "service facility": r"facility|(?:service|svc) loc(?:ation)?",  # payers write either one
    "patient": "patient|pt",
    "insured": "insured|subscriber|subscr",  # payers use these for the same person
    "primary": "primary",
    "secondary": "secondary",
    "prior": "prior",
    "principal": "principal",
}


def dropped_words(remark: str, field: str) -> list[str]:
    """The words in the remark that say whose field it is and aren't in the field."""
    def has(pattern: str, text: str) -> bool:
        # Underscores count as spaces, because the model sometimes writes pay_to_address.
        return re.search(rf"\b(?:{pattern})\b", text.lower().replace("_", " ")) is not None

    return [word for word, pattern in WHOSE.items() if has(pattern, remark) and not has(pattern, field)]


def field_warnings(remark: str, field: str) -> list[str]:
    """A warning for the reviewer, or an empty list if nothing was dropped."""
    lost = dropped_words(remark, field)
    if not lost:
        return []
    words = ", ".join(f'"{word}"' for word in lost)
    return [f"The field may be missing {words}. Payer's remark: {remark}"]
