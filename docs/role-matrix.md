# Role matrix

Which role may call each endpoint (#168). This table is checked against the code by `tests/test_role_matrix.py`, so it cannot drift: the test fails if an endpoint exists in the code but not here, if a row here is not in the code, if an endpoint that needs a token is marked public (or the other way round), or if any role gets a different answer from the one shown.

When you add or change an endpoint, add or edit its row here in the same PR.

## How to read it

| Mark | Meaning |
|---|---|
| Yes | The role may call it. |
| Own | The role may call it only for its own data: an owner for their own restaurant, a customer for their own orders, a driver for deliveries assigned to them. Anyone else with that role gets 403. |
| No | The role gets **403**. |

- **No token** is what a caller without a valid bearer token gets: `Yes` means the endpoint is public, `No` means **401**.
- A deactivated account gets 403 on every endpoint that needs a role, whatever its role.
- A `driver` only uses the delivery endpoints (#153 to #157): their own list, the deliveries assigned to them, and marking those picked up or delivered. A driver never calls the order endpoints directly; the delivery endpoints move the order through the same transition rules.
- The four browser pages (`/`, `/owner`, `/account`, `/orders`) only serve static HTML, are hidden from `/docs`, and are not API endpoints. The data they show always comes from the endpoints below, which check the role.

## Matrix

| Method | Endpoint | No token | Admin | Owner | Customer | Driver |
|---|---|---|---|---|---|---|
| GET | `/health` | Yes | Yes | Yes | Yes | Yes |
| GET | `/restaurants` | Yes | Yes | Yes | Yes | Yes |
| GET | `/restaurants/{restaurant_id}` | Yes | Yes | Yes | Yes | Yes |
| GET | `/restaurants/{restaurant_id}/menu` | Yes | Yes | Yes | Yes | Yes |
| POST | `/auth/login` | Yes | Yes | Yes | Yes | Yes |
| POST | `/customers` | Yes | Yes | Yes | Yes | Yes |
| POST | `/auth/logout` | No | Yes | Yes | Yes | Yes |
| POST | `/restaurants` | No | Yes | Yes | No | No |
| PATCH | `/restaurants/{restaurant_id}` | No | Yes | Own | No | No |
| POST | `/restaurants/{restaurant_id}/menu` | No | Yes | Own | No | No |
| PATCH | `/restaurants/{restaurant_id}/menu/items/{item_id}` | No | Yes | Own | No | No |
| DELETE | `/restaurants/{restaurant_id}/menu/items/{item_id}` | No | Yes | Own | No | No |
| GET | `/restaurants/{restaurant_id}/orders` | No | Yes | Own | No | No |
| GET | `/customers/me` | No | No | No | Yes | No |
| PATCH | `/customers/me` | No | No | No | Yes | No |
| POST | `/customers/me/deactivate` | No | No | No | Yes | No |
| GET | `/customers/{customer_id}` | No | Yes | No | No | No |
| POST | `/customers/{customer_id}/deactivate` | No | Yes | No | No | No |
| GET | `/cart` | No | No | No | Yes | No |
| POST | `/cart/items` | No | No | No | Yes | No |
| PATCH | `/cart/items/{menu_item_id}` | No | No | No | Yes | No |
| DELETE | `/cart/items/{menu_item_id}` | No | No | No | Yes | No |
| DELETE | `/cart/items` | No | No | No | Yes | No |
| POST | `/checkout` | No | No | No | Yes | No |
| GET | `/customers/me/orders` | No | No | No | Yes | No |
| GET | `/customers/{customer_id}/orders` | No | Yes | No | No | No |
| GET | `/orders/{order_id}` | No | Yes | Own | Own | No |
| PATCH | `/orders/{order_id}/status` | No | Yes | Own | No | No |
| POST | `/orders/{order_id}/cancel` | No | Yes | Own | Own | No |
| POST | `/orders/{order_id}/delivery` | No | Yes | Own | No | No |
| GET | `/orders/{order_id}/delivery` | No | Yes | Own | Own | Own |
| GET | `/deliveries/me` | No | No | No | No | Yes |
| GET | `/deliveries/{delivery_id}` | No | Yes | Own | Own | Own |
| PATCH | `/deliveries/{delivery_id}/driver` | No | Yes | Own | No | No |
| PATCH | `/deliveries/{delivery_id}/status` | No | Yes | No | No | Own |
| GET | `/reports/order-status-counts` | No | Yes | No | No | No |
| GET | `/reports/revenue-by-restaurant` | No | Yes | No | No | No |
| GET | `/reports/top-items` | No | Yes | No | No | No |

The `Access` column of the [API contract](api-contract.md) uses the same rules in words.
