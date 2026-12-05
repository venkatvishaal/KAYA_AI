"""Step references in plan inputs.

- A string that is exactly "$s1" or "$s1.data.bids.0.vendor_id" is replaced by that value from step s1's result.
- Inside a for_each step, "{item}" / "{item.field}" in strings is replaced by the current item's value.
No code is evaluated: only dict keys and list indexes are followed.
"""
import re

REF = re.compile(r"^\$([A-Za-z0-9_-]+)((?:\.[A-Za-z0-9_-]+)*)$")
ITEM = re.compile(r"\{item((?:\.[A-Za-z0-9_-]+)*)\}")


class RefError(ValueError):
    """The plan refers to something that doesn't exist: the step fails visibly."""


class RefNone(RefError):
    """The plan's reference is valid but the value is empty (e.g. no acceptable vendor): the step is skipped."""


def _follow(value, path: str):
    for part in [p for p in path.split(".") if p]:
        if value is None:
            raise RefNone(f"'{part}' requested but the referenced value is empty")
        if part == "data" and isinstance(value, dict) and "data" not in value:
            continue  # conductor/tool results are flat; accept the specialists' "data" wrapper too
        if isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        elif isinstance(value, dict) and part in value:
            value = value[part]
        else:
            raise RefError(f"no '{part}' in referenced value")
    return value


def step_refs(obj) -> set[str]:
    """Step ids referenced anywhere in obj."""
    if isinstance(obj, str):
        m = REF.match(obj)
        return {m.group(1)} if m else set()
    if isinstance(obj, dict):
        return set().union(*(step_refs(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(step_refs(v) for v in obj)) if obj else set()
    return set()


def resolve(obj, results: dict, item=None):
    if isinstance(obj, str):
        m = REF.match(obj)
        if m:
            if m.group(1) not in results:
                raise RefError(f"step {m.group(1)} has no result yet")
            return _follow(results[m.group(1)], m.group(2))
        if item is not None and ITEM.search(obj):
            whole = ITEM.fullmatch(obj)
            if whole:  # keep the item's type (list, number...) when the string is only the placeholder
                return _follow(item, whole.group(1))
            return ITEM.sub(lambda mm: str(_follow(item, mm.group(1))), obj)
        return obj
    if isinstance(obj, dict):
        return {k: resolve(v, results, item) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve(v, results, item) for v in obj]
    return obj
