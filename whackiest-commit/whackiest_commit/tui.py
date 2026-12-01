"""Terminal interaction (Phase 6). Not implemented yet."""

from __future__ import annotations

import sys
from typing import Optional, Sequence


def editor_main(argv: Optional[Sequence[str]] = None) -> int:
    """`whack-editor` shim, set as core.editor. Real behaviour arrives in Phase 6."""
    print("whack-editor: not implemented yet (roadmap Phase 6)", file=sys.stderr)
    return 1
