# M3 Release Checklist (#197)

Team-internal runbook for tagging `m3-release`, publishing the images, and submitting to Canvas. The TA-facing instructions are in [`docs/milestone3/README.md`](milestone3/README.md).

**Rule: the tag goes on the exact commit we demo.** Do not tag until steps 1–2 are done, and do not push new commits to `main` between tagging and the demo. If something must change after tagging, delete the tag and redo steps 3–6 (see [Re-tagging](#re-tagging)).

## 1. Ready to tag

- [ ] Every M3 feature PR is merged to `main`. As of 2026-12-03 the open ones are:
  - Driver role and demo drivers (#151), Delivery model (#152), complete order snapshot (#163)
  - Owner status updates (#147), cancelling (#148), driver workflow (#156, #157), if still in scope
  - Demo data (#194), `docs/milestone3` (#196), export and dry-run scripts (#195)
- [ ] Demo driver account(s) added to `demo-data/users.json` and both READMEs once #151 lands. `tests/test_demo_data.py` should require the `driver` role.
- [ ] The TODO in `docs/milestone3/README.md` is replaced with the status, cancel and driver scenarios.
- [ ] `python scripts/sync_milestone3.py` has been run and its output committed.
- [ ] CI is green on the commit to tag: `pytests`, `docker-build` **and** `docker-dry-run`.
- [ ] Final presentation (#198) is rehearsed against this build.

## 2. Local rehearsal on the candidate commit

```bash
git switch main && git pull
scripts/export-images.sh HEAD
scripts/dry-run-release.sh release --keep    # all checks must pass
```

With `--keep`, the app stays up at <http://localhost:18080>. Walk through every scenario in `docs/milestone3/README.md` by hand, as each role, then stop it with the command the script prints.

## 3. Tag

```bash
git switch main && git pull
SHA=$(git rev-parse HEAD)
git tag -a m3-release "$SHA" -m "Milestone 3 release"
git push origin m3-release
```

## 4. Export from the tag and dry-run again

```bash
git fetch --tags
scripts/export-images.sh m3-release           # writes release/ and release/MANIFEST.txt
scripts/dry-run-release.sh release
grep '^commit:' release/MANIFEST.txt         # must equal $SHA
```

## 5. Publish the GitHub Release with public download links

```bash
gh release create m3-release \
  release/backend-m3.tar release/frontend-m3.tar release/docker-compose.yml release/MANIFEST.txt \
  --verify-tag --title "Milestone 3 release" \
  --notes "Deploy: download the three files into one folder, then docker load -i backend-m3.tar; docker load -i frontend-m3.tar; docker compose up -d. Full instructions: docs/milestone3/README.md"
```

Release assets on a public repository download without signing in. Check every link while signed out (in a private window or with `curl`):

```bash
for f in backend-m3.tar frontend-m3.tar docker-compose.yml; do
  curl -sIL -o /dev/null -w "%{http_code} $f\n" \
    "https://github.com/QuinnHandy/cosc310-food-delivery/releases/download/m3-release/$f"
done                                          # each must print 200
```

The repository is public (checked 2026-12-03). If it is ever made private, these links will need a GitHub sign-in: upload the files somewhere with an "anyone with the link" share instead, and check them in a private window.

**Clean-machine check:** one teammate who did not build the images downloads the three files from those links onto their own machine and follows `docs/milestone3/README.md` from step 1, ideally on Windows, since CI covers only Linux.

## 6. Canvas PDF

Fill this in from `release/MANIFEST.txt`, export it to PDF, and submit on Canvas.

> **COSC 310 Team 11: Milestone 3 Submission**
>
> | | |
> |---|---|
> | Repository | https://github.com/QuinnHandy/cosc310-food-delivery |
> | Project board | https://github.com/users/QuinnHandy/projects/2 |
> | Tag | `m3-release` |
> | Commit SHA | `<full SHA from MANIFEST.txt>` |
> | Backend image | `<public link to backend-m3.tar>`, sha256 `<from MANIFEST.txt>` |
> | Frontend image | `<public link to frontend-m3.tar>`, sha256 `<from MANIFEST.txt>` |
> | Compose file | `<public link to docker-compose.yml>` |
> | Instructions | `docs/milestone3/README.md` at the tag |
>
> **Contribution**
>
> | Member | GitHub | Contribution % |
> |---|---|---|
> | Quinn Handy | QuinnHandy | __ % |
> | Asher Nathan | AsherHelloWorld | __ % |
> | Timo Clement | Timnims | __ % |
> | Samuel Mwanduka | anonymous1194 | __ % |
> | **Total** | | **100 %** |

Contribution percentages are **agreed by all four members** at the final meeting (team agreement, "Fairness"). Do not fill them in from the numbers below. GitHub activity as of 2026-12-03, for reference only. Re-run before the meeting, since commit counts miss reviews, design, testing and presentation work:

| Member | Merged PRs authored | Closed issues assigned |
|---|---|---|
| Quinn Handy | 22 | 21 |
| Asher Nathan | 16 | 20 |
| Timo Clement | 15 | 14 |
| Samuel Mwanduka | 15 | 13 |

```bash
gh pr list --state merged --limit 500 --json author -q '.[].author.login' | sort | uniq -c | sort -rn
gh issue list --state closed --limit 500 --json assignees -q '.[].assignees[].login' | sort | uniq -c | sort -rn
```

## 7. After submitting

- [ ] Close #195 and #197; move their cards to Done; close #199 once every sub-issue is closed.
- [ ] Do not push to `main` until marks are back, or make sure the tag still points at the submitted SHA (`git rev-parse m3-release^{commit}`).

## Re-tagging

Only before the Canvas deadline, and only if the team agrees:

```bash
gh release delete m3-release --yes
git push --delete origin m3-release && git tag -d m3-release
```

Then redo steps 3–6. The commit SHA and the image checksums change, so update the Canvas PDF.
