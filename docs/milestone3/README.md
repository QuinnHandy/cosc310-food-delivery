# Milestone 3 Release: Team 11 Food Delivery

This folder holds every file for the `m3-release` Docker release: how to deploy and access the app, the demo accounts and data, and a walkthrough of each demo scenario.

| File | What it is |
|---|---|
| [`docker-compose.yml`](docker-compose.yml) | **The only file needed to run the app.** Starts both containers from the loaded images |
| [`Dockerfile.backend`](Dockerfile.backend) | Backend image: FastAPI on uvicorn, with `demo-data/` baked in |
| [`Dockerfile.frontend`](Dockerfile.frontend) | Frontend image: nginx serves the pages and forwards API calls to the backend |
| [`docker-compose.build.yml`](docker-compose.build.yml) | Team only: builds the images (`linux/amd64`) |
| [`config/nginx.conf.template`](config/nginx.conf.template) | nginx config for the frontend; `${BACKEND_URL}` is filled in at start-up |
| [`config/requirements.txt`](config/requirements.txt) | Python packages installed in the backend image |
| [`demo-data/`](demo-data/) | The JSON data each fresh backend container starts with |

> These are copies of the files at the repository root, which the build uses. The Dockerfiles and the build file only work from the repository root, because they copy `app/`. After changing a root file, run `python scripts/sync_milestone3.py`. CI fails if a copy here no longer matches its source.

## 1. Deploy

**You need:** Docker Desktop (or Docker Engine with the Compose plugin). No Python, build step or internet access is needed once the images are downloaded.

1. From the `m3-release` GitHub Release, download `backend-m3.tar`, `frontend-m3.tar` and `docker-compose.yml` into one folder.
2. In that folder, run:

   ```bash
   docker load -i backend-m3.tar
   docker load -i frontend-m3.tar
   docker compose up -d
   ```

3. Wait until `docker compose ps` shows the backend as `healthy` (about 10 seconds). The frontend starts only once the backend is healthy.

| To... | Run |
|---|---|
| Use other ports (if 8080 or 8000 is taken) | `FRONTEND_PORT=9090 BACKEND_PORT=9000 docker compose up -d` |
| Stop, keeping any changes made during the demo | `docker compose down` |
| Reset to the original demo data | `docker compose down -v` then `docker compose up -d` |
| See logs | `docker compose logs -f` |

The images are built for `linux/amd64`. Docker Desktop on Apple Silicon runs them through emulation without any setup.

## 2. Access

| URL | What it is |
|---|---|
| <http://localhost:8080> | Customer page: browse and search restaurants, view menus, use the cart and check out |
| <http://localhost:8080/account> | Sign in and out, register, manage a profile |
| <http://localhost:8080/orders> | Order history |
| <http://localhost:8080/owner> | Restaurant and menu management (owner or admin) |
| <http://localhost:8080/restaurant-orders> | A restaurant's orders: status filter, next status, cancel, create a delivery and assign a driver (owner or admin) |
| <http://localhost:8080/driver> | A driver's deliveries, marked picked up and delivered |
| <http://localhost:8080/admin> | Admin reports: orders by status, revenue by restaurant, top items |
| <http://localhost:8000/docs> | Swagger UI for every API endpoint; use **Authorize** with a token from `POST /auth/login` |

### Demo accounts

Every account uses the password **`Password123!`** (demo only).

| Email | Role | Notes |
|---|---|---|
| `admin@foodapp.test` | admin | Manages any restaurant; views any customer and their orders |
| `owner1@foodapp.test` | restaurant owner | Owns Golden Dragon (restaurant 1) |
| `owner2@foodapp.test` | restaurant owner | Owns Spice Garden (restaurant 2) |
| `alice@foodapp.test` | customer | Active, with a delivery address and past orders |
| `bob@foodapp.test` | customer | Active, with a delivery address and past orders |
| `carol@foodapp.test` | customer | **Deactivated**, so sign-in is refused |
| `driver1@foodapp.test` | driver | Delivery driver; made the pickups and deliveries in the order history |
| `driver2@foodapp.test` | driver | Delivery driver; has order 8 out for delivery |

### Demo data

- Five restaurants, three menu items each. Golden Dragon's *Beef Chow Mein* is already unavailable.
- Orders 1–13 cover every status:

| Status | Orders |
|---|---|
| `placed` | 12 (Golden Dragon), 13 (Spice Garden) |
| `accepted` | 11 (Golden Dragon) |
| `preparing` | 10 (Spice Garden) |
| `ready_for_pickup` | 9 (Spice Garden) |
| `out_for_delivery` | 8 (Golden Dragon, with driver2) |
| `delivered` | 1, 2, 3, 4, 7 |
| `cancelled` | 5 (by the customer), 6 (by the owner) |

## 3. Demo scenarios

Each scenario starts from fresh data. Run `docker compose down -v && docker compose up -d` to reset.

**A. Browse and order (customer)**
1. Open <http://localhost:8080>, search for "Spice" or filter by cuisine, and open Spice Garden's menu.
2. Sign in as `alice@foodapp.test` at `/account`, add *Butter Chicken* ×2 and *Garlic Naan* to the cart, and change a quantity.
3. Check out. The order appears at the top of `/orders` as `placed`, with the total including the $4.99 delivery fee.

**B. Orders keep the price paid (customer, owner)**
1. As `alice@foodapp.test`, open order 1 in `/orders`: *Beef Chow Mein* shows **$13.75**.
2. Golden Dragon's menu now lists it at $14.25, and it is unavailable. The order keeps what was paid.
3. To show it live, change a price as in scenario C. Orders already placed keep the old price, while carts and new checkouts use the new one.

**C. Manage a restaurant and its menu (restaurant owner)**
1. Sign in as `owner1@foodapp.test` and open `/owner` to rename Golden Dragon or change its cuisine. Menu items are managed in Swagger (steps 2–3).
2. In Swagger (<http://localhost:8000/docs>), call `POST /auth/login` as owner1, copy the `token`, and click **Authorize**.
3. On restaurant 1: `POST /restaurants/1/menu` adds an item. `PATCH /restaurants/1/menu/items/1` with `{"price": 16.25}` changes *Kung Pao Chicken*'s price. `PATCH /restaurants/1/menu/items/2` with `{"is_available": false}` makes *Vegetable Spring Rolls* unavailable.
4. As a customer, the unavailable item can no longer be added to a cart or checked out.
5. Owner1 cannot change Spice Garden: `PATCH /restaurants/2/menu/items/4` returns `403`.

**D. Restaurant orders (owner, admin)**
1. As `owner1@foodapp.test`, call `GET /restaurants/1/orders` in Swagger. Only Golden Dragon's orders are returned, newest first. Add `?status=placed` to filter by status.
2. `GET /restaurants/2/orders` as owner1 returns `403`. As `admin@foodapp.test`, any restaurant works.

**E. Accounts and access control**
1. Register a new customer at `/account`, then update the delivery address.
2. Sign in as `carol@foodapp.test`: refused, because the account is deactivated. Sign in as `driver1@foodapp.test`: allowed, but customer pages such as `GET /customers/me/orders` return `403`.
3. As `admin@foodapp.test`, view customer 4 and their orders (`GET /customers/4`, `GET /customers/4/orders`).
4. As `alice@foodapp.test`, `GET /orders/2` (Bob's order) returns `403`.

**F. Order status updates (restaurant owner)**
1. Sign in as `owner1@foodapp.test` and open `/restaurant-orders`. Only Golden Dragon is offered, and its orders are listed newest first. Pick **Placed** in the status filter to see only order 12.
2. Order 12 offers **Accept** and **Cancel order**; order 11 (`accepted`) offers **Start preparing**. Each order only ever offers its next step.
3. Click **Accept** on order 12, then **Start preparing**, then **Mark ready for pickup**. The status and its history update each time.
4. In Swagger, `PATCH /orders/12/status` with `{"status": "accepted"}` now returns `409`, naming both statuses. As owner2, the same call returns `403`.

**G. Cancelling (customer, owner)**
1. Sign in as `alice@foodapp.test`, open `/orders` and click order 13 (`placed`). Click **Cancel order**: it becomes `cancelled` and the button goes away.
2. Sign in as `bob@foodapp.test` and open order 10 (`preparing`): there is no Cancel button. In Swagger, `POST /orders/10/cancel` as Bob returns `409`.
3. As owner1 on `/restaurant-orders`, **Cancel order** on order 11 (`accepted`) also works.

**H. Delivery (owner, driver, customer)**
1. Sign in as `owner2@foodapp.test`, open `/restaurant-orders` and find order 9 (`ready_for_pickup`). Click **Create delivery**, enter driver ID `7` (driver1) and click **Assign driver**. Driver ID `4` (a customer) is refused with `422`.
2. Sign in as `driver1@foodapp.test` and open `/driver`. Order 9 is listed with its delivery address, next to driver1's finished deliveries. Click **Picked up**, then **Delivered**.
3. Sign in as `alice@foodapp.test`: on `/orders`, order 9 is `delivered`, with its delivery status and driver.
4. Sign in as `driver2@foodapp.test`: order 8 is already picked up and offers **Delivered**.

**I. Reports (admin)**
1. Sign in as `admin@foodapp.test` and open `/admin`: orders by status, revenue by restaurant (delivered orders only, without the delivery fee) and the top items.
2. Signed in as any other role, the page says reports are for admins only, and `GET /reports/order-status-counts` returns `403`.

**J. Complete end-to-end fulfillment**

1. Sign in as Alice, add Butter Chicken to the cart and check out. Record the new order ID.
2. Sign in as owner2 and open `/restaurant-orders`. Accept the new order, start preparing it and mark it ready for pickup.
3. Create a delivery and assign driver ID 7.
4. Sign in as driver1, open `/driver`, mark the delivery picked up and then delivered.
5. Sign in as Alice and verify that the order and delivery both show `delivered`.
6. Sign in as admin and open `/admin`. Verify that the completed order contributes to the delivered order count and restaurant revenue.

**K. Checkout revalidation and historical addresses**

1. As Alice, add Vegetable Spring Rolls to the cart.
2. As owner1, use the menu update endpoint to make the item unavailable before Alice checks out.
3. As Alice, attempt checkout. Verify the error is displayed, the cart remains intact and no new order appears.
4. Remove the unavailable item and add Kung Pao Chicken.
5. As owner1, change its price before checkout.
6. As Alice, check out and verify that the new order uses the updated price.
7. Update Alice's delivery address in `/account`, then place another order.
8. Verify that the new order uses the updated address while the previous order retains its original address and prices.

## 4. Release details

| | |
|---|---|
| Repository | <https://github.com/QuinnHandy/cosc310-food-delivery> |
| Project board | <https://github.com/users/QuinnHandy/projects/2> |
| Tag | `m3-release` |
| Images | `cosc310-food-backend:m3`, `cosc310-food-frontend:m3` (in the `m3-release` GitHub Release) |
