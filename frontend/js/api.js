/**
 * api.js
 * ------
 * Thin wrapper functions around fetch() so every page calls one
 * consistent helper instead of repeating fetch/JSON boilerplate.
 * `credentials: "include"` is important: it tells the browser to send
 * the session cookie, which is how the Flask backend knows which
 * visitor's cart it's looking at.
 */

const API_BASE = ""; // same-origin, since Flask serves the frontend too

async function apiGet(path) {
  const res = await fetch(API_BASE + path, { credentials: "include" });
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return res.json();
}

async function apiSend(path, method, body) {
  const res = await fetch(API_BASE + path, {
    method,
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || `${method} ${path} failed: ${res.status}`);
  }
  return res.json();
}

const api = {
  listProducts: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return apiGet(`/api/products${qs ? "?" + qs : ""}`);
  },
  getProduct: (id) => apiGet(`/api/products/${id}`),
  listCountries: () => apiGet("/api/countries"),

  getCart: () => apiGet("/api/cart"),
  addToCart: (productId, quantity) => apiSend("/api/cart", "POST", { product_id: productId, quantity }),
  updateCartItem: (productId, quantity) => apiSend(`/api/cart/${productId}`, "PATCH", { quantity }),
  removeCartItem: (productId) => apiSend(`/api/cart/${productId}`, "DELETE"),

  checkout: (payload) => apiSend("/api/checkout", "POST", payload),
};

/** Updates the little count badge next to the "Cart" nav link, on every page. */
async function refreshCartBadge() {
  const badge = document.getElementById("cart-count");
  if (!badge) return;
  try {
    const cart = await api.getCart();
    const count = cart.items.reduce((sum, item) => sum + item.quantity, 0);
    badge.textContent = count;
    badge.style.display = count > 0 ? "flex" : "none";
  } catch (e) {
    // If the API isn't reachable yet, just hide the badge instead of crashing the page.
    badge.style.display = "none";
  }
}

document.addEventListener("DOMContentLoaded", refreshCartBadge);
