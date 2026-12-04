# Release-light affected-test mapping

`release_light_affected_tests.py` compares a separately verified base and head.
It only selects tests; it never invokes pytest. Its JSON output records the
resolved head SHA, explicit route type, and sorted test paths.

Every changed non-doc, non-workflow path outside `tests/` must have an exact key
in `release_light_affected_tests.json`. To extend the boundary, review the
production change and add its repository-relative path with one or more focused
tests that exist at the comparison head. A changed test selects itself, but
cannot substitute for a missing production mapping. Deleted mapped tests make
selection fail rather than emitting a nonexistent target.

Renames are deliberately inspected as a deletion plus an addition, independent
of local Git rename settings. A production-to-production rename therefore needs
reviewed mapping entries for both paths; a production-to-docs rename still needs
an entry for the removed production path.

Paths below `docs/`, Markdown files, and `.github/workflows/` are classified
explicitly. Product changes take precedence in a mixed comparison.
