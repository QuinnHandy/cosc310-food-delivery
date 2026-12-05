// Admin reports page (#174): the three report endpoints as tables, each with its own empty
// state and error message. Shown only to an admin; the endpoints refuse everyone else anyway.

function reportTable(headers, rows) {
  const table = document.createElement("table");
  const head = document.createElement("tr");
  for (const text of headers) {
    const th = document.createElement("th");
    th.textContent = text;
    head.appendChild(th);
  }
  table.appendChild(head);
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const value of row) {
      const td = document.createElement("td");
      td.textContent = String(value);
      tr.appendChild(td);
    }
    table.appendChild(tr);
  }
  return table;
}

// Loads one report into its table. `toTable` returns the table, or null when there is nothing
// to show, and then `emptyText` is shown instead.
async function loadReport(prefix, fetchReport, toTable, emptyText) {
  const statusEl = document.getElementById(`${prefix}-status`);
  const tableEl = document.getElementById(`${prefix}-table`);
  statusEl.textContent = "Loading...";
  try {
    const table = toTable(await fetchReport());
    tableEl.replaceChildren(...(table ? [table] : []));
    statusEl.textContent = table ? "" : emptyText;
  } catch (error) {
    if (error.status === 401) return;
    tableEl.replaceChildren();
    statusEl.textContent = error.message;
  }
}

function countsTable(report) {
  if (!report.total) return null;
  const rows = Object.entries(report.counts).map(([status, count]) => [status.replace(/_/g, " "), count]);
  rows.push(["total", report.total]);
  return reportTable(["Status", "Orders"], rows);
}

function revenueTable(rows) {
  if (!rows.length) return null;
  return reportTable(
    ["Restaurant", "Delivered orders", "Revenue"],
    rows.map((r) => [r.restaurant_name, r.order_count, orderMoney(r.revenue)])
  );
}

function topItemsTable(rows) {
  if (!rows.length) return null;
  return reportTable(
    ["Item", "Restaurant", "Quantity ordered"],
    rows.map((r) => [r.name, r.restaurant_name, r.total_quantity])
  );
}

async function loadReports() {
  const notice = document.getElementById("reports-notice");
  const section = document.getElementById("reports");
  const session = Auth.session();
  if (!Auth.token() || !session) {
    Auth.goToSignIn("Sign in as an admin to see the reports.");
    return;
  }
  if (session.role !== "admin") {
    section.hidden = true;
    notice.textContent = "Reports are only available to admins.";
    return;
  }
  notice.textContent = "";
  section.hidden = false;
  await Promise.all([
    loadReport("counts", () => API.getOrderStatusCounts(), countsTable, "No orders yet."),
    loadReport("revenue", () => API.getRevenueByRestaurant(), revenueTable, "No delivered orders yet."),
    loadReport("top-items", () => API.getTopItems(), topItemsTable, "No items have been ordered yet."),
  ]);
}

loadReports();
