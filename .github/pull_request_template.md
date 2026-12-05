## Intent

<!-- The written intent this change starts from: its one outcome and its
brief, issue, or MVP.md line (polyglotic-hq). Fix small things in the files
you touch; note bigger things found along the way here. -->

## What changed

## Release notes

<!-- Would people using the app notice this? Then add one plain-language
line to RELEASE-NOTES.md's Unreleased, under New, Better or Fixed, in this
pull request, and copy it here. Otherwise write "none". -->

## What was tested

<!-- What you ran and what it showed, and what wasn't tested. A bug fix
comes with a test that fails without the fix. -->

## Performance budgets

<!-- For product changes, which budgets in perf/budgets.py this touched and
what they measured (or "none"). -->

## Rules that never relax

<!-- Automatic checks and Claude's review replace the old checklist
(polyglotic-hq ENGINEERING.md v2). Only note the lines below if this change
touches them: -->

- **Protocol:** if the desktop-server protocol changed, do older app versions still work?
- **Privacy:** usage tracking stays content-free (no audio, caption text or personal data logged or sent); if what we keep, how long or who sees it changed, update the privacy papers (040's PRIVACY.md, the site's page and the record of processing).
- **Dates:** date code names whose day it is (Melbourne or UTC) and is tested at 13:30 UTC.
