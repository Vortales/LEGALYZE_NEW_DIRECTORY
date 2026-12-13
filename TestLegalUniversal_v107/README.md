# TestLegalUniversal v107 — 2.50.0

v107 is a separate source snapshot based on v106. The v105/v106 directories remain unchanged. Release date: 2026-12-11; test access remains 14 days (`TRIAL_DAYS = 14`). This requested UI follow-up is also kept within v107.

## Targeted fixes

- **Conviction-record wording:** the shared Government instruction forbids explaining a record entry by an article's star rating. It requires the concrete penalty and term, supported by the current legislation PDF and case materials. Both Government Document methods (`review` and `decree`) attach the shared instruction; protected IAD/ID methods and their baseline were not changed.
- **Selected chain row:** rows in the flat “Цепочка этапов” list are explicitly selectable by mouse, and the clicked row remains highlighted through refreshes. The “Пересобрать” button and its caption follow that selected `2.N` node, rather than moving to the next workflow step after a response.
- **Rebuild and replacement:** “Пересобрать” re-sends a document request for the chosen step. On a successful new response, the previous active document package is archived as `Версия-NNN`; the new PNG, AI answer, document fields, and validation file become the active files. The new rebuild request filename is included in version snapshots.
- **Repeated facts in a ruling:** request-echo filtering preserves text repeated from the case history while it is inside the current `===ПОСТАНОВЛЕНИЕ===` block; filtering outside the ruling remains unchanged.
- **Compact HTML links for document pages:** page rows render as two bold links—`Название постановления —` and `стр. N`—both pointing to that page URL. The verbose “N страница · файл: …” tail, visible URL, `[N]` footnote, and formatting delimiters (`**`, `++`) are omitted from displayed text.

## Verification

- `tests/test_v106_unified_chain_evidence.py` plus existing `DossierLinksInTextTests`: **21 passed**.
- `python -m compileall -q .` and `git diff --check`: passed.
- The archived Step 4 answer was run through the production extractor: 5,293 of 5,538 characters remained, including the ruling marker, warrant authorization, and sentence; the earlier request-aware result had collapsed to 472 characters.
- GUI/Windows/Docossum runtime was not executed in this Linux environment. A few historical release tests remain pinned to earlier release numbers and artifacts.

The source archive is `TestLegalUniversal_v107_source.zip` at repository root. No archive case data is packaged.
