# Rules for choosing the thresholds, as written before the runs

"Merge / recruit" are `--family_similarity_min_model_coverage` / `--recruit_min_model_coverage`. "The desktop pilot" is
universe 8, "the seven laptop universes" are universes 1 to 7, and "the user" is the author of this benchmark. The
results are in the [README](../../README.md#results-nf-coreproteinfamilies).

## `standard`

> Written 2026-12-31T13:34:06+02:00, before any run or score at 0.8/0.8 on universes 1 to 7. Known by then: 0.9/0.9 and 0.8/0.9 on these universes, all three on the desktop pilot, where 0.8/0.8 was best in `standard` (F1 0.937) and worst in `iterative`.
>
> Only `standard`. The limits of the pilot's rule, here on the seven universes pooled, against 0.9/0.9:
>
> 1. Out if: more than 5 decoy rows or 3 contaminated families more per universe on average, mean precision of the best matches more than 0.01 lower, or curated sequences recovered more than 0.5 points lower.
>
> 2. Of the arms left: highest mean best F1 (missed = 0); within 0.005 counts as equal. Equal: more curated sequences recovered (within 0.5 points is equal), then the lower share of sequences in 2+ families.
>
> Reported beside it: members kept after merging, missed families and why, paired intervals. The user decides on any default.

## `iterative`

> Written 2026-12-31T16:25:38+02:00, before any run or score of `iterative` at 0.8/0.8 on universes 1 to 7. Known by then: `iterative` at 0.9/0.9 and 0.8/0.9 on all eight universes, at 0.8/0.8 on the desktop pilot only (F1 0.9657 against 0.9759, precision 0.0134 lower), and `standard` at all three on all eight, where 0.8/0.8 won.
>
> A. `iterative`, the rule used for `standard`: the seven laptop universes pooled, against 0.9/0.9.
>
> 1. Out if: more than 5 decoy rows or 3 contaminated families more per universe on average, mean precision of the best matches more than 0.01 lower, or curated sequences recovered more than 0.5 points lower.
>
> 2. Of the arms left: highest mean best F1 (missed = 0); within 0.005 counts as equal. Equal: more curated sequences recovered (within 0.5 points is equal), then the lower share of sequences in 2+ families.
>
> B. One shared default or one per algorithm:
>
> - 0.8/0.8 wins A: one shared default, 0.8/0.8.
>
> - 0.8/0.8 passes the limits of A1, loses A2, and its F1 is within 0.005 of the winner: one shared default is enough, at a small cost to `iterative`, to be stated.
>
> - Otherwise: each algorithm needs its own.
>
> Reported beside it: paired intervals, universes better and worse, members kept, missed families and why, the pool with the desktop. The user decides on any default.
