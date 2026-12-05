// Restaurant orders page (#172): a restaurant owner (or an admin) lists the restaurant's
// orders, filters them by status, moves each one to its next kitchen step, cancels it while
// it can still be cancelled, and creates a delivery with a driver once it is ready.
// Buttons only offer the next valid step; the backend still checks every change.

const roRestaurantEl = document.getElementById("ro-restaurant");
const roStatusEl = document.getElementById("ro-status");
const roFiltersEl = document.getElementById("ro-filters");
const roMessageEl = document.getElementById("ro-status-msg");
const roListEl = document.getElementById("ro-list");

// The one step PATCH /orders/{id}/status allows from each status, with its button label.
const NEXT_KITCHEN_STEP = {
  placed: { status: "accepted", label: "Accept" },
  accepted: { status: "preparing", label: "Start preparing" },
  preparing: { status: "ready_for_pickup", label: "Mark ready for pickup" },
};
const OWNER_CANCELLABLE = ["placed", "accepted"];
// Deliveries that can still get (or change) a driver.
const ASSIGNABLE_DELIVERY = ["created", "assigned"];

function statusLabel(status) {
  return String(status).replace(/_/g, " ");
}

// Fills the restaurant picker. An owner gets only their own restaurant; an admin gets all.
async function loadRestaurantChoices() {
  const session = Auth.session();
  const restaurants = await API.getRestaurants();
  const choices =
    session && session.role === "restaurant_owner"
      ? restaurants.filter((r) => r.id === session.restaurant_id)
      : restaurants;
  roRestaurantEl.replaceChildren();
  for (const restaurant of choices) {
    const option = document.createElement("option");
    option.value = String(restaurant.id);
    option.textContent = `#${restaurant.id} ${restaurant.name}`;
    roRestaurantEl.appendChild(option);
  }
  if (choices.length) roRestaurantEl.value = String(choices[0].id);
  return choices.length;
}

// Runs one change, shows the API's message if it is refused, and reloads the list either way.
async function runAction(button, action, successMessage) {
  button.disabled = true;
  try {
    await action();
    roMessageEl.textContent = successMessage;
  } catch (error) {
    if (error.status === 401) return;
    roMessageEl.textContent = error.message; // e.g. 409 when someone else changed it first
  }
  await loadRestaurantOrders({ keepMessage: true });
}

function actionButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => onClick(button));
  return button;
}

function deliveryControls(order, delivery) {
  const box = document.createElement("div");
  box.className = "delivery-controls";

  if (!delivery) {
    if (order.status === "ready_for_pickup") {
      box.appendChild(
        actionButton("Create delivery", (button) =>
          runAction(button, () => API.createDelivery(order.id), `Delivery created for order #${order.id}.`)
        )
      );
    }
    return box;
  }

  const driver = delivery.driver_id ? `driver #${delivery.driver_id}` : "no driver";
  box.append(`Delivery #${delivery.id}: ${statusLabel(delivery.status)}, ${driver}. `);

  if (ASSIGNABLE_DELIVERY.includes(delivery.status)) {
    const input = document.createElement("input");
    input.type = "number";
    input.min = "1";
    input.placeholder = "Driver ID";
    input.className = "driver-id";
    box.appendChild(input);
    box.appendChild(
      actionButton(delivery.driver_id ? "Reassign driver" : "Assign driver", (button) => {
        const driverId = Number(input.value);
        if (!Number.isInteger(driverId) || driverId < 1) {
          roMessageEl.textContent = "Enter the driver's user ID (a whole number).";
          return;
        }
        return runAction(
          button,
          () => API.assignDriver(delivery.id, driverId),
          `Driver #${driverId} assigned to order #${order.id}.`
        );
      })
    );
  }
  return box;
}

// The order's delivery, or null if it has none yet (404).
async function deliveryFor(order) {
  if (!["ready_for_pickup", "out_for_delivery", "delivered"].includes(order.status)) return null;
  try {
    return await API.getOrderDelivery(order.id);
  } catch (error) {
    if (error.status === 404) return null;
    throw error;
  }
}

async function orderRow(order) {
  const item = document.createElement("li");
  item.className = "restaurant-order";

  const summary = document.createElement("p");
  const lines = order.items.map((line) => `${line.quantity} x ${line.name}`).join(", ");
  summary.textContent =
    `Order #${order.id} - ${statusLabel(order.status)} - ${orderMoney(order.total)} - ` +
    `${orderDate(order.created_at)} - ${lines} - to ${order.delivery_address}`;
  item.appendChild(summary);

  const next = NEXT_KITCHEN_STEP[order.status];
  if (next) {
    item.appendChild(
      actionButton(next.label, (button) =>
        runAction(
          button,
          () => API.updateOrderStatus(order.id, next.status),
          `Order #${order.id} is now ${statusLabel(next.status)}.`
        )
      )
    );
  }
  if (OWNER_CANCELLABLE.includes(order.status)) {
    item.appendChild(
      actionButton("Cancel order", (button) =>
        runAction(button, () => API.cancelOrder(order.id), `Order #${order.id} was cancelled.`)
      )
    );
  }

  try {
    item.appendChild(deliveryControls(order, await deliveryFor(order)));
  } catch (error) {
    if (error.status !== 401) item.append(` ${error.message}`);
  }
  return item;
}

async function loadRestaurantOrders({ keepMessage = false } = {}) {
  const restaurantId = roRestaurantEl.value;
  if (!restaurantId) return;
  if (!keepMessage) roMessageEl.textContent = "Loading...";
  try {
    const orders = await API.getRestaurantOrders(restaurantId, roStatusEl.value);
    const rows = [];
    for (const order of orders) rows.push(await orderRow(order));
    roListEl.replaceChildren(...rows);
    if (!keepMessage) roMessageEl.textContent = orders.length ? "" : "No orders match.";
  } catch (error) {
    if (error.status === 401) return;
    roListEl.replaceChildren();
    roMessageEl.textContent = error.message; // e.g. 403 for another restaurant
  }
}

async function startRestaurantOrdersPage() {
  const session = Auth.session();
  if (!Auth.token() || !session) {
    Auth.goToSignIn("Sign in as a restaurant owner or admin to manage orders.");
    return;
  }
  if (session.role !== "restaurant_owner" && session.role !== "admin") {
    roMessageEl.textContent = "Only restaurant owners and admins can manage restaurant orders.";
    return;
  }
  try {
    const count = await loadRestaurantChoices();
    if (!count) {
      roMessageEl.textContent = "No restaurant found for your account. Try signing out and in again.";
      return;
    }
  } catch (error) {
    roMessageEl.textContent = error.message;
    return;
  }
  await loadRestaurantOrders();
}

roFiltersEl.addEventListener("submit", (event) => {
  event.preventDefault();
  loadRestaurantOrders();
});
roStatusEl.addEventListener("change", () => loadRestaurantOrders());
roRestaurantEl.addEventListener("change", () => loadRestaurantOrders());

startRestaurantOrdersPage();
