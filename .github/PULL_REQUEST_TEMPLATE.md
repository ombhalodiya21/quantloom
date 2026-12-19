## Summary
<!-- Concise description of the change and rationale -->

## Related Issue
<!-- Closes #123 -->

## Verification Checklist
- [ ] **No Secrets Committed:** Confirmed zero `.env`, `*.db`, API keys, secrets, or tokens are included.
- [ ] **Backend Checks:** Ran `ruff check .`, `pytest -q`, `python scripts/check_licenses.py`, and `pip-licenses --fail-on="GPL;AGPL;LGPL"`.
- [ ] **Frontend Checks:** Ran `npm run build`, `npm test`, and `npm run license-check` inside `web/`.
- [ ] **Secret Scan:** Ran `gitleaks detect --source . --no-git --verbose` with zero findings.
- [ ] **Legal / License Notice:** Any new open-source dependencies or brand references comply with MIT / Apache-2.0 notices (`THIRD_PARTY_NOTICES.md`) and introduce zero GPL/AGPL/LGPL packages.
