// Orders page (#99, #171): the signed-in customer's orders, newest first as the API returns
// them, and the details of one order when it is clicked: its status, its delivery (if it has
// one) and a Cancel button while the restaurant has not started preparing it.
// The backend decides whether a cancel is allowed; the button only hides where it never is.

const ordersStatusEl = document.getElementById("orders-status");
const ordersListEl = document.getElementById("orders-list");
const orderDetailEl = document.getElementById("order-detail");
const orderDetailBodyEl = document.getElementById("order-detail-body");

// Statuses the API lets a customer cancel from (POST /orders/{id}/cancel).
const CANCELLABLE_STATUSES = ["placed", "accepted"];
// Order statuses that can have a delivery, so the page only asks for it then.
const DELIVERY_STATUSES = ["ready_for_pickup", "out_for_delivery", "delivered"];

// The order's delivery, or null if it has none (404). Other errors are passed on.
async function loadDelivery(order) {
  if (!DELIVERY_STATUSES.includes(order.status)) return null;
  try {
    return await API.getOrderDelivery(order.id);
  } catch (error) {
    if (error.status === 404) return null;
    throw error;
  }
}

function deliveryText(delivery) {
  if (!delivery) return "No delivery yet.";
  const driver = delivery.driver_id ? `driver #${delivery.driver_id}` : "no driver assigned yet";
  return `Delivery: ${delivery.status.replace(/_/g, " ")}, ${driver}.`;
}

function renderOrder(order, delivery) {
  const box = orderDetailsElement(order);

  const deliveryLine = document.createElement("p");
  deliveryLine.className = "order-delivery";
  deliveryLine.textContent = deliveryText(delivery);
  box.appendChild(deliveryLine);

  if (CANCELLABLE_STATUSES.includes(order.status)) {
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Cancel order";
    cancel.addEventListener("click", () => cancelOrder(order.id, cancel));
    box.appendChild(cancel);
  }

  orderDetailBodyEl.replaceChildren(box);
  orderDetailEl.hidden = false;
}

async function showOrder(orderId) {
  ordersStatusEl.textContent = "";
  try {
    const order = await API.getOrder(orderId);
    let delivery = null;
    try {
      delivery = await loadDelivery(order);
    } catch (error) {
      if (error.status === 401) return;
      ordersStatusEl.textContent = error.message; // the order still shows without it
    }
    renderOrder(order, delivery);
  } catch (error) {
    if (error.status === 401) return;
    orderDetailEl.hidden = true;
    ordersStatusEl.textContent = error.message; // e.g. 403 for someone else's order, 404
  }
}

async function cancelOrder(orderId, button) {
  if (!window.confirm || window.confirm(`Cancel order #${orderId}?`)) {
    button.disabled = true;
    try {
      const order = await API.cancelOrder(orderId);
      ordersStatusEl.textContent = `Order #${order.id} was cancelled.`;
      renderOrder(order, null);
      await loadOrders({ keepStatus: true });
    } catch (error) {
      if (error.status === 401) return;
      button.disabled = false;
      ordersStatusEl.textContent = error.message; // e.g. 409 once the order is preparing
    }
  }
}

async function loadOrders({ keepStatus = false } = {}) {
  if (!Auth.token()) {
    Auth.goToSignIn("Sign in to see your orders.");
    return;
  }
  if (!keepStatus) ordersStatusEl.textContent = "Loading...";
  try {
    const orders = await API.getMyOrders();
    ordersListEl.replaceChildren();
    if (!keepStatus) ordersStatusEl.textContent = orders.length ? "" : "You have no orders yet.";
    for (const order of orders) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent =
        `Order #${order.id} - ${order.restaurant_name || `Restaurant ${order.restaurant_id}`} - ` +
        `${orderMoney(order.total)} - ${order.status} - ${orderDate(order.created_at)}`;
      button.addEventListener("click", () => showOrder(order.id));
      item.appendChild(button);
      ordersListEl.appendChild(item);
    }
  } catch (error) {
    if (error.status === 401) return;
    ordersListEl.replaceChildren();
    ordersStatusEl.textContent = error.message;
  }
}

loadOrders();
