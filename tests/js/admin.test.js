// Admin reports page (#174).
(async function () {
  print("non-admin does not see reports");
  setPage("/admin");
  localStorage.setItem("authToken", "tok-o");
  localStorage.setItem("authSession", JSON.stringify({ email: "owner1@x", role: "restaurant_owner", user_id: 2, restaurant_id: 1 }));
  loadPage("app/static/admin.html"); load("app/static/api.js"); load("app/static/session.js"); load("app/static/order-view.js");
  load("app/static/admin.js");
  await settle();
  check("notice for non-admin", document.getElementById("reports-notice").textContent === "Reports are only available to admins.");
  check("reports hidden", document.getElementById("reports").hidden === true);
  check("no report requested", !calls.some((c) => c.path.startsWith("/reports")));

  print("admin with no orders sees empty states");
  localStorage.setItem("authToken", "tok-a");
  localStorage.setItem("authSession", JSON.stringify({ email: "admin@x", role: "admin", user_id: 1, restaurant_id: null }));
  routes["GET /reports/order-status-counts"] = () => [200, { counts: { placed: 0, accepted: 0, preparing: 0, ready_for_pickup: 0,
    out_for_delivery: 0, delivered: 0, cancelled: 0 }, total: 0 }];
  routes["GET /reports/revenue-by-restaurant"] = () => [200, []];
  routes["GET /reports/top-items?limit=10"] = () => [200, []];
  await loadReports(); await settle();
  check("reports shown", document.getElementById("reports").hidden === false);
  check("counts empty", document.getElementById("counts-status").textContent === "No orders yet.");
  check("revenue empty", document.getElementById("revenue-status").textContent === "No delivered orders yet.");
  check("top items empty", document.getElementById("top-items-status").textContent === "No items have been ordered yet.");
  check("admin token sent", calls.filter((c) => c.path.startsWith("/reports")).every((c) => c.headers.Authorization === "Bearer tok-a"));

  print("admin with data sees three tables");
  routes["GET /reports/order-status-counts"] = () => [200, { counts: { placed: 2, accepted: 1, preparing: 1, ready_for_pickup: 1,
    out_for_delivery: 1, delivered: 5, cancelled: 2 }, total: 13 }];
  routes["GET /reports/revenue-by-restaurant"] = () => [200, [{ restaurant_id: 1, restaurant_name: "Golden Dragon", order_count: 3, revenue: 82.5 }]];
  routes["GET /reports/top-items?limit=10"] = () => [500, { detail: "Could not access application data" }];
  await loadReports(); await settle();
  const counts = document.getElementById("counts-table").textContent;
  check("counts table rows", counts.includes("ready for pickup1") && counts.includes("total13"), counts);
  check("revenue table formatted", document.getElementById("revenue-table").textContent.includes("Golden Dragon3$82.50"));
  check("one report failing shows its error only", document.getElementById("top-items-status").textContent === "Could not access application data"
    && document.getElementById("revenue-status").textContent === "");

  done();
})();
