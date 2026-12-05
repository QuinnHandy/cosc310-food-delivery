# COSC 310 Food Delivery

**Team 11** — A food delivery application built with FastAPI, Pydantic, a small web frontend, and JSON-file persistence.

## Milestone 2 — Integrated Food Delivery System

Milestone 2 extends the Milestone 1 restaurant browsing and management features into a connected ordering workflow:

- **Authentication:** Sign in and out with bearer-token sessions.
- **Customer accounts:** Register, view or update a profile and delivery address, and deactivate an account.
- **Restaurant and menu management:** Authorized owners and administrators can create and update restaurants, add and edit menu items, change availability, and deactivate items.
- **Shopping cart:** Customers can add, update, remove, and clear items. Cart prices reflect the current menu.
- **Checkout:** Customers can place an order from their cart. The server rechecks customer eligibility, delivery address, item availability, quantities, and current prices.
- **Order history:** Customers can view their own orders; administrators can view customers' orders. Orders retain the item names and prices recorded at checkout.
- **Consistent errors:** Expected application errors are translated into HTTP responses by a central handler, with a human-readable `detail` and a machine-readable `code`.

## Milestone 3 — Release and Order Workflow

Milestone 3 packages the app for the TA and adds order handling after checkout:

- **Docker release:** `backend` and `frontend` (nginx) images, a compose file, and export and dry-run scripts. See [Run with Docker](#run-with-docker).
- **Order status:** Restaurant owners accept, prepare and mark orders ready for pickup (`PATCH /orders/{order_id}/status`). Customers, owners and admins can cancel an order while it is `placed` or `accepted` (`POST /orders/{order_id}/cancel`).
- **Order history:** Each order keeps a `status_history` with the status, time and user ID of every change. Orders also store the customer's name and phone from checkout.
- **Drivers:** A `driver` role and two demo driver accounts exist. The delivery workflow is **not built yet**, so drivers can only sign in and out. See [Known limitations](#known-limitations).
- **Roles and data:** [`docs/roles-and-data.md`](docs/roles-and-data.md) gives the role matrix, sign-in rules, snapshot rules, and the write order of each workflow.

## Requirements

- Python 3.13 or newer
- Git

## Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/QuinnHandy/cosc310-food-delivery.git
   cd cosc310-food-delivery
   ```

2. Create and activate a virtual environment:

   **macOS / Linux**

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

   **Windows (PowerShell)**

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

3. Install the dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

## Running the Application

With the virtual environment activated, start the server:

```bash
uvicorn app.main:app --reload
```

The application is available at `http://127.0.0.1:8000`.

| URL | Purpose |
|---|---|
| [`/`](http://127.0.0.1:8000/) | Customer page: browse/search restaurants, view menus, and use the cart |
| [`/account`](http://127.0.0.1:8000/account) | Sign in, register, and manage a customer profile and delivery address |
| [`/orders`](http://127.0.0.1:8000/orders) | View a customer's order history |
| [`/owner`](http://127.0.0.1:8000/owner) | Restaurant management page (requires an owner or administrator account for changes) |
| [`/restaurant-orders`](http://127.0.0.1:8000/restaurant-orders) | Restaurant owner or admin: filter a restaurant's orders, accept/prepare/mark ready, cancel, create a delivery and assign a driver |
| [`/driver`](http://127.0.0.1:8000/driver) | Driver: assigned deliveries with the address, marked picked up and delivered |
| [`/admin`](http://127.0.0.1:8000/admin) | Admin: reports on order counts by status, revenue by restaurant and top items |
| [`/docs`](http://127.0.0.1:8000/docs) | Interactive Swagger/OpenAPI documentation and API testing |
| [`/openapi.json`](http://127.0.0.1:8000/openapi.json) | Generated OpenAPI specification |

The frontend includes sign-in and sign-out controls. Access permissions are checked by the backend, not by the web pages.

## Run with Docker

The app runs as two containers: `backend` (FastAPI) and `frontend` (nginx, which serves the pages and forwards API calls to the backend).

**Team: export and dry-run a release.** The images are pinned to `linux/amd64`, so they also run on Intel/AMD machines.

```bash
scripts/export-images.sh m3-release      # builds from a clean checkout of the tag -> release/*.tar + MANIFEST.txt
scripts/dry-run-release.sh release       # the TA's steps from the .tar files, then ~30 checks across every role
```

`export-images.sh` takes any tag, branch or SHA (e.g. `HEAD` before tagging). It never includes uncommitted changes, and `release/MANIFEST.txt` records the commit and the SHA-256 of each file for the Canvas PDF. `dry-run-release.sh` deletes the local `m3` images first, so only the `.tar` files can provide them. It then runs `docker load` and `docker compose up` in an empty folder on ports 18080/18000. It signs in as the customer, both owners, the admin and the deactivated customer, places an order, changes a menu, checks permissions, restarts to confirm data survives, and cleans up. The driver role is not checked yet because no driver workflow exists. Add `--keep` to leave it running. The script runs 32 checks and prints `DRY RUN PASSED` on success. CI runs both scripts on every push (`docker-dry-run` job).

To build without exporting: `docker compose -f docker-compose.yml -f docker-compose.build.yml build`.

**TA: load and start** (no build or Python install needed). Download `backend-m3.tar`, `frontend-m3.tar` and `docker-compose.yml` from the `m3-release` GitHub Release into one folder, then run these commands in that folder:

```bash
docker load -i backend-m3.tar
docker load -i frontend-m3.tar
docker compose up -d
```

Open [http://localhost:8080](http://localhost:8080). The API docs are at [http://localhost:8000/docs](http://localhost:8000/docs).

- **Change ports:** set `FRONTEND_PORT` or `BACKEND_PORT`, e.g. `FRONTEND_PORT=9090 docker compose up -d`.
- **Data:** orders, carts and sign-ins are kept in the `app-data` volume, so they survive `docker compose down` / `up`.
- **Reset to the demo data:** `docker compose down -v`, then `docker compose up -d`.

All release files, plus deploy, access and demo-scenario instructions for the TA, are in [`docs/milestone3/`](docs/milestone3/README.md). After changing a Dockerfile, compose file, `requirements.txt`, the nginx template or `demo-data/`, run `python scripts/sync_milestone3.py` to refresh the copies there. CI checks they match.

## Demo Accounts and Authentication

The seeded users share the **demo-only** password `Password123!`. The same accounts are in `data/` (local runs and tests) and `demo-data/` (baked into the Docker image).

| Email | Role | Notes |
|---|---|---|
| `admin@foodapp.test` | `admin` | May manage restaurants and view customer accounts and orders |
| `owner1@foodapp.test` | `restaurant_owner` | Owns Golden Dragon (restaurant 1) |
| `owner2@foodapp.test` | `restaurant_owner` | Owns Spice Garden (restaurant 2) |
| `alice@foodapp.test` | `customer` | Active customer with a delivery address |
| `bob@foodapp.test` | `customer` | Active customer with a delivery address |
| `carol@foodapp.test` | `customer` | Deactivated account; useful for testing rejected access |
| `driver1@foodapp.test` | `driver` | Active delivery driver |
| `driver2@foodapp.test` | `driver` | Active delivery driver |

### Demo data in the Docker image

`demo-data/` is what the containers start with (and what `docker compose down -v` resets to). On top of the accounts above it has:

- **Restaurants and menus:** five restaurants with three items each. Golden Dragon's *Beef Chow Mein* is already unavailable; any other item can be marked unavailable or repriced by its owner or the admin.
- **Orders 1–13 in every status**, so order lists and reports are never empty:

| Status | Orders | Useful for |
|---|---|---|
| `placed` | 12 (Golden Dragon), 13 (Spice Garden) | Owner accepts, or customer/owner cancels |
| `accepted` | 11 (Golden Dragon) | Owner moves to `preparing`, or cancels |
| `preparing` | 10 (Spice Garden) | Owner moves to `ready_for_pickup` |
| `ready_for_pickup` | 9 (Spice Garden) | Owner creates a delivery and assigns a driver, who picks it up (`out_for_delivery`) |
| `out_for_delivery` | 8 (Golden Dragon, with driver2) | The driver marks it delivered |
| `delivered` | 1, 2, 3, 4, 7 | History and reports. Order 1 keeps the $13.75 paid for *Beef Chow Mein*, though the menu now says $14.25. Order 3 belongs to deactivated Carol |
| `cancelled` | 5 (by Alice while placed), 6 (by owner1 after accepting) | Cancelled orders in history and reports |

Each order stores the customer's name and phone from checkout. Every `status_history` follows the transition rules in `app/services/order_service.py`, with pickup and delivery done by `driver1` or `driver2`. Each of orders 1–4, 7 and 8 has a matching record in `deliveries.json` (driver1: 1, 3, 7; driver2: 2, 4, and 8 still `picked_up`), so the driver page shows that history. `tests/test_demo_data.py` checks this and the rest of `demo-data/`.

You can sign in through the `/account` page or use the API:

1. Open `/docs` and expand **POST `/auth/login`**.
2. Select **Try it out** and enter an email and the demo password.
3. Execute the request and copy the returned `token`.
4. Select **Authorize** at the top of `/docs` and paste the token **without** `Bearer`.
5. Swagger UI then sends the `Authorization: Bearer <token>` header for protected requests.

Example request:

```json
{"email": "alice@foodapp.test", "password": "Password123!"}
```

Successful sign-in returns a JSON object containing `token`, `user_id`, `role`, and `restaurant_id` (the restaurant an owner manages; `null` for other roles). `POST /auth/logout` invalidates that token. Sessions are stored in `data/sessions.json`, so they persist across server restarts unless invalidated. A deactivated account cannot sign in or use an existing token for protected endpoints.

### Demo walkthrough

These steps assume a fresh start (`docker compose down -v`, or an empty `data/orders.json`), so the first order is order `1`. Every step can be done on the web pages; the matching API calls are given for `/docs`.

1. **Customer places an order.** Sign in as `alice@foodapp.test` on `/account`. On `/`, add Kung Pao Chicken (Golden Dragon) to the cart and check out. The order appears on `/orders` as `placed`.
2. **Owner accepts and prepares it.** Sign in as `owner1@foodapp.test` and open `/restaurant-orders`. Click **Accept**, **Start preparing**, then **Mark ready for pickup** (`PATCH /orders/1/status` with `accepted`, `preparing`, `ready_for_pickup`). Each step adds one `status_history` entry.
3. **Rules in action.** On a `placed` order, `{"status": "preparing"}` returns 409 and names both statuses. Signing in as `owner2@foodapp.test` (a different restaurant) returns 403. Signing in as Alice and calling the same route returns 403.
4. **Customer cancels.** On `/orders`, Alice opens a `placed` or `accepted` order and clicks **Cancel order** (`POST /orders/{order_id}/cancel`). The button is not shown once the order is preparing, and the API returns 409 if it is called anyway.
5. **Admin sees everything.** `admin@foodapp.test` can view any order and change it, and can deactivate customers. Deactivating an already-deactivated customer returns 409.
6. **Deactivated account.** `carol@foodapp.test` cannot sign in and gets 403.
7. **Delivery.** On a `ready_for_pickup` order, owner1 clicks **Create delivery**, enters driver ID `7` and clicks **Assign driver**. `driver1@foodapp.test` opens `/driver` and clicks **Picked up**, then **Delivered**; the order moves to `out_for_delivery`, then `delivered`, and Alice sees the delivery status and driver on `/orders`.
8. **Reports.** `admin@foodapp.test` opens `/admin` to see order counts by status, revenue by restaurant and the top items.

## API Endpoints

The application has **37 API operations**. For full request models, response bodies, parameter descriptions, and status codes, see [the API contract](docs/api-contract.md) and the live [`/docs`](http://127.0.0.1:8000/docs) page.

**Access key:** Public = no token required; Customer = signed-in active customer; Owner/admin = a restaurant owner with permission for that restaurant, or an administrator; Admin = administrator only.

### Health, Restaurants, and Menus

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| GET | `/health` | Public | 200 | Health check (`{"status":"ok"}`) |
| GET | `/restaurants` | Public | 200 | List/search restaurants; optional `name` and `cuisine` filters |
| GET | `/restaurants/{restaurant_id}` | Public | 200 | View restaurant details |
| POST | `/restaurants` | Owner or admin | 201 | Create a restaurant |
| PATCH | `/restaurants/{restaurant_id}` | Owner/admin | 200 | Update a restaurant's name or cuisine |
| GET | `/restaurants/{restaurant_id}/menu` | Public | 200 | View active menu items, including items marked unavailable |
| POST | `/restaurants/{restaurant_id}/menu` | Owner/admin | 201 | Add a menu item |
| PATCH | `/restaurants/{restaurant_id}/menu/items/{item_id}` | Owner/admin | 200 | Edit an item's details, price, or availability |
| DELETE | `/restaurants/{restaurant_id}/menu/items/{item_id}` | Owner/admin | 204 | Deactivate a menu item (soft delete) |

Restaurant search examples: `/restaurants?name=piz`, `/restaurants?cuisine=italian`, and `/restaurants?name=piz&cuisine=italian`. Name matching is partial and case-insensitive; cuisine matching is exact and case-insensitive. Filters are combined when both are supplied.

**Note:** An owner can modify only their assigned restaurant. `POST /restaurants` accepts either a restaurant-owner or administrator token.

### Authentication and Customers

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| POST | `/auth/login` | Public | 200 | Sign in and receive a bearer token |
| POST | `/auth/logout` | Valid bearer token | 200 | Sign out and invalidate the token |
| POST | `/customers` | Public | 201 | Register a new customer |
| GET | `/customers/me` | Customer | 200 | View own profile |
| PATCH | `/customers/me` | Customer | 200 | Update name, phone, or delivery address |
| POST | `/customers/me/deactivate` | Customer | 200 | Deactivate own account |
| GET | `/customers/{customer_id}` | Admin | 200 | View a customer's profile |
| POST | `/customers/{customer_id}/deactivate` | Admin | 200 | Deactivate a customer |

Registration requires a name, unique email, and password of at least eight characters. A customer can change `name`, `phone`, and `delivery_address` through `PATCH /customers/me`; other profile fields cannot be changed through that endpoint.

### Cart and Checkout

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| GET | `/cart` | Customer | 200 | Get or create the active cart |
| POST | `/cart/items` | Customer | 200 | Add a menu item, or increase its quantity |
| PATCH | `/cart/items/{menu_item_id}` | Customer | 200 | Set a cart item's quantity |
| DELETE | `/cart/items/{menu_item_id}` | Customer | 200 | Remove a cart item |
| DELETE | `/cart/items` | Customer | 200 | Clear the cart |
| POST | `/checkout` | Customer | 201 | Validate the cart and place an order |

Example: add two units of menu item 1 to your cart using `POST /cart/items`:

```json
{"menu_item_id": 1, "quantity": 2}
```

Checkout takes **no request body**: the server uses the signed-in customer, saved cart, saved delivery address, and current menu prices.

### Orders

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| GET | `/customers/me/orders` | Customer | 200 | View own orders, newest first |
| GET | `/customers/{customer_id}/orders` | Admin | 200 | View a customer's orders, newest first |
| GET | `/orders/{order_id}` | Customer (own order) or admin | 200 | View one order and its checkout-time snapshot |
| PATCH | `/orders/{order_id}/status` | Owner (own restaurant) or admin | 200 | Move an order to `accepted`, `preparing` or `ready_for_pickup` |
| POST | `/orders/{order_id}/cancel` | Customer (own order), owner (own restaurant) or admin | 200 | Cancel an order while it is `placed` or `accepted` |

An account without orders receives `200` and an empty list (`[]`) when listing its orders. Customers cannot view other customers' orders.

### Deliveries

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| POST | `/orders/{order_id}/delivery` | Owner (own restaurant) or admin | 201 | Create a delivery for a `ready_for_pickup` order |
| GET | `/orders/{order_id}/delivery` | Order's customer, owner, assigned driver or admin | 200 | View the order's delivery |
| GET | `/deliveries/me` | Driver | 200 | List the deliveries assigned to me, newest first |
| GET | `/deliveries/{delivery_id}` | Order's customer, owner, assigned driver or admin | 200 | View one delivery |
| PATCH | `/deliveries/{delivery_id}/driver` | Owner (own restaurant) or admin | 200 | Assign or reassign an active driver |
| PATCH | `/deliveries/{delivery_id}/status` | Assigned driver or admin | 200 | Mark the delivery `picked_up` or `delivered` |

Delivery flow: the owner marks the order `ready_for_pickup`, creates its delivery and assigns a driver (`driver1@foodapp.test` or `driver2@foodapp.test`). The driver sends `{"status": "picked_up"}`, which moves the order to `out_for_delivery`, then `{"status": "delivered"}`, which moves the order to `delivered`. Both order changes go through the same transition rules as `PATCH /orders/{order_id}/status`.

### Reports

| Method | Path | Access | Success | Purpose |
|---|---|---|---|---|
| GET | `/reports/order-status-counts` | Admin | 200 | Count the orders in each status; every status is listed, with `0` when no order has it |
| GET | `/reports/revenue-by-restaurant` | Admin | 200 | Delivered order count and revenue (sum of subtotals) per restaurant, highest revenue first; `[]` when no order is delivered |
| GET | `/reports/top-items?limit=N` | Admin | 200 | Most-ordered menu items by total quantity from non-cancelled orders; `limit` 1 to 100, default 10; `[]` when there are no orders |

## Business Rules and Where They Are Enforced

- **HTTP requests and permissions:** `app/api/routes/` defines the routes. `app/api/dependencies.py` authenticates bearer tokens through `get_current_user` and enforces roles using `require_role` and `require_restaurant_access`.
- **Customer eligibility:** `CustomerService.require_active_customer` in `app/services/customer_service.py` checks that the current account is an active customer, including when an account was deactivated after a session was created.
- **Menu eligibility:** `MenuService.get_orderable_item` in `app/services/menu_service.py` checks that an item still exists, is active, and is available. Both cart and checkout use the shared menu rules.
- **Cart rules:** `app/services/cart_service.py` allows items from only one restaurant per cart and quantities of 1–20 per item. The stored cart contains item IDs and quantities, not fixed prices.
- **Pricing:** `app/services/pricing.py` calculates line totals, subtotals, and the delivery fee using `Decimal`. The default fee is **$4.99** for a nonempty cart, configured in `app/core/config.py`.
- **Checkout:** `app/services/checkout_service.py` requires a delivery address, rechecks every item's availability and current price, and creates the order only after validation passes. Unavailable or deactivated items prevent checkout; the cart is preserved when validation fails. If saving the order fails the customer gets the standard `500` error body and keeps their cart; if the order is saved but the cart cannot be closed, the response is still `201` with an `X-Cart-Warning: not-closed` header (#164).
- **Deliveries:** `app/services/delivery_service.py` holds the delivery rules (#153–#157). It saves the delivery first and then moves the order through `OrderService.change_status`; if the order cannot be saved, it puts the delivery back. A driver may only change an order whose delivery is assigned to them.
- **Orders:** Placed orders store item names, quantities, prices, delivery address, and totals as a historical snapshot. Later restaurant or menu edits do not change them.
- **Persistence:** `app/repositories/` loads and saves the JSON records. Services use repositories rather than accessing JSON files directly.

### Error Handling

The central handler in `app/main.py` converts expected `DomainError` subclasses from `app/core/errors.py` into consistent responses, for example:

```json
{"detail": "Kung Pao Chicken is not available to order right now", "code": "conflict"}
```

| Status | `code` | Meaning |
|---|---|---|
| 401 | `unauthorized` | Missing/invalid authentication or incorrect sign-in credentials |
| 403 | `forbidden` | Deactivated account or insufficient permission |
| 404 | `not_found` | Requested restaurant, menu item, customer, order, or cart item not found |
| 409 | `conflict` | Conflicting state, such as unavailable items or an empty cart at checkout, or an order status change that is not allowed from the current status |
| 422 | `business_rule` | Domain/business-rule violation, such as a missing delivery address |
| 500 | `data_access_error` | Storage error; internal details are not exposed |

**Validation exception:** FastAPI/Pydantic request validation errors also use HTTP **422**, but may return the framework's standard `detail` array instead of a domain-error `code`. Responses with status 401 include the `WWW-Authenticate: Bearer` header.

## Data Storage

By default, the application stores data in the `data/` directory.

| File | Contents |
|---|---|
| `data/restaurants.json` | Restaurants |
| `data/menus.json` | Menu items, current prices, availability, and activation state |
| `data/users.json` | Accounts, roles, customer details, and password hashes |
| `data/sessions.json` | Bearer-token sessions (created at runtime; Git-ignored) |
| `data/carts.json` | Customer carts (created at runtime; Git-ignored) |
| `data/orders.json` | Orders, their checkout-time snapshots, and their status history |
| `data/deliveries.json` | Delivery records. The model and repository exist, but the app does not read or write this file yet |

- Passwords are saved as salted PBKDF2-SHA256 hashes, not plaintext.
- Saved changes can survive restarting the server. JSON repositories use temporary-file replacement for writes to avoid partially written files. All JSON repository read-modify-write operations are serialized using per-file locks within one server process.
- Record IDs are server-assigned and stable.
- Set `APP_DATA_DIR` before starting the app to use a different data directory. For example, on macOS/Linux: `APP_DATA_DIR=/path/to/data uvicorn app.main:app --reload`.
- API operations can change files under `data/`. To discard **uncommitted modifications to tracked sample files**, use `git restore -- data/`. This is destructive to local tracked changes and does not remove runtime-generated, Git-ignored files.

## Known limitations

- **No delivery workflow yet.** Drivers can sign in but cannot see, take or deliver orders (#153–#157 are not built). No order can reach `out_for_delivery` or `delivered` through the API.
- **Reports are not built** (#159–#161).
- **Checkout is not atomic across files.** The order is saved before the cart is closed, so a failure between the two can leave an active cart and a duplicate order is possible on retry. See [`docs/roles-and-data.md`](docs/roles-and-data.md#order-of-writes-in-multi-step-workflows).
- **Locking is process-local.** JSON repository read-modify-write operations are serialized using per-file re-entrant locks (#166). These locks are shared between repository instances within one server process, but not between separate processes or containers. Multi-file workflows do not provide database-style atomic transactions.
- **Sessions never expire.** Tokens are stored unhashed in `data/sessions.json` until logout or deactivation.
- **An owner cannot edit a restaurant they created.** Creating a restaurant does not link it to the creator, so only an admin can change it afterwards.
- **No order-status or cancel buttons on the web pages.** Use `/docs` or another API client.
- **No payment step.** Orders record a total, but nothing is charged.
- **Demo passwords are public.** All seeded accounts share `Password123!`. Do not use the demo data for real accounts.

## Running Tests

The dependencies in `requirements.txt` include pytest and the HTTP test client tools.

Run the full suite:

```bash
python -m pytest -q
```

Run one test file:

```bash
python -m pytest tests/test_openapi.py -v
```

Check the patch for whitespace errors before committing:

```bash
git diff --check
```

Tests exercise the API, services, repositories, permissions, validation, pricing, checkout, order history, order status changes, concurrent writes, and multi-subsystem workflows. The release scripts in `scripts/` need Docker and are not part of `pytest`. Data-writing tests use temporary files and test fixtures (including `tests/app_data_helpers.py`) so they do not alter the committed seed data. `tests/test_openapi.py` checks the documented API operations and OpenAPI response/parameter metadata.

## Repository Structure

```text
app/
  api/routes/       # HTTP endpoints
  api/dependencies.py
  core/             # Configuration, domain errors, and security helpers
  repositories/     # JSON-file data access
  schemas/          # Request and response models
  services/         # Authentication and business rules
  static/           # Web frontend
  main.py           # FastAPI application and centralized error handler
data/               # Seed and runtime JSON data
docker/              # nginx config template for the frontend image
docs/               # API contract, roles and data rules, decision receipts, provenance
scripts/            # Release export and dry-run scripts
scrum/              # Team agreement and sprint notes
tests/              # Unit, API, OpenAPI, and integration tests
Dockerfile.backend, Dockerfile.frontend, docker-compose*.yml  # Container images and compose files
.github/workflows/  # GitHub Actions CI
```

## Continuous Integration

GitHub Actions runs three jobs on pushes and pull requests: `pytests` (the Python test suite, Python 3.13, dependencies from `requirements.txt`), `docker-build` (builds both images), and `docker-dry-run` (exports the images and runs the release dry run). See [`.github/workflows/tests.yml`](.github/workflows/tests.yml). PRs should pass CI and receive a teammate review before merging.

## Project Documentation

- [API contract](docs/api-contract.md) — Request/response models and status codes for Milestones 1 to 3, with planned deliveries and reports marked as not built.
- [Roles and data rules](docs/roles-and-data.md) — Role matrix, sign-in and tokens, snapshot rules, write order, and persistence limits.
- [Role matrix](docs/role-matrix.md) — Which role may call each endpoint; checked against the code by `tests/test_role_matrix.py`.
- [Decision receipt](docs/decision-receipt.md) — Engineering decisions and milestone evidence.
- [Provenance](docs/PROVENANCE.md) — Record of externally assisted work.
- [Sprint documents](scrum/) — Team process and sprint notes (M1, M2, M3).
