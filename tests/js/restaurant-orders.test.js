// Restaurant orders page for owners and admins (#172).
(async function () {
  const order = (id, status) => ({ id, customer_id: 4, restaurant_id: 1, restaurant_name: "Golden Dragon",
    delivery_address: "123 Main St", items: [{ menu_item_id: 1, name: "Kung Pao", unit_price: 15.5, quantity: 2, line_total: 31 }],
    subtotal: 31, delivery_fee: 4.99, total: 35.99, status, created_at: "2026-11-20T01:02:03Z" });
  const delivery = (id, orderId, status, driverId) => ({ id, order_id: orderId, driver_id: driverId, status,
    delivery_address: "123 Main St", created_at: "2026-11-20T01:02:03Z", updated_at: "2026-11-20T01:02:03Z" });

  print("customer is refused before any order request");
  setPage("/restaurant-orders");
  localStorage.setItem("authToken", "tok-c");
  localStorage.setItem("authSession", JSON.stringify({ email: "alice@x", role: "customer", user_id: 4, restaurant_id: null }));
  loadPage("app/static/restaurant-orders.html"); load("app/static/api.js"); load("app/static/session.js"); load("app/static/order-view.js");
  routes["GET /restaurants"] = () => [200, [{ id: 1, name: "Golden Dragon", cuisine: "Chinese" }, { id: 2, name: "Spice Garden", cuisine: "Indian" }]];
  load("app/static/restaurant-orders.js");
  await settle();
  const msg = document.getElementById("ro-status-msg");
  const list = document.getElementById("ro-list");
  check("customer told the page is for owners", msg.textContent.includes("Only restaurant owners and admins"));
  check("no orders requested", !calls.some((c) => c.path.includes("/orders")));

  print("owner sees only their restaurant and its orders");
  localStorage.setItem("authToken", "tok-o");
  localStorage.setItem("authSession", JSON.stringify({ email: "owner1@x", role: "restaurant_owner", user_id: 2, restaurant_id: 1 }));
  let orders = [order(12, "placed"), order(11, "accepted"), order(10, "preparing"), order(9, "ready_for_pickup"), order(8, "out_for_delivery"), order(7, "delivered")];
  routes["GET /restaurants/1/orders"] = () => [200, orders];
  routes["GET /orders/9/delivery"] = () => [404, { detail: "Order 9 has no delivery" }];
  routes["GET /orders/8/delivery"] = () => [200, delivery(4, 8, "picked_up", 8)];
  routes["GET /orders/7/delivery"] = () => [200, delivery(3, 7, "delivered", 7)];
  await startRestaurantOrdersPage(); await settle();
  const picker = document.getElementById("ro-restaurant");
  check("only own restaurant offered", picker.children.length === 1 && picker.value === "1");
  check("six orders listed", list.children.length === 6, list.children.length);
  const row = (i) => list.children[i];
  check("placed offers Accept and Cancel", row(0).buttons("Accept").length === 1 && row(0).buttons("Cancel order").length === 1);
  check("accepted offers Start preparing", row(1).buttons("Start preparing").length === 1 && row(1).buttons("Accept").length === 0);
  check("preparing offers Mark ready, no cancel", row(2).buttons("Mark ready for pickup").length === 1 && row(2).buttons("Cancel order").length === 0);
  check("ready offers Create delivery", row(3).buttons("Create delivery").length === 1);
  check("out for delivery shows delivery, no buttons", row(4).buttons().length === 0 && row(4).textContent.includes("Delivery #4: picked up, driver #8."));
  check("delivered has no buttons", row(5).buttons().length === 0);
  check("order line shows items and address", row(0).textContent.includes("2 x Kung Pao - to 123 Main St"));

  print("status filter is sent to the API");
  document.getElementById("ro-status").value = "placed";
  routes["GET /restaurants/1/orders?status=placed"] = () => [200, [order(12, "placed")]];
  await document.getElementById("ro-status").dispatch("change"); await settle();
  check("filtered request", calls.some((c) => c.path === "/restaurants/1/orders?status=placed"));
  check("filtered list", list.children.length === 1);
  routes["GET /restaurants/1/orders?status=cancelled"] = () => [200, []];
  document.getElementById("ro-status").value = "cancelled";
  await document.getElementById("ro-status").dispatch("change"); await settle();
  check("empty filter message", msg.textContent === "No orders match.");
  document.getElementById("ro-status").value = "";
  await loadRestaurantOrders(); await settle();

  print("accept sends the next status");
  routes["PATCH /orders/12/status"] = (init) => [200, order(12, JSON.parse(init.body).status)];
  await row(0).buttons("Accept")[0].click(); await settle();
  const patch = calls.filter((c) => c.method === "PATCH" && c.path === "/orders/12/status").pop();
  check("PATCH body is accepted", patch && patch.body.status === "accepted" && patch.headers.Authorization === "Bearer tok-o");
  check("success message", msg.textContent === "Order #12 is now accepted.", msg.textContent);

  print("409 from the API is shown");
  routes["PATCH /orders/11/status"] = () => [409, { detail: "Cannot change order 11 from 'cancelled' to 'preparing'" }];
  await row(1).buttons("Start preparing")[0].click(); await settle();
  check("409 message", msg.textContent === "Cannot change order 11 from 'cancelled' to 'preparing'", msg.textContent);

  print("owner cancels a placed order");
  routes["POST /orders/12/cancel"] = () => [200, order(12, "cancelled")];
  await row(0).buttons("Cancel order")[0].click(); await settle();
  check("cancel called", calls.some((c) => c.method === "POST" && c.path === "/orders/12/cancel"));

  print("create a delivery, then assign a driver");
  routes["POST /orders/9/delivery"] = () => [201, delivery(6, 9, "created", null)];
  await row(3).buttons("Create delivery")[0].click(); await settle();
  check("delivery created", calls.some((c) => c.method === "POST" && c.path === "/orders/9/delivery") && msg.textContent === "Delivery created for order #9.");
  routes["GET /orders/9/delivery"] = () => [200, delivery(6, 9, "created", null)];
  await loadRestaurantOrders(); await settle();
  const assign = row(3).buttons("Assign driver")[0];
  check("assign button for created delivery", !!assign);
  const input = row(3).findAll((c) => c.tagName === "INPUT")[0];
  input.value = "abc";
  await assign.click(); await settle();
  check("bad driver ID caught", msg.textContent.includes("driver's user ID"));
  check("no request for a bad ID", !calls.some((c) => c.path === "/deliveries/6/driver"));
  routes["PATCH /deliveries/6/driver"] = (init) => JSON.parse(init.body).driver_id === 4
    ? [422, { detail: "User 4 is not an active driver" }]
    : [200, delivery(6, 9, "assigned", 7)];
  input.value = "4";
  await assign.click(); await settle();
  check("422 shown", msg.textContent === "User 4 is not an active driver", msg.textContent);
  await loadRestaurantOrders(); await settle();
  const input2 = row(3).findAll((c) => c.tagName === "INPUT")[0];
  input2.value = "7";
  await row(3).buttons("Assign driver")[0].click(); await settle();
  const assignCall = calls.filter((c) => c.path === "/deliveries/6/driver").pop();
  check("driver_id sent as a number", assignCall.body.driver_id === 7);
  check("assigned message", msg.textContent === "Driver #7 assigned to order #9.", msg.textContent);

  print("admin can pick any restaurant");
  localStorage.setItem("authSession", JSON.stringify({ email: "admin@x", role: "admin", user_id: 1, restaurant_id: null }));
  routes["GET /restaurants/2/orders"] = () => [403, { detail: "You do not have permission to change this restaurant" }];
  await loadRestaurantChoices();
  check("admin sees every restaurant", picker.children.length === 2);
  picker.value = "2";
  await picker.dispatch("change"); await settle();
  check("API error shown", msg.textContent === "You do not have permission to change this restaurant");

  done();
})();
