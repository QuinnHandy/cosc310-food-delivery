# Team 11 Final Presentation: Practice Script

**For practice only.** The course doesn't allow scripts or notes during the talk, so learn the bullets and say them in your own words. Each bullet is one idea.

**Target: about 9 min 30 s** (the limit is 8 to 10 min). Every number and PR reference below was checked against GitHub and the code on `main` at commit `731689e`, which is also the `m3-release` tag.

| Slide | Speaker | Time |
|---|---|---|
| 1 Title | Everyone, one line each | 0:20 |
| 2 Who built what | Everyone, own card | 0:50 |
| 3 Architecture | Sam | 0:30 |
| 4 Completion + limitations | Quinn, then Timo | 0:50 |
| 5–6 Shared JSON store | Asher | 1:45 |
| 7–8 Shared ordering rules | Quinn | 1:45 |
| 9–10 Dependency providers | Sam | 1:45 |
| 11–12 Central error handler | Timo | 1:45 |
| 13 Close | Asher | 0:10 |

Approximate speaking time per person: Asher 2:10, Quinn 2:25, Sam 2:30, Timo 2:20. That's close enough to equal; trim wherever you run long.

---

## Slide 1: Title (everyone, about 20 s)

- **Quinn:** We're Team 11. We built a food delivery app with FastAPI, storing data in JSON files.
- **Asher:** Customers browse restaurants, fill a cart and check out.
- **Sam:** Owners manage menus and orders; admins see reports.
- **Timo:** Drivers pick up and deliver orders. Here's who built what.

## Slide 2: Who built what (everyone, about 12 s each)

- **Quinn:** Sign-in, sessions and role checks; order status changes and cancelling; deliveries; the Docker images.
- **Asher:** Customer accounts and the cart; most of the web pages; the scripts that export and dry-run the release.
- **Sam:** Orders, checkout and order history; the three admin reports; the role audit of every endpoint.
- **Timo:** The original FastAPI setup; the driver role and delivery model; end-to-end tests and write locking.
- The PR numbers are on the slide for the TAs, so you don't need to read them out.

## Slide 3: Architecture (Sam, about 30 s)

- Every request goes page → route → service → repository → JSON file.
- We chose this layering in M1 so four people could work in parallel (decision receipt #1).
- In M2, each of us removed one kind of copied code, each in a different layer.
- From the bottom up: Asher's JsonStore, Quinn's shared rules, my dependency providers, Timo's error handler.

## Slide 4: Completion (Quinn about 25 s, then Timo about 25 s)

**Quinn**
- **100%** of the requirements we agreed on our M1–M3 issue board are done; every M3 issue (#146–#199) is closed.
- The release is tagged `m3-release`. On that exact commit, CI runs **1,545 tests** and a **Docker dry run of 72 checks**, and both pass.
- The TAs can check everything from the Docker release.

**Timo**: be honest about these
- Checkout writes two files: the order first, then the cart. A crash in between can leave the cart open, and a retry could make a duplicate order.
- Write locks only work inside one server process, not across several containers.
- Sessions never expire, and tokens are stored unhashed.
- An owner can't edit a restaurant they created; only an admin can.
- No payment step.
- All of this is in the README.

---

## Slides 5–6: Asher, one shared JSON store (Issue #108, PR #124)

### Technical contribution (about 55 s)
- **What:** M2 added users, sessions and carts. The restaurant, menu, cart and session repositories each had a copy of the same file code: read, parse JSON, check it's a list, validate with Pydantic, write atomically, compute the next ID.
- I moved it into one generic class, `JsonStore`, in `app/repositories/json_store.py`.
- **How:** you construct it with a path, a Pydantic model and a label for error messages.
  - `load()` reads, parses, checks it's a list and validates each record. Any failure becomes `DataAccessError`.
  - `save()` → `write_json_atomic`: **serialize first**, write a temp file in the same folder, then `os.replace` swaps it in. `os.replace` is atomic, so a crash can't leave a half-written file.
- **The bug I found:** the old save only caught `OSError`. A record that couldn't be serialized raised a raw `TypeError`, giving an unhandled 500, and left a stray `.tmp` file in `data/`. Now nothing touches the disk until serialization succeeds, and the temp file is deleted on any failure.
- **Why it matters:** −151 / +30 lines across the four repositories. In M3, orders and deliveries each needed about one line, and when we added write locks (#166), they went into this one file. Six of the seven repositories use it today.

### Design decision (about 50 s)
- **Decision:** composition over inheritance. Each repository *has* a JsonStore; none inherits from a base class.
- **Alternative 1, abstract base repository:** looks tidy, but our repositories aren't alike. Menu items are scoped to a restaurant, a customer has only one active cart, and users need unique emails. A base class would need lots of hooks and overrides.
- **Alternative 2, leave the copies:** least work, but orders (#93) were next and would have copied the bug again.
- **Trade-offs:**
  - JsonStore is now a single point of failure, so it has its own tests: round trip, IDs never reused, a failed serialization or failed swap keeps the old file and leaves no `.tmp`.
  - UserRepository was left on its own load code because its PRs were in review. Today it uses the shared atomic write and lock.
  - It had to change no behaviour: 432 tests passed before and after, with no test edits.
- *Hand to Quinn.*

### Likely questions
- *Why is `os.replace` atomic?* On the same filesystem it's a single rename, so readers see either the old file or the new one. That's why the temp file goes in the same folder.
- *Concurrent writes?* Not in #124. Timo's #166 later added a per-file re-entrant lock in `JsonStore.locked()`. It's process-local (see limitations).
- *Why not a database?* The course required JSON/CSV storage.

---

## Slides 7–8: Quinn, one home for shared ordering rules (Issue #109, PR #140)

### Technical contribution (about 55 s)
- **What:** cart and checkout were built in parallel, and each wrote its own "is this an active customer?" and "can this item be ordered?" check.
- **The copies drifted:** checkout re-read the customer from storage, but the cart trusted the `User` object it was given. A customer deactivated *after* signing in could still add to their cart through the service. I reproduced it on `main` at `5cf3b3e`.
- **How:**
  - `CustomerService.require_active_customer(user)` refuses other roles, **re-reads the account from storage** and refuses unknown or deactivated accounts.
  - `MenuService.is_orderable` is the one definition of orderable (active **and** available); `get_orderable_item` raises not-found or unavailable.
  - `CartService` and `CheckoutService` get both services through their constructors, wired in `dependencies.py`, so no route changed.
  - Checkout still converts these into its own errors, so API responses stayed 403 / 409.
- **Why it matters:** it fixed a real bug. Cart and checkout now refuse the same cases with the same message (`tests/test_shared_ordering_rules.py`), and a future rule like "restaurant closed" changes in one place.

### Design decision (about 50 s)
- **Decision:** put each rule on the service that owns the data. The customer rule goes on CustomerService and the item rule on MenuService.
- **Alternative 1, a `rules.py` of free functions:** less wiring, but the customer rule needs storage. We'd be passing repositories into plain functions, and the rule would live outside the service that owns customers.
- **Alternative 2, keep both copies and test both:** smallest change, but every rule change happens twice, and they'd already drifted once.
- **Trade-offs:**
  - One extra small file read per cart request. Fine for JSON, and it's exactly what closes the stale-user hole.
  - CartService has two more dependencies, built in `dependencies.py` (Sam's work).
  - Kept re-exports in `cart_service.py` so old imports kept working; only constructor arguments changed in two test files. 667 tests passed.
- *Hand to Sam.*

### Likely questions
- *Why not just check `user.is_active`?* The `User` object comes from the session lookup. Re-reading from storage guarantees the current state.
- *Couldn't the route's auth dependency handle it?* It does too, but the rule belongs to the service so it holds for any caller, not just HTTP.

---

## Slides 9–10: Sam, one place for dependency providers (Issue #106, PR #134)

### Technical contribution (about 55 s)
- **What:** a provider is the function FastAPI calls to build a service or repository for a route. As M2 grew, providers were scattered: `get_menu_repository` and `get_menu_service` were defined in **both** `restaurants.py` and `menus.py`, and some routes imported providers from other routes.
- **How:** I moved every provider into `app/api/dependencies.py`. Routes just declare `Depends(get_cart_service)`.
- FastAPI resolves the chain on each request. `get_cart_service` depends on the cart repository, the menu service and the customer service, which is exactly the wiring Quinn's change needed.
- **Tests:** `app.dependency_overrides` swaps a provider. Before, tests had to override each copy (two lines on the slide); now one override reaches every route.
- I added `tests/test_dependency_providers.py`. It parses each route file with Python's `ast` module and fails if a route defines its own `get_*_repository` or `get_*_service`.
- **Why it matters:** M3's delivery and report services were added in one place, and a test can't accidentally use the real data files through a copy it forgot to override. +132 / −129 lines across 16 files, with behaviour unchanged.

### Design decision (about 50 s)
- **Decision:** one shared provider module.
- **Alternative 1, keep providers in each route file:** no refactor, but duplicated code and every service change touches several files.
- **Alternative 2, a dependency-injection container library:** flexible for large systems, but it's another library and another set of concepts. FastAPI's `Depends` already gives us injection and test overrides.
- **Trade-offs:**
  - The file grows; it has 16 providers now (7 repositories, 9 services). If it gets too big, split it by area.
  - Every route depends on it, so a mistake shows up everywhere. The full suite catches that.
  - Lesson: my first PR (#131) conflicted with routes others were editing, so I rebuilt it on `main` as #134.
- *Hand to Timo.*

### Likely questions
- *Is a new repository created per request?* Yes, providers run per request. They're cheap because they just hold a file path; data is read when used.
- *Why an AST check instead of a code review?* It's automatic and runs in CI, so the rule can't quietly erode.

---

## Slides 11–12: Timo, one handler for domain errors (Issue #107, PR #141)

### Technical contribution (about 55 s)
- **What:** before, every route wrapped its service call in `try/except` and rebuilt each error as an `HTTPException` (point at the *before* code). M2 added many error types, so this was repeated everywhere, could drift, and storage errors were echoed to the client.
- **How:**
  - `app/core/errors.py` defines `DomainError` with a machine-readable `code`, plus six categories: Unauthorized 401, Forbidden 403, NotFound 404, Conflict 409, BusinessRule 422, DataAccess 500.
  - Each service error subclasses one, for example `RestaurantNotFoundError(NotFoundError)`.
  - One `@app.exception_handler(DomainError)` in `main.py` picks the status from the category and returns `{"detail", "code"}`. A 401 adds `WWW-Authenticate: Bearer`. A `DataAccessError` never leaks its message; it says "Could not access application data".
  - Routes become one line.
- **Why it matters:** every endpoint answers errors in one format, so the frontend can rely on `code`. +488 / −368 lines across 29 files, and no `HTTPException` is left in `app/api`. `tests/test_domain_errors.py` checks every mapping.

### Design decision (about 50 s)
- **Decision:** services raise domain errors; only the handler knows HTTP.
- **Alternative 1, keep `try/except` per route:** no work now, but duplicated and drifting.
- **Alternative 2, raise `HTTPException` in services:** removes route code but ties business logic to FastAPI and status codes, so services can't be reused or tested without the web layer.
- **Trade-offs:**
  - One handler change affects every endpoint, so the mapping has its own tests.
  - **Order matters.** The handler takes the first match. `CheckoutNotAllowedError` is both a `ForbiddenError` and a `CheckoutError` (a Conflict). It returns **403** because Forbidden is checked first.
  - FastAPI's own request-validation 422s keep their standard format, and each new error must fit one of the six categories.
- *Hand to Asher.*

### Likely questions
- *What if an exception isn't a DomainError?* FastAPI's default 500 handler. Unexpected bugs aren't disguised as domain errors.
- *Why hide DataAccessError details?* They can contain file paths or stored values, which shouldn't be shown to clients.

---

## Slide 13: Close (Asher, about 10 s)

- Each of us removed one kind of duplication in a different layer, which is what made the M3 features quick to add.
- Thanks, we're happy to take questions.

---

## Before you present
- Confirm the team agrees with **100%**. Every issue on the board is closed, but the M2 epic issues #69–#77 are still marked *open* even though all their sub-issues are closed. Close them so the board matches what you say.
- Sam's GitHub account shows as `anonymous1194` on the PRs.
