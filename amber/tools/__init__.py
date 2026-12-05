"""Importing this package registers every tool."""
from amber.tools import files, items, mailbox, records, schedule  # noqa: F401  (registration side effect)
from amber.tools.base import ToolContext, call, catalog, get, set_failures  # noqa: F401


def recovery_handlers(ctx: ToolContext) -> dict:
    """All fn/verify pairs for executor.recover() after a restart."""
    return {**mailbox.recovery_handlers(ctx), **records.recovery_handlers(ctx)}
