# Field regression corpus

These fixtures use synthetic values. Only structural features come from
the field runs. No original files, screenshots or network access are needed.

| Field shape | Reproduction |
|---|---|
| Round 5 homework, short key beside a 90-character run | `identifiers.md`, second table |
| Round 11 report, mixed Chinese, Latin, digits and inline code without manual spaces | `identifiers.md`, paragraph and aligned table |
| Round 11 process record, two long fields with underscores beside a short label | `comparison.md`, captioned table with long values in different rows |
| Round 11 process record, short identifiers separated by Chinese punctuation in a narrow column | `comparison.md`, last table |
| Round 5 homework, math occurs only inside table cells after extraction | `test_field_corpus.py` checks package detection for headers and rows |
| Dense report tables across pages | `test_field_corpus.py` generates 89 rows and checks headers and row order |

The second table in `comparison.md` is a control. Its short link label
should keep its natural width regardless of the length of the target.
