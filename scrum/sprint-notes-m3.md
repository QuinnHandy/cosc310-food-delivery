# Sprint Notes: M3

These notes summarize M3 work based on GitHub issues and pull requests on `main`. Meeting details, dates, retrospective items and contribution percentages must be filled in by the team. Items marked TODO are not in the repository history.

## Sprint info

- **Sprint:** M3 Release and Demo
- **Recorded window:** merged M3 PRs dated December 2–3, 2026 (Pacific time). TODO: confirm the formal sprint start date.
- **Team:** Quinn Handy (@QuinnHandy), Asher Nathan (@AsherHelloWorld), Timo Clement (@Timnims), Samuel Mwanduka (@anonymous1194)
- **Scrum Master / facilitator:** TODO (team to confirm)

## Sprint goal

From the M3 issues: package the app as a Docker release that the TA can load and run without building anything; complete the order workflow after checkout (status changes, cancel, history); add the driver role and the delivery data model; and finish the M3 documents (README, API contract, roles, provenance, sprint notes).

## Sprint backlog

| Issue(s) | Task | Member | Status |
|---|---|---|---|
| #191 | Backend Dockerfile | Quinn | Done (PR #200) |
| #192 | Frontend Dockerfile with nginx reverse proxy | Quinn | Done (PR #201) |
| #193 | docker-compose for the full app, README section, `docker-build` CI job | Quinn | Done (PR #202) |
| #146 | Order status transitions and status history | Quinn | Done (PR #203) |
| #147, #148 | Owner status endpoint and cancel endpoint | Quinn | Done (PR #214) |
| #166 | Per-file write lock | Quinn | Partly done (order writes only, PR #214); other files open |
| #151 | Driver role and demo driver accounts | Timo | Done (PR #204) |
| #152 | Delivery model and repository | Timo | Done (PR #205) |
| #149 | Restaurant order list; owner view of an order | Samuel | Done (PR #206) |
| #163 | Customer name and phone in the order snapshot | Samuel | Done (PR #207) |
| #195 | Release export and dry-run scripts, CI job | Asher | Done (PR #210) |
| #197 | Release tagging and Canvas runbook | Asher | Done (PR #211) |
| #194 | Demo data with orders in every status | Asher | In review (PR #208, open) |
| #196 | `docs/milestone3` folder for the TA | Asher | In review (PR #209, open) |
| #186–#189 | M3 README, API contract, roles, provenance and sprint notes | Quinn | In review (docs PR for these issues) |
| #212 | Keep the order when closing the cart fails | Samuel | In review (PR #212, open) |
| #153–#157 | Delivery service, routes and driver workflow | TODO | Not started on `main` |
| #159–#161 | Reports | TODO | Not started on `main` |
| #198 | Final presentation | TODO | TODO |

## Stand-up / meeting log

TODO: no meeting record is in the repository. Add dates, attendance and decisions.

## Sprint review

**Completed (merged to `main`):** the Docker release (backend and frontend images, compose file, export and dry-run scripts, CI jobs); the order status workflow with its transition table and history; owner status changes and cancellation; the driver role and demo driver accounts; the delivery model and repository; the restaurant order list; and the customer name and phone in order snapshots.

**Problems and fixes:**
- The release dry run failed on its first startup check: `curl` writes no response file when the connection is refused, and the script stopped on the missing file. Fixed in PR #214 (three lines in `scripts/dry-run-release.sh`).
- PR #203's review found that an invalid status change returned 409 before the ownership check, so a caller could read another customer's order status from the message. Fixed in PR #214: ownership is checked first, and a test covers it.
- Writing the M3 docs found that an owner who creates a restaurant cannot edit it, and that checkout is not atomic across files. Neither is fixed in this sprint. They are listed as known limitations in the README and in `docs/roles-and-data.md`.
- The web pages have no order-status or cancel buttons, so the demo walkthrough uses `/docs`. Not fixed.

**Still to verify before the demo:**
- A Firefox pass of the frontend (#192, #193). Only Chrome has been checked.
- CI green on the candidate commit, including `docker-dry-run`.
- Reviews and merges of open PRs #208, #209 and #212.
- The delivery workflow (#153–#157): decide whether it is in scope for the demo. Until it is built, drivers cannot act, and the README says so.
- Lock coverage for the remaining JSON files (#166).
- Provenance rows marked TODO for teammates.
- The release rehearsal and tag, following `docs/m3-release-checklist.md`.

## Retrospective

TODO: the team fills this in.

**What went well:** TODO

**What to improve:** TODO

**Action items:** TODO

## Contribution summary

PR counts below are merged M3 PRs authored, not a measure of effort. Percentages must be agreed by the team.

| Member | M3 merged PRs authored | Main contributions | Contribution % (confirm) |
|---|---|---|---|
| Quinn Handy | 5 (#200, #201, #202, #203, #214) | Docker images and compose, order status workflow, owner and cancel endpoints | TODO |
| Asher Nathan | 2 (#210, #211) | Release scripts and CI job, release runbook | TODO |
| Timo Clement | 2 (#204, #205) | Driver role and accounts, delivery model | TODO |
| Samuel Mwanduka | 2 (#206, #207) | Restaurant order list, customer snapshot fields | TODO |

Open PRs not counted above: #208 and #209 (Asher), #212 (Samuel), and the M3 docs PR (Quinn).
