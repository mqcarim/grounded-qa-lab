# Result history

`first-test-run-19a8030.json` is the first run on the sealed test split, produced by the code at
commit `19a8030`, the commit that declared the acceptance criteria. Anyone can reproduce it with:

```sh
git worktree add ../first-run 19a8030
cd ../first-run && uv run gqlab run --out ../first-run-results
```

It differs from the current results because of the changes listed in [docs/METHODOLOGY.md](../../docs/METHODOLOGY.md) under
"Changes made after the first test-split run". Its metric names follow the code at that commit:
`accuracy` there counts correct refusals as correct, which this repository now reports
separately.
