// Shows who is signed in, with a sign-out button, in the page's #session-bar.
// Loaded after api.js on every page.

function renderSessionBar() {
  const bar = document.getElementById("session-bar");
  if (!bar) return;
  bar.replaceChildren();

  const session = Auth.session();
  if (!Auth.token() || !session) {
    const link = document.createElement("a");
    const next = window.location.pathname + window.location.search;
    link.href = `/account?${new URLSearchParams({ next })}`;
    link.textContent = "Sign in or register";
    bar.append("Not signed in. ", link);
    return;
  }

  bar.append(`Signed in as ${session.email} (${session.role}). `);
  const account = document.createElement("a");
  account.href = "/account";
  account.textContent = "My account";
  const signOut = document.createElement("button");
  signOut.type = "button";
  signOut.id = "sign-out";
  signOut.textContent = "Sign out";
  signOut.addEventListener("click", async () => {
    signOut.disabled = true;
    try {
      await API.logout();
    } catch (error) {
      // already signed out locally; the token was cleared either way
    }
    window.location.href = "/account?message=" + encodeURIComponent("You have signed out.");
  });
  bar.append(account, " ");
  // The page each role works from, besides the restaurant list.
  const rolePages = {
    customer: ["/orders", "My orders"],
    restaurant_owner: ["/restaurant-orders", "Restaurant orders"],
    driver: ["/driver", "My deliveries"],
    admin: ["/admin", "Reports"],
  };
  if (rolePages[session.role]) {
    const [href, text] = rolePages[session.role];
    const link = document.createElement("a");
    link.href = href;
    link.textContent = text;
    bar.append(link, " ");
  }
  if (session.role === "admin") {
    const orders = document.createElement("a");
    orders.href = "/restaurant-orders";
    orders.textContent = "Restaurant orders";
    bar.append(orders, " ");
  }
  bar.append(signOut);
}

renderSessionBar();
