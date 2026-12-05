// Driver page (#173): the signed-in driver's deliveries from GET /deliveries/me, newest first,
// with the address copied from the order, and a button for the one next step the API allows:
// assigned -> picked up -> delivered. The backend still checks every change.

const deliveriesStatusEl = document.getElementById("deliveries-status");
const deliveriesListEl = document.getElementById("deliveries-list");

const NEXT_DELIVERY_STEP = {
  assigned: { status: "picked_up", label: "Picked up" },
  picked_up: { status: "delivered", label: "Delivered" },
};

function deliveryRow(delivery) {
  const item = document.createElement("li");
  item.className = "delivery";
  item.append(
    `Delivery #${delivery.id} - order #${delivery.order_id} - ` +
      `${delivery.status.replace(/_/g, " ")} - deliver to: ${delivery.delivery_address} `
  );

  const next = NEXT_DELIVERY_STEP[delivery.status];
  if (next) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = next.label;
    button.addEventListener("click", () => advanceDelivery(delivery.id, next, button));
    item.appendChild(button);
  }
  return item;
}

async function advanceDelivery(deliveryId, next, button) {
  button.disabled = true;
  let message;
  try {
    await API.updateDeliveryStatus(deliveryId, next.status);
    message = `Delivery #${deliveryId} marked ${next.label.toLowerCase()}.`;
  } catch (error) {
    if (error.status === 401) return;
    message = error.message; // e.g. 409 if it was already updated
  }
  await loadDeliveries();
  deliveriesStatusEl.textContent = message;
}

async function loadDeliveries() {
  const session = Auth.session();
  if (!Auth.token() || !session) {
    Auth.goToSignIn("Sign in as a driver to see your deliveries.");
    return;
  }
  if (session.role !== "driver") {
    deliveriesListEl.replaceChildren();
    deliveriesStatusEl.textContent = "Only drivers have deliveries. Sign in with a driver account.";
    return;
  }
  deliveriesStatusEl.textContent = "Loading...";
  try {
    const deliveries = await API.getMyDeliveries();
    deliveriesListEl.replaceChildren(...deliveries.map(deliveryRow));
    deliveriesStatusEl.textContent = deliveries.length ? "" : "You have no deliveries yet.";
  } catch (error) {
    if (error.status === 401) return;
    deliveriesListEl.replaceChildren();
    deliveriesStatusEl.textContent = error.message;
  }
}

document.getElementById("deliveries-refresh").addEventListener("click", () => loadDeliveries());

loadDeliveries();
