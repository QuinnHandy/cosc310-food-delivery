# Roles, Sign-in, and Data Integrity

This document explains who may do what, how sign-in works, which order data is copied and which is only referenced, the order of writes in each multi-step workflow, and the known limits of JSON-file storage. It describes the code on `main` as of Milestone 3. The endpoint list and error codes are in [`api-contract.md`](api-contract.md).

Every rule below comes from the route dependencies in `app/api/dependencies.py` (`require_role`, `require_restaurant_access`) or from the services named in the table. If a rule here and the code disagree, the code is right and this file needs fixing.

## Roles

| Role | How the account is made | What it can do today |
|---|---|---|
| `customer` | Self-registration (`POST /customers`), or seeded | Browse, manage its cart, check out, view and cancel its own orders, manage its own profile |
| `restaurant_owner` | Seeded or created by an admin. Has a `restaurant_id` | Manage its own restaurant and menu, view and change the status of orders placed at that restaurant, cancel those orders while they are `placed` or `accepted`. May create restaurants, but cannot edit one it created (see *Known limits*) |
| `admin` | Seeded only | Everything an owner can do for any restaurant. Manage customers (view, deactivate), view any customer's orders, view and change any order |
| `driver` | Seeded only (`driver1`, `driver2`) | Sign in and sign out. **No delivery endpoint exists yet**, so every other route returns 403 |

Admin accounts have no cart and cannot check out. Owners and drivers cannot use the cart either. The cart and checkout routes accept only the `customer` role.

## Role matrix

The columns show which role may call each endpoint. "Own" means the restaurant or order must belong to the caller, and a customer's order must be theirs. Public means no token is needed.

| Endpoint | Public | Customer | Owner | Admin | Driver |
|---|---|---|---|---|---|
| `GET /health` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `GET /restaurants`, `GET /restaurants/{id}` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `GET /restaurants/{id}/menu` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `POST /auth/login` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `POST /auth/logout` (any valid token) | | ✓ | ✓ | ✓ | ✓ |
| `POST /customers` (register) | ✓ | | | | |
| `GET`, `PATCH /customers/me`, `POST /customers/me/deactivate` | | ✓ | | | |
| `GET /customers/{id}`, `POST /customers/{id}/deactivate` | | | | ✓ | |
| `GET /customers/{id}/orders` | | | | ✓ | |
| `GET /customers/me/orders` | | ✓ | | | |
| `GET /cart`, `POST`/`PATCH`/`DELETE /cart/items…`, `DELETE /cart/items` | | ✓ | | | |
| `POST /checkout` | | ✓ | | | |
| `POST /restaurants` (create) | | | ✓ | ✓ | |
| `PATCH /restaurants/{id}` | | | own | ✓ | |
| `POST`/`PATCH`/`DELETE /restaurants/{id}/menu…` | | | own | ✓ | |
| `GET /restaurants/{id}/orders` | | | own | ✓ | |
| `GET /orders/{id}` | | own | own restaurant | ✓ | |
| `PATCH /orders/{id}/status` (`accepted`, `preparing`, `ready_for_pickup`) | | | own restaurant | ✓ | |
| `POST /orders/{id}/cancel` (only from `placed` or `accepted`) | | own | own restaurant | ✓ | |

A deactivated account is refused on every protected route with 403, whatever its role. See *Accounts and sign-in*.

### Status changes by role

The status transition table in `app/services/order_service.py` is the single source of truth for who may move an order. The routes above only expose the transitions that owners and admins make now.

| From | To | Allowed roles in the table |
|---|---|---|
| `placed` | `accepted` | owner (own restaurant), admin |
| `accepted` | `preparing` | owner (own restaurant), admin |
| `preparing` | `ready_for_pickup` | owner (own restaurant), admin |
| `ready_for_pickup` | `out_for_delivery` | driver, admin. **No route exposes this yet** (#156/#157) |
| `out_for_delivery` | `delivered` | driver, admin. **No route exposes this yet** (#156/#157) |
| `placed` or `accepted` | `cancelled` | customer (own order), owner (own restaurant), admin |

`delivered` and `cancelled` are final. Any other change returns 409.

## Accounts and sign-in

**Sign-in.** `POST /auth/login` checks the email and password. The response contains a random bearer token (`secrets.token_urlsafe(32)`), the user ID and the role. The token is sent on later requests as `Authorization: Bearer <token>`. The server stores each token with its user ID in `data/sessions.json`.

**Checks on every request.** For each protected request, the server looks up the token, loads the account from `data/users.json`, and checks that the account is still active. The role is read from the stored account on every request, not copied into the token. So a role change or deactivation takes effect immediately.

**Sign-out.** `POST /auth/logout` deletes the session. Using that token again returns 401.

**Tokens do not expire.** A session lasts until it is revoked by logout or until its account is deactivated. There is no time limit.

**Unknown email and wrong password.** Both return the same 401 response. For an unknown email the server still runs one password hash, so the response time does not show whether the email exists.

**Deactivated accounts.** The password is checked before the active flag. A correct password on a deactivated account returns 403, so only the account holder learns that it is deactivated. After deactivation, an existing token returns 403 on protected routes.

**Storage.** Passwords are stored only as salted PBKDF2-SHA256 hashes. Session tokens are stored as plain text in `data/sessions.json`. That file is git-ignored and created at runtime.

## Snapshot versus reference

An order is a record of what was true at checkout. The order endpoints return the stored order and never look up current menu, restaurant or profile data to build the response. The full table is in [`api-contract.md`](api-contract.md#what-an-order-copies-and-what-it-only-references). In short:

| Kind | Fields |
|---|---|
| **Copied at checkout (snapshot)** | `restaurant_name`, `customer_name`, `customer_phone`, `delivery_address`, each item's `name` and `unit_price`, `quantity`, every total (`line_total`, `subtotal`, `delivery_fee`, `total`) |
| **Only referenced by ID** | `customer_id`, `restaurant_id`, each item's `menu_item_id`. They are used for linking and for permission checks, and never to fill in display data |
| **Changed after checkout** | `status` and `status_history` only. Nothing else on an order is ever changed by the API |

A later menu price change, a restaurant rename, or a profile edit does not change an existing order. An older order saved before a field existed loads with a default (for example `""` for `customer_name`, or `[]` for `status_history`).

## Order of writes in multi-step workflows

Each step is one write to one file unless stated otherwise. Each JSON write replaces the whole file through a temporary file, so a crash mid-write cannot leave a half-written file.

### Checkout (`POST /checkout`)

1. Check that the customer is active. Stop with 403 if not.
2. Check that the profile has a delivery address. Stop with 422 if not.
3. Find the active cart. Stop with 409 if it is empty, or if its restaurant no longer exists.
4. Check each item is still orderable at the cart's restaurant. Stop with 409 if one is not.
5. Build the order from current prices. Nothing has been written yet.
6. **Write 1:** save the order to `data/orders.json`. If this fails, nothing else has changed.
7. **Write 2:** mark the cart `checked_out` in `data/carts.json`.

If write 2 fails after write 1 succeeds, the order exists but the cart is still active. A retry of checkout would then create a second order. This is a known gap (see *Known limits*). Compensating step today: remove the duplicate from `data/orders.json` by hand, or reset the demo with `docker compose down -v`. PR #212 (open, titled "Keep the order when closing the cart fails") is the team's open fix for this path; this document describes `main`.

### Order status change (`PATCH /orders/{id}/status`, `POST /orders/{id}/cancel`)

Both routes call `OrderService.change_status`, which runs the whole sequence under the order file's lock:

1. Read the order.
2. Check the caller may change it (owner: own restaurant; customer: own order; admin: any). Stop with 403 if not.
3. Check the change is in the transition table. Stop with 409 if not.
4. Check the caller's role may make the change. Stop with 403 if not.
5. **Write:** save the new status and append one `status_history` entry to `data/orders.json`. This is one write.

Because it is one write, a failure leaves the order unchanged. Two requests that try the same change at the same time cannot both succeed: the second one reads the new status and gets 409.

### Restaurant and menu edits

One write per request, to `data/restaurants.json` or `data/menus.json`. These writes are not locked (see *Known limits*).

### Deliveries and reports

Delivery creation, driver assignment, pickup and completion are implemented through `DeliveryService` (#153–#157).

Pickup and completion coordinate changes to the delivery and its associated order. The delivery is saved first, followed by the order. If the order update fails, a compensating write attempts to restore the previous delivery state.

Reports are read-only and calculated from persisted order snapshots through `ReportService` (#159–#161). They do not modify stored application data.

Revenue counts delivered orders only. Most-ordered items are calculated from non-cancelled orders. Order status counts include every stored order.

## Known limits

These limits are what the team should be ready to explain at the presentation. Each one is also listed in the README.

- **Delivery updates are not atomic across files.** Pickup and completion update both delivery and order records. Compensating writes are best-effort if storage fails during the workflow.
- **Checkout is not atomic across files.** The order is written before the cart is closed. See the checkout section above.
- **Locks are partial and per process.** Order writes are serialized by a per-file lock inside one server process. Writes to users, carts, sessions, menus and restaurants are not locked (#166). Two server processes writing the same file would not share the lock.
- **Tokens do not expire** and are stored unhashed in `data/sessions.json`.
- **An owner cannot edit a restaurant they created.** `POST /restaurants` does not link the new restaurant to the caller, so the owner gets 403 on that restaurant's edits and menu. Only an admin can change it. This is a product gap, not an intended rule.
- **Web pages have no order status or cancel buttons.** The status and cancel endpoints are used through `/docs` or another API client.
- **No payment step.** Orders record a total, but nothing is charged.
- **Demo passwords are public.** Every seeded account uses `Password123!`, which is in the README. Demo data is not for real use.
