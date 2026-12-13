# TestLegalUniversal v108 — 2.51.0

v108 is a separate source snapshot based on v107; earlier version directories are unchanged. Release date is set to 2026-12-11 with 14 calendar days of test access (`TRIAL_DAYS = 14`). The archive case files used for diagnosis are not included.

## Targeted fixes

- **Page evidence links:** distinct user-entered page rows retain their own captions and clickable `href`s even when several pages share the same URL. Only an exact duplicate caption-and-URL row is suppressed. Previously, `manual_material_rows()` deduplicated by URL, so the first page link survived while later page labels were discarded.
- **Compact AI document fields:** parse compact headings such as `Название: … Кому: … Мотивировочная часть: … Резолюция: …` as document metadata/section boundaries. The document title is applied to the document type, the addressee/signature labels are not copied into facts, and the inline resolution is parsed into ruling points when there is no formal `ПОСТАНОВИЛ` block; if both appear, the formal block takes priority.
- **Selected Step 4 title:** the custom title `О запросе ордера Arrest and Search (AS)` now overrides the stale title already present in the base document fields, so the PNG and saved document title stay aligned.
- **Government instruction:** added an internal identity-number matching rule for OPZ, ID-card, and credential numbers; the model must not disclose this association and must call the document an ID card rather than a passport.
- **Confirmed HTML formatting:** retained removal of literal `**` and `++` delimiters from displayed material-page titles; the title itself remains bold and clickable.

## Verification

- `tests/test_v108_feedback.py`: **4 passed**; combined with the existing v99 link regressions: **17 passed**.
- `compileall` passed. Whitespace checks on v107→v108 changed-source hunks, the added regression file, and updated project docs passed; a full snapshot diff also reports inherited whitespace/CRLF in untouched files carried forward from v107.
- Full historical suite was attempted. It is not a clean release gate: many legacy tests are pinned to prior release documents/prompts that are not present in the checkout, and the run reported those pre-existing artifact/version mismatches. No protected IAD/ID logic was changed.
- GUI/Windows runtime was not executed in this Linux environment.

The source archive is `TestLegalUniversal_v108_source.zip` at repository root. No user archive or case data is included.
