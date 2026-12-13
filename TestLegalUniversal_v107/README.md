# TestLegalUniversal v107 — 2.50.0

v107 is a new source snapshot based on v106. The v105/v106 directories are kept unchanged. Release date: 2026-12-11; test access remains 14 days (`TRIAL_DAYS = 14`).

## Targeted fixes

- **Conviction-record wording:** the shared Government instruction now forbids explaining a record entry by an article's star rating. It requires describing the concrete penalty and term, and only when the current legislation PDF and case materials support it. Both Government Document methods (`review` and `decree`) attach this common instruction; IAD/ID methods and their protected baseline were not changed.
- **Selected chain step:** the `Сформировать` action resolves the canonical `2.N` node from the currently selected flat-chain row instead of relying only on the persisted plan number. This prevents a selected later document (for example, visible Step 4 / node `2.3`) from being sent as an earlier step when stored state is stale.
- **Repeated facts in a ruling:** request-echo filtering no longer removes lines that happen to repeat case history while they are inside the current `===ПОСТАНОВЛЕНИЕ===` block. Echo filtering outside the ruling remains in place.
- **Clickable material names:** material captions longer than the former 90-character limit, including a page label and filename, are now rendered as the visible link text; the direct URL stays in `href`.

## Verification

- `tests/test_v106_unified_chain_evidence.py`: **13 passed** (includes selected-node, repeated-facts, long-caption link, and Government instruction-routing regressions).
- `python -m compileall -q .`: passed; `git diff --check`: passed.
- The archived Step 4 answer was re-run through the production extractor: 5,293 of 5,538 characters remained, including the ruling marker, warrant authorization, and sentence; the previous request-aware result had collapsed to 472 characters.
- GUI/Windows/Docossum runtime was not executed in this Linux environment; the tests cover parser/routing and the archived answer, not a live generated dossier.

The distributable source snapshot is `TestLegalUniversal_v107_source.zip` at repository root. No archive case data is included.
