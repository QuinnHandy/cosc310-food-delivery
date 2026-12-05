// Shared by every page. All calls to the backend live in this one file.
//
// Signing in (account page) saves the token from POST /auth/login, and every request made
// through `request` sends it as `Authorization: Bearer <token>`. The backend decides what each
// user may do; this file only passes the token along and shows the API's error messages.

const TOKEN_KEY = "authToken";
const SESSION_KEY = "authSession"; // {email, role, user_id, restaurant_id}, used to show who is signed in

// localStorage can be blocked (private mode, strict settings). Then the user just looks
// signed out and the API answers 401, which the page reports.
function storageGet(key) {
  try {
    return localStorage.getItem(key);
  } catch (error) {
    return null;
  }
}

function storageSet(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch (error) {
    // nothing to do: see storageGet
  }
}

const Auth = {
  token() {
    return storageGet(TOKEN_KEY);
  },
  // {email, role, user_id, restaurant_id} for the signed-in user, or null.
  session() {
    try {
      return JSON.parse(storageGet(SESSION_KEY)) || null;
    } catch (error) {
      return null;
    }
  },
  save(login, email) {
    storageSet(TOKEN_KEY, login.token);
    storageSet(
      SESSION_KEY,
      JSON.stringify({
        email,
        role: login.role,
        user_id: login.user_id,
        restaurant_id: login.restaurant_id ?? null,
      })
    );
  },
  clear() {
    storageSet(TOKEN_KEY, null);
    storageSet(SESSION_KEY, null);
  },
  // Sends the user to the account page, then back to this page after signing in.
  goToSignIn(message) {
    const next = window.location.pathname + window.location.search;
    const params = new URLSearchParams({ next });
    if (message) params.set("message", message);
    window.location.href = `/account?${params}`;
  },
};

function authHeaders() {
  const token = Auth.token();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// Turns an error response from the API into a readable message.
// 401/403/404/409 errors send detail as text; 422 validation errors send it as a list.
async function errorMessage(response, fallback) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((d) => `${d.loc.slice(1).join(".") || "request"}: ${d.msg}`)
        .join("; ");
    }
  } catch (error) {
    // response had no JSON body, use the fallback below
  }
  return fallback;
}

// An error from the API, with its HTTP status so a page can react to specific codes.
class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Sends one request and returns the parsed JSON body (or null for 204).
// options.auth: send the token. A 401 then means the session is gone, so the token is
//   cleared and the user is sent to sign in (unless options.redirectOn401 is false).
// options.fallback: message to show if the API gives no detail.
async function request(method, path, { body, auth = false, redirectOn401 = true, fallback } = {}) {
  const headers = auth ? authHeaders() : {};
  const init = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new ApiError("Could not reach the server. Is it running?", 0);
  }

  if (response.ok) {
    return response.status === 204 ? null : response.json();
  }
  const message = await errorMessage(response, fallback || `Request failed (${response.status})`);
  if (response.status === 401 && auth && redirectOn401) {
    Auth.clear();
    Auth.goToSignIn("Your session has ended. Please sign in again.");
  }
  throw new ApiError(message, response.status);
}

const API = {
  // ---- Restaurants and menus (public) ----
  getRestaurants(filters = {}) {
    const params = new URLSearchParams();
    if (filters.name) params.set("name", filters.name);
    if (filters.cuisine) params.set("cuisine", filters.cuisine);
    const query = params.toString();
    return request("GET", query ? `/restaurants?${query}` : "/restaurants", {
      fallback: "Could not load restaurants",
    });
  },
  getRestaurant(id) {
    return request("GET", `/restaurants/${id}`, {
      fallback: "Could not load restaurant details",
    });
  },
  getMenu(restaurantId) {
    return request("GET", `/restaurants/${restaurantId}/menu`, {
      fallback: "Could not load the menu",
    });
  },

  // ---- Restaurant management (owner or admin) ----
  createRestaurant(data) {
    return request("POST", "/restaurants", {
      body: data,
      auth: true,
      fallback: "Could not create restaurant",
    });
  },
  updateRestaurant(id, data) {
    return request("PATCH", `/restaurants/${id}`, {
      body: data,
      auth: true,
      fallback: "Could not update restaurant",
    });
  },

  // ---- Accounts ----
  // A wrong password is a 401 too, so sign-in shows the message instead of redirecting.
  async login(email, password) {
    const login = await request("POST", "/auth/login", {
      body: { email, password },
      fallback: "Could not sign in",
    });
    Auth.save(login, email.trim().toLowerCase());
    return login;
  },
  async logout() {
    try {
      await request("POST", "/auth/logout", { auth: true, redirectOn401: false });
    } finally {
      Auth.clear(); // signed out locally even if the session had already ended
    }
  },
  register(data) {
    return request("POST", "/customers", { body: data, fallback: "Could not register" });
  },

  // ---- Cart (signed-in customer). Every call returns the whole cart with backend totals. ----
  getCart() {
    return request("GET", "/cart", { auth: true, fallback: "Could not load your cart" });
  },
  addToCart(menuItemId, quantity = 1) {
    return request("POST", "/cart/items", {
      body: { menu_item_id: menuItemId, quantity },
      auth: true,
      fallback: "Could not add the item",
    });
  },
  setCartQuantity(menuItemId, quantity) {
    return request("PATCH", `/cart/items/${menuItemId}`, {
      body: { quantity },
      auth: true,
      fallback: "Could not change the quantity",
    });
  },
  removeFromCart(menuItemId) {
    return request("DELETE", `/cart/items/${menuItemId}`, {
      auth: true,
      fallback: "Could not remove the item",
    });
  },
  clearCart() {
    return request("DELETE", "/cart/items", { auth: true, fallback: "Could not clear the cart" });
  },

  // ---- Checkout and orders (signed-in customer) ----
  checkout() {
    return request("POST", "/checkout", { auth: true, fallback: "Could not place your order" });
  },
  getMyOrders() {
    return request("GET", "/customers/me/orders", { auth: true, fallback: "Could not load your orders" });
  },
  getOrder(orderId) {
    return request("GET", `/orders/${orderId}`, { auth: true, fallback: "Could not load the order" });
  },
  cancelOrder(orderId) {
    return request("POST", `/orders/${orderId}/cancel`, { auth: true, fallback: "Could not cancel the order" });
  },
  // The order's newest delivery. A 404 means the order has no delivery yet.
  getOrderDelivery(orderId) {
    return request("GET", `/orders/${orderId}/delivery`, {
      auth: true,
      fallback: "Could not load the delivery",
    });
  },

  // ---- Restaurant orders and deliveries (owner of the restaurant, or admin) ----
  getRestaurantOrders(restaurantId, status) {
    const query = status ? `?${new URLSearchParams({ status })}` : "";
    return request("GET", `/restaurants/${restaurantId}/orders${query}`, {
      auth: true,
      fallback: "Could not load the restaurant's orders",
    });
  },
  updateOrderStatus(orderId, status) {
    return request("PATCH", `/orders/${orderId}/status`, {
      body: { status },
      auth: true,
      fallback: "Could not change the order status",
    });
  },
  createDelivery(orderId) {
    return request("POST", `/orders/${orderId}/delivery`, {
      auth: true,
      fallback: "Could not create the delivery",
    });
  },
  assignDriver(deliveryId, driverId) {
    return request("PATCH", `/deliveries/${deliveryId}/driver`, {
      body: { driver_id: driverId },
      auth: true,
      fallback: "Could not assign the driver",
    });
  },

  // ---- Deliveries (signed-in driver) ----
  getMyDeliveries() {
    return request("GET", "/deliveries/me", { auth: true, fallback: "Could not load your deliveries" });
  },
  updateDeliveryStatus(deliveryId, status) {
    return request("PATCH", `/deliveries/${deliveryId}/status`, {
      body: { status },
      auth: true,
      fallback: "Could not update the delivery",
    });
  },

  // ---- Reports (admin) ----
  getOrderStatusCounts() {
    return request("GET", "/reports/order-status-counts", {
      auth: true,
      fallback: "Could not load order counts",
    });
  },
  getRevenueByRestaurant() {
    return request("GET", "/reports/revenue-by-restaurant", {
      auth: true,
      fallback: "Could not load revenue by restaurant",
    });
  },
  getTopItems(limit = 10) {
    return request("GET", `/reports/top-items?${new URLSearchParams({ limit })}`, {
      auth: true,
      fallback: "Could not load the top items",
    });
  },

  // ---- Profile (signed-in customer) ----
  getProfile() {
    return request("GET", "/customers/me", { auth: true, fallback: "Could not load your profile" });
  },
  updateProfile(changes) {
    return request("PATCH", "/customers/me", {
      body: changes,
      auth: true,
      fallback: "Could not save your profile",
    });
  },
};
