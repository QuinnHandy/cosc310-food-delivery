// Customer order status, delivery progress and cancel (#171).
(async function () {
  const order = (id, status) => ({ id, customer_id: 4, restaurant_id: 1, restaurant_name: "Golden Dragon",
    delivery_address: "123 Main St", items: [{ menu_item_id: 1, name: "Kung Pao", unit_price: 15.5, quantity: 1, line_total: 15.5 }],
    subtotal: 15.5, delivery_fee: 4.99, total: 20.49, status, created_at: "2026-11-20T01:02:03Z" });

  setPage("/orders");
  localStorage.setItem("authToken", "tok-c");
  localStorage.setItem("authSession", JSON.stringify({ email: "alice@x", role: "customer", user_id: 4 }));
  loadPage("app/static/orders.html"); load("app/static/api.js"); load("app/static/session.js"); load("app/static/order-view.js");
  routes["GET /customers/me/orders"] = () => [200, [order(3, "placed"), order(2, "preparing"), order(1, "out_for_delivery")]];
  load("app/static/orders.js");
  await settle();
  const list = document.getElementById("orders-list");
  const body = document.getElementById("order-detail-body");
  const status = document.getElementById("orders-status");

  print("placed order: cancel offered, no delivery request");
  routes["GET /orders/3"] = () => [200, order(3, "placed")];
  await list.buttons()[0].click(); await settle();
  check("cancel button shown for placed", body.buttons("Cancel order").length === 1);
  check("no delivery yet", body.textContent.includes("No delivery yet."));
  check("delivery not requested before it can exist", !calls.some((c) => c.path === "/orders/3/delivery"));

  print("cancel succeeds");
  routes["POST /orders/3/cancel"] = () => [200, order(3, "cancelled")];
  await body.buttons("Cancel order")[0].click(); await settle();
  const cancelCall = calls.find((c) => c.method === "POST" && c.path === "/orders/3/cancel");
  check("cancel endpoint called with token", cancelCall && cancelCall.headers.Authorization === "Bearer tok-c");
  check("success message", status.textContent === "Order #3 was cancelled.", status.textContent);
  check("detail shows cancelled, no cancel button", body.textContent.includes("Order #3 - cancelled") && body.buttons("Cancel order").length === 0);

  print("cancel refused with 409");
  routes["GET /orders/3"] = () => [200, order(3, "accepted")];
  routes["POST /orders/3/cancel"] = () => [409, { detail: "Cannot change order 3 from 'preparing' to 'cancelled'" }];
  await list.buttons()[0].click(); await settle();
  await body.buttons("Cancel order")[0].click(); await settle();
  check("API's 409 message shown", status.textContent === "Cannot change order 3 from 'preparing' to 'cancelled'", status.textContent);
  check("button re-enabled after refusal", body.buttons("Cancel order")[0].disabled === false);

  print("preparing order: no cancel button");
  routes["GET /orders/2"] = () => [200, order(2, "preparing")];
  await list.buttons()[1].click(); await settle();
  check("no cancel button for preparing", body.buttons("Cancel order").length === 0);

  print("out for delivery: delivery status and driver shown");
  routes["GET /orders/1"] = () => [200, order(1, "out_for_delivery")];
  routes["GET /orders/1/delivery"] = () => [200, { id: 5, order_id: 1, driver_id: 8, status: "picked_up",
    delivery_address: "123 Main St", created_at: "2026-11-20T01:02:03Z", updated_at: "2026-11-20T01:02:03Z" }];
  await list.buttons()[2].click(); await settle();
  check("delivery line", body.textContent.includes("Delivery: picked up, driver #8."), body.textContent);
  check("no cancel button out for delivery", body.buttons("Cancel order").length === 0);

  print("ready order without a delivery (404)");
  routes["GET /orders/1"] = () => [200, order(1, "ready_for_pickup")];
  routes["GET /orders/1/delivery"] = () => [404, { detail: "Order 1 has no delivery" }];
  status.textContent = "";
  await list.buttons()[2].click(); await settle();
  check("404 means no delivery, not an error", body.textContent.includes("No delivery yet.") && status.textContent === "", status.textContent);

  done();
})();
