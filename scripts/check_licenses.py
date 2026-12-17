"""Verify installed Python packages contain zero GPL/AGPL/LGPL licenses.

Exits with code 0 when every installed distribution is free of copyleft
GPL-family licenses; exits with code 1 and lists offenders otherwise.
"""

from __future__ import annotations

import re
from importlib.metadata import distributions

COPYLEFT_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:A?L?GPL)|GNU\s+(?:Affero\s+|Lesser\s+)?General\s+Public\s+License",
    re.IGNORECASE,
)


def license_text(dist: object) -> str:
    """Collect concise license metadata from a distribution.

    Prefers structured SPDX expressions and Trove license classifiers so that
    huge bundled third-party notice blobs (for example SciPy's binary wheel
    notices) do not trigger false positives.
    """
    metadata = getattr(dist, "metadata", None)
    if metadata is None:
        metadata = dist
    parts: list[str] = []

    expression = metadata.get("License-Expression") if hasattr(metadata, "get") else None
    if expression:
        parts.append(str(expression))

    classifiers = metadata.get_all("Classifier") if hasattr(metadata, "get_all") else None
    if classifiers:
        parts.extend(
            str(item) for item in classifiers if str(item).startswith("License ::")
        )

    raw_license = metadata.get("License") if hasattr(metadata, "get") else None
    if raw_license:
        text = str(raw_license).strip()
        if len(text) <= 250:
            parts.append(text)
        elif not parts:
            parts.append(text[:250])

    return " | ".join(parts)


def find_copyleft(distributions_iter: object = None) -> list[tuple[str, str]]:
    violations: list[tuple[str, str]] = []
    dists = distributions_iter if distributions_iter is not None else distributions()
    for dist in dists:
        metadata = getattr(dist, "metadata", None)
        name = metadata.get("Name") if metadata is not None else "unknown"
        license_blob = license_text(dist)
        if COPYLEFT_PATTERN.search(license_blob):
            violations.append((str(name), license_blob))
    return violations


def main() -> int:
    total = sum(1 for _ in distributions())
    violations = find_copyleft()
    if violations:
        print(f"FAIL: found {len(violations)} package(s) with GPL/AGPL/LGPL licensing:")
        for name, blob in sorted(violations):
            print(f"  - {name}: {blob[:200]}")
        return 1
    print(f"OK: scanned {total} installed Python distributions; zero GPL/AGPL/LGPL licenses found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
