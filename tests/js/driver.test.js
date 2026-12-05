// Driver deliveries page (#173).
(async function () {
  const delivery = (id, status) => ({ id, order_id: id + 10, driver_id: 7, status, delivery_address: "45 Oak Ave",
    created_at: "2026-11-20T01:02:03Z", updated_at: "2026-11-20T01:02:03Z" });

  print("signed out");
  setPage("/driver");
  loadPage("app/static/driver.html"); load("app/static/api.js"); load("app/static/session.js");
  load("app/static/driver.js");
  await settle();
  check("sent to sign in", window.location.href.startsWith("/account?next=%2Fdriver"), window.location.href);

  const status = document.getElementById("deliveries-status");
  const list = document.getElementById("deliveries-list");

  print("customer is told to use a driver account");
  setPage("/driver");
  localStorage.setItem("authToken", "tok-c");
  localStorage.setItem("authSession", JSON.stringify({ email: "alice@x", role: "customer", user_id: 4 }));
  await loadDeliveries(); await settle();
  check("not-a-driver message", status.textContent.includes("Only drivers"));
  check("no deliveries request", !calls.some((c) => c.path === "/deliveries/me"));

  print("driver with no deliveries");
  localStorage.setItem("authToken", "tok-d");
  localStorage.setItem("authSession", JSON.stringify({ email: "driver1@x", role: "driver", user_id: 7 }));
  routes["GET /deliveries/me"] = () => [200, []];
  await loadDeliveries(); await settle();
  check("empty state", status.textContent === "You have no deliveries yet.");

  print("driver deliveries and next steps");
  let current = [delivery(3, "assigned"), delivery(2, "picked_up"), delivery(1, "delivered")];
  routes["GET /deliveries/me"] = () => [200, current];
  await loadDeliveries(); await settle();
  check("three deliveries", list.children.length === 3);
  check("address from order shown", list.children[0].textContent.includes("deliver to: 45 Oak Ave"));
  check("assigned offers Picked up only", list.children[0].buttons("Picked up").length === 1 && list.children[0].buttons("Delivered").length === 0);
  check("picked up offers Delivered only", list.children[1].buttons("Delivered").length === 1 && list.children[1].buttons("Picked up").length === 0);
  check("delivered has no button", list.children[2].buttons().length === 0);

  routes["PATCH /deliveries/3/status"] = (init) => { current = [delivery(3, "picked_up")]; return [200, delivery(3, JSON.parse(init.body).status)]; };
  await list.children[0].buttons("Picked up")[0].click(); await settle();
  const call = calls.filter((c) => c.path === "/deliveries/3/status").pop();
  check("PATCH picked_up with token", call.body.status === "picked_up" && call.headers.Authorization === "Bearer tok-d");
  check("success message", status.textContent === "Delivery #3 marked picked up.", status.textContent);
  check("list reloaded", list.children.length === 1 && list.children[0].buttons("Delivered").length === 1);

  routes["PATCH /deliveries/3/status"] = () => [409, { detail: "Cannot change delivery 3 from 'delivered' to 'delivered'" }];
  await list.children[0].buttons("Delivered")[0].click(); await settle();
  check("409 shown", status.textContent === "Cannot change delivery 3 from 'delivered' to 'delivered'", status.textContent);

  done();
})();
