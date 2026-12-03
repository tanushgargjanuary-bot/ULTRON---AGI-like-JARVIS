#!/usr/bin/env python3
"""Read-only diagnostic for ULTRON's optional native Linux AT-SPI bridge.

Prints aggregate accessibility-tree facts only. It never prints control names,
text values, window titles or password contents, and it never performs actions.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.ui_atspi import AtspiAdapter, available  # noqa: E402
from core.ui_tree import Node  # noqa: E402


def _walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.children:
        yield from _walk(child)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", default="", help="optional substring matching an application or window title")
    parser.add_argument("--depth", type=int, default=6, choices=range(1, 10),
                        help="maximum accessibility-tree depth (default: 6)")
    args = parser.parse_args(argv)

    usable, reason = available()
    if not usable:
        print(f"AT-SPI: NOT AVAILABLE — {reason}")
        return 2

    adapter = AtspiAdapter(availability=(usable, reason))
    try:
        root = adapter.snapshot(app=args.app, max_depth=args.depth)
    except Exception as exc:
        print(f"AT-SPI: SESSION AVAILABLE, TREE CHECK FAILED — {type(exc).__name__}: {exc}")
        return 3

    nodes = list(_walk(root))
    roles = Counter(node.role for node in nodes)
    actionable = sum(bool(node.actions) and not node.sensitive for node in nodes)
    redacted = sum(node.sensitive for node in nodes)

    print("AT-SPI: AVAILABLE")
    print("Accessibility tree: PASS")
    print(f"Accessible nodes: {len(nodes)}")
    print(f"Actionable controls: {actionable}")
    print(f"Protected controls redacted: {redacted}")
    print("Role counts:")
    for role, count in sorted(roles.items()):
        print(f"  {role}: {count}")
    print("No actions performed. No control names or text values were printed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
