(function () {
  "use strict";
  const API = "/api/v1";
  const $ = (selector, root = document) => root.querySelector(selector);
  const node = (tag, attrs = {}, text = "") => {
    const item = document.createElement(tag);
    Object.entries(attrs).forEach(([key, value]) => {
      if (value === undefined || value === null) return;
      if (key === "class") item.className = value;
      else if (key === "dataset") Object.entries(value).forEach(([k, v]) => item.dataset[k] = v);
      else if (key.startsWith("on") && typeof value === "function") item.addEventListener(key.slice(2).toLowerCase(), value);
      else item.setAttribute(key, value);
    });
    if (text !== "") item.textContent = text;
    return item;
  };
  const money = value => {
    const n = Number(value || 0);
    return Number.isFinite(n) ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(n) : String(value ?? "—");
  };
  const pageUrl = name => `/static/app/pages/${name}.html`;
  const auth = {
    access: () => sessionStorage.getItem("sc_access"),
    refresh: () => sessionStorage.getItem("sc_refresh"),
    clear: () => { sessionStorage.removeItem("sc_access"); sessionStorage.removeItem("sc_refresh"); sessionStorage.removeItem("sc_user"); },
    user: () => { try { return JSON.parse(sessionStorage.getItem("sc_user") || "null"); } catch (_) { return null; } }
  };
  async function request(path, options = {}, retry = true) {
    const headers = new Headers(options.headers || {});
    if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
    if (auth.access()) headers.set("Authorization", `Bearer ${auth.access()}`);
    const response = await fetch(path.startsWith("http") ? path : API + path, { ...options, headers });
    if (response.status === 401 && retry && auth.refresh() && !path.includes("/auth/refresh/")) {
      const refreshResponse = await fetch(API + "/auth/refresh/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh: auth.refresh() }) });
      if (refreshResponse.ok) {
        const data = await refreshResponse.json();
        sessionStorage.setItem("sc_access", data.access);
        return request(path, options, false);
      }
      auth.clear();
      location.href = pageUrl("login");
    }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("application/json") ? await response.json()
      : type.includes("application/pdf") ? await response.blob()
      : await response.text();
    return { ok: response.ok, status: response.status, data, response };
  }
  function toast(message, bad = false) {
    const old = $(".toast"); if (old) old.remove();
    const box = node("div", { class: "toast", role: "status" }, message);
    if (bad) box.style.background = "#9f2936";
    document.body.append(box); setTimeout(() => box.remove(), 4200);
  }
  function errorText(data) {
    if (typeof data === "string") return data.slice(0, 260);
    if (data?.detail) return data.detail;
    return Object.entries(data || {}).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") || "The request could not be completed.";
  }
  const navGroups = [
    ["Workspace", [["Dashboard", "dashboard", "⌂"], ["Leads", "leads", "♧"], ["Customers", "customers", "♙"]]],
    ["Catalog & Stock", [["Products", "products", "▦"], ["Stock Units", "stock", "▤"], ["Suppliers", "suppliers", "♜"], ["Purchase Orders", "purchase-orders", "▣"], ["Goods Receipts", "receipts", "⇩"]]],
    ["Sales & Finance", [["Quotations", "quotations", "▤"], ["Sales Orders", "orders", "▧"], ["Invoices", "invoices", "▤"], ["Payments", "payments", "₹"], ["Credit Notes", "credit-notes", "↶"]]],
    ["Insights & Admin", [["Reports", "reports", "▥"], ["Business Settings", "settings", "⚙"]]]
  ];
  const CRM_ROLES = new Set(["super_admin", "manager", "sales_1", "sales_2"]);
  const FINANCE_ROLES = new Set(["super_admin", "manager", "accounts_stock"]);
  const SALES_ROLES = new Set(["super_admin", "manager", "sales_1", "sales_2"]);
  const FINANCE_WRITE_ROLES = new Set(["super_admin", "accounts_stock"]);
  const CATALOG_WRITE_ROLES = new Set(["super_admin", "manager", "accounts_stock"]);
  const ORDER_READ_ROLES = new Set(["super_admin", "manager", "sales_1", "sales_2", "accounts_stock"]);
  const PAGE_ROLES = {
    leads: CRM_ROLES, "lead-form": CRM_ROLES, customers: CRM_ROLES, "customer-form": CRM_ROLES,
    products: null, "product-form": CATALOG_WRITE_ROLES,
    stock: FINANCE_ROLES, suppliers: FINANCE_ROLES, "supplier-form": FINANCE_WRITE_ROLES,
    "purchase-orders": FINANCE_ROLES, "purchase-order-form": FINANCE_WRITE_ROLES, receipts: FINANCE_ROLES, "receive-goods": FINANCE_WRITE_ROLES,
    quotations: SALES_ROLES, "quotation-form": SALES_ROLES, orders: ORDER_READ_ROLES, "order-form": SALES_ROLES, invoices: FINANCE_ROLES,
    "invoice-builder": FINANCE_WRITE_ROLES, payments: FINANCE_ROLES, "credit-notes": FINANCE_ROLES,
    "credit-note-form": FINANCE_WRITE_ROLES, "payment-form": FINANCE_WRITE_ROLES, settings: FINANCE_ROLES,
    "invoice-detail": FINANCE_ROLES, "purchase-order-detail": FINANCE_ROLES,
    dashboard: null, reports: null, "report-viewer": null
  };
  function canAccessPage(page, role) {
    const allowed = PAGE_ROLES[page];
    return !allowed || allowed.has(role);
  }
  const config = {
    leads: { title: "Leads", subtitle: "Manage enquiries, ownership and follow-ups.", endpoint: "/crm/leads/", form: "lead-form", columns: [["name", "Lead"], ["phone", "Phone"], ["email", "Email"], ["source_name", "Source"], ["status", "Status"], ["priority", "Priority"], ["assigned_name", "Assigned to"]], searchable: true },
    customers: { title: "Customers", subtitle: "Maintain customer and company contact records.", endpoint: "/crm/customers/", form: "customer-form", columns: [["name", "Customer"], ["kind", "Type"], ["phone", "Phone"], ["email", "Email"], ["gstin", "GSTIN"], ["state_code", "State"]], searchable: true },
    products: { title: "Products", subtitle: "Manage SKUs, HSN/SAC, GST rates and serialized products.", endpoint: "/catalog/products/", form: "product-form", columns: [["sku", "SKU"], ["name", "Product"], ["hsn_sac", "HSN / SAC"], ["tax_rate", "GST %"], ["selling_price", "Selling price"], ["serialized", "Serial tracked"], ["is_active", "Active"]], searchable: true },
    stock: { title: "Stock Units", subtitle: "Search individual serialized units and their current status.", endpoint: "/inventory/stock/units/", columns: [["product_sku", "SKU"], ["serial_number", "Serial number"], ["purchase_cost", "Purchase cost"], ["status", "Status"], ["received_at", "Received"]], searchable: true },
    suppliers: { title: "Suppliers", subtitle: "Manage supplier contacts and GST details.", endpoint: "/inventory/suppliers/", form: "supplier-form", columns: [["name", "Supplier"], ["contact_person", "Contact"], ["phone", "Phone"], ["email", "Email"], ["gstin", "GSTIN"], ["state_code", "State"], ["is_active", "Active"]], searchable: true },
    "purchase-orders": { title: "Purchase Orders", subtitle: "Track supplier orders and receiving status.", endpoint: "/inventory/purchase-orders/", form: "purchase-order-form", detail: "purchase-order-detail", columns: [["number", "PO number"], ["supplier_name", "Supplier"], ["order_date", "Order date"], ["expected_date", "Expected"], ["status", "Status"], ["grand_total", "Total"]], searchable: true },
    receipts: { title: "Goods Receipts", subtitle: "Review receipts created against purchase orders.", endpoint: "/inventory/receipts/", form: "receive-goods", columns: [["number", "Receipt"], ["purchase_order", "Purchase order"], ["reference", "Reference"], ["received_at", "Received at"]], searchable: false },
    quotations: { title: "Quotations", subtitle: "View customer quotations and their status.", endpoint: "/sales/quotations/", form: "quotation-form", columns: [["number", "Quotation"], ["customer", "Customer ID"], ["issue_date", "Date"], ["valid_until", "Valid until"], ["status", "Status"], ["total", "Total"]], searchable: true },
    orders: { title: "Sales Orders", subtitle: "View confirmed customer orders and invoice progress.", endpoint: "/sales/orders/", form: "order-form", columns: [["number", "Order"], ["customer_name", "Customer"], ["order_date", "Date"], ["status", "Status"], ["total", "Total"]], searchable: true },
    invoices: { title: "Invoices", subtitle: "Review issued invoices, balances and PDF documents.", endpoint: "/sales/invoices/", form: "invoice-builder", detail: "invoice-detail", columns: [["number", "Invoice"], ["customer_name", "Customer"], ["issue_date", "Date"], ["status", "Status"], ["grand_total", "Total"], ["balance_due", "Balance"]], searchable: true, pdf: true },
    payments: { title: "Payments", subtitle: "Review customer receipts and payment references.", endpoint: "/sales/payments/", form: "payment-form", columns: [["number", "Receipt"], ["customer", "Customer ID"], ["payment_date", "Date"], ["method", "Method"], ["reference", "Reference"], ["amount", "Amount"]], searchable: true },
    "credit-notes": { title: "Credit Notes", subtitle: "Review issued credit notes and source invoices.", endpoint: "/sales/credit-notes/", form: "credit-note-form", columns: [["number", "Credit note"], ["invoice_number", "Invoice"], ["customer_name", "Customer"], ["issue_date", "Date"], ["reason", "Reason"], ["grand_total", "Amount"]], searchable: true }
  };
  function buildShell(page) {
    const shell = node("div", { class: "shell" });
    const side = node("aside", { class: "sidebar" });
    const brand = node("div", { class: "brand" });
    brand.append(node("div", { class: "brand-mark" }, "SC"));
    const brandText = node("div"); brandText.append(node("strong", {}, "SREE COMPUTERS"), node("small", {}, "Management System")); brand.append(brandText); side.append(brand);
    const currentUser = auth.user() || {};
    navGroups.forEach(([label, links]) => {
      const visibleLinks = links.filter(([, target]) => canAccessPage(target, currentUser.role));
      if (!visibleLinks.length) return;
      const group = node("div", { class: "nav-group" }); group.append(node("div", { class: "nav-label" }, label));
      visibleLinks.forEach(([name, target, icon]) => {
        const a = node("a", { class: `nav-link${page === target ? " active" : ""}`, href: pageUrl(target) });
        a.append(node("span", { class: "ico" }, icon), node("span", {}, name)); group.append(a);
      });
      side.append(group);
    });
    const foot = node("div", { class: "sidebar-foot" }, "Shared Django REST API · Role permissions enforced by the server."); side.append(foot);
    const main = node("div", { class: "main" });
    const bar = node("header", { class: "topbar" });
    const search = node("div", { class: "global-search" }); search.append(node("input", { id: "global-search", placeholder: "Search this page…", "aria-label": "Search this page" }));
    const user = auth.user() || {}; const userArea = node("div", { class: "user-area" }); userArea.append(node("div", { class: "avatar" }, (user.first_name || user.username || "U").slice(0, 1).toUpperCase()));
    const userInfo = node("div"); userInfo.append(node("div", { class: "user-name" }, user.first_name ? `${user.first_name} ${user.last_name || ""}` : user.username || "User"), node("div", { class: "user-role" }, user.role_display || user.role || "Employee"));
    const logout = node("button", { class: "btn", id: "logout-button", type: "button" }, "Log out"); userArea.append(userInfo, logout); bar.append(search, userArea);
    const content = node("main", { class: "content", id: "content" }); main.append(bar, content); shell.append(side, main); document.body.append(shell);
    logout.addEventListener("click", async () => { const refresh = auth.refresh(); if (refresh) await request("/auth/logout/", { method: "POST", body: JSON.stringify({ refresh }) }, false).catch(() => {}); auth.clear(); location.href = pageUrl("login"); });
    return content;
  }
  function pageHead(root, title, subtitle, actionText, actionHref) {
    const head = node("div", { class: "page-head" });
    const left = node("div"); left.append(node("div", { class: "crumb" }, "Sree Computers  /  " + title), node("h1", {}, title), node("p", {}, subtitle));
    head.append(left);
    if (actionText && actionHref) { const actions = node("div", { class: "actions" }); actions.append(node("a", { class: "btn primary", href: pageUrl(actionHref) }, "+  " + actionText)); head.append(actions); }
    root.append(head);
  }
  function valueOf(row, field) {
    const raw = field.split(".").reduce((acc, key) => acc == null ? undefined : acc[key], row);
    if (raw === undefined || raw === null || raw === "") return "—";
    if (typeof raw === "boolean") return raw ? "Yes" : "No";
    if (typeof raw === "object") return JSON.stringify(raw);
    if (field.includes("total") || field.includes("amount") || field.includes("price") || field.includes("cost") || field.includes("balance")) return money(raw);
    return String(raw);
  }
  function statusCell(value) {
    const span = node("span", { class: "status" }, String(value || "—").replaceAll("_", " "));
    span.classList.add(String(value || "").toLowerCase().replaceAll(" ", "_")); return span;
  }
  async function renderList(page, root) {
    const cfg = config[page];
    const canCreate = Boolean(cfg.form && canAccessPage(cfg.form, (auth.user() || {}).role));
    pageHead(root, cfg.title, cfg.subtitle, canCreate ? `New ${cfg.title.slice(0, -1)}` : "", canCreate ? cfg.form : "");
    const panel = node("section", { class: "card" });
    const toolbar = node("div", { class: "toolbar" });
    const search = node("input", { placeholder: "Search records…", type: "search", "aria-label": "Search records" });
    if (cfg.searchable) toolbar.append(search);
    const refresh = node("button", { class: "btn", type: "button" }, "Refresh"); toolbar.append(refresh);
    panel.append(toolbar);
    const host = node("div", { class: "table-wrap" }); panel.append(host);
    const footer = node("div", { class: "pagination-bar" });
    const countLabel = node("span", { class: "muted" }, "");
    const prev = node("button", { class: "btn small", type: "button" }, "Previous");
    const next = node("button", { class: "btn small", type: "button" }, "Next");
    footer.append(countLabel, prev, next); panel.append(footer); root.append(panel);
    let currentPage = 1; let pageCount = 1; let allRows = [];
    async function load(targetPage = currentPage) {
      currentPage = Math.max(1, targetPage);
      host.replaceChildren(node("div", { class: "loading" }, "Loading records…"));
      prev.disabled = next.disabled = true;
      const params = new URLSearchParams({ page: String(currentPage), page_size: "25" });
      if (cfg.searchable && search.value.trim()) params.set("search", search.value.trim());
      const result = await request(`${cfg.endpoint}?${params.toString()}`);
      if (!result.ok) {
        host.replaceChildren(node("div", { class: "error" }, errorText(result.data)));
        countLabel.textContent = ""; return;
      }
      const payload = result.data;
      allRows = Array.isArray(payload) ? payload : (payload.results || []);
      const count = Array.isArray(payload) ? allRows.length : Number(payload.count || allRows.length);
      pageCount = Math.max(1, Math.ceil(count / 25));
      prev.disabled = currentPage <= 1;
      next.disabled = currentPage >= pageCount || !payload.next;
      countLabel.textContent = count ? `Page ${currentPage} of ${pageCount} · ${count} total record(s)` : "0 records";
      if (!allRows.length) {
        host.replaceChildren(node("div", { class: "empty" }, "No records found for this view."));
        return;
      }
      const table = node("table"); const thead = node("thead"); const header = node("tr");
      cfg.columns.forEach(([, label]) => header.append(node("th", {}, label)));
      if (cfg.detail) header.append(node("th", {}, "Details"));
      if (cfg.pdf) header.append(node("th", {}, "Document"));
      if (["purchase-orders", "orders", "quotations"].includes(page)) header.append(node("th", {}, "Workflow"));
      thead.append(header); const tbody = node("tbody");
      allRows.forEach(row => {
        const tr = node("tr");
        cfg.columns.forEach(([field]) => {
          const td = node("td"); const value = valueOf(row, field);
          if (field === "status" || field === "is_active") td.append(statusCell(value));
          else td.textContent = value;
          tr.append(td);
        });
        if (cfg.detail) {
          const td = node("td");
          const open = node("a", { class: "link-btn", href: `${pageUrl(cfg.detail)}?id=${row.id}` }, "View details");
          td.append(open); tr.append(td);
        }
        if (cfg.pdf) {
          const td = node("td");
          const pdf = node("button", { class: "link-btn", type: "button" }, "Open PDF");
          pdf.addEventListener("click", () => downloadPdf(`${cfg.endpoint}${row.id}/pdf/`, `${String(row.number || "invoice").replaceAll("/", "-")}.pdf`));
          td.append(pdf); tr.append(td);
        }
        if (["purchase-orders", "orders", "quotations"].includes(page)) {
          const td = node("td"); const role = (auth.user() || {}).role;
          if (page === "purchase-orders" && ["super_admin", "accounts_stock"].includes(role)) {
            if (row.status === "draft") {
              const mark = node("button", { class: "btn small", type: "button" }, "Mark ordered");
              mark.addEventListener("click", async () => {
                const changed = await request(`/inventory/purchase-orders/${row.id}/mark-ordered/`, { method: "POST", body: "{}" });
                if (!changed.ok) toast(errorText(changed.data), true);
                else { toast("Purchase order marked as ordered."); load(currentPage); }
              }); td.append(mark);
            } else if (["ordered", "partially_received"].includes(row.status)) {
              td.append(node("a", { class: "btn small primary", href: `${pageUrl("receive-goods")}?po=${row.id}` }, "Receive goods"));
            }
          }
          if (page === "orders") {
            if (row.status === "draft" && SALES_ROLES.has(role)) {
              const confirm = node("button", { class: "btn small", type: "button" }, "Confirm order");
              confirm.addEventListener("click", async () => {
                const changed = await request(`/sales/orders/${row.id}/confirm/`, { method: "POST", body: "{}" });
                if (!changed.ok) toast(errorText(changed.data), true);
                else { toast("Sales order confirmed."); load(currentPage); }
              }); td.append(confirm);
            } else if (["confirmed", "partially_invoiced"].includes(row.status) && canAccessPage("invoice-builder", role)) {
              td.append(node("a", { class: "btn small primary", href: `${pageUrl("invoice-builder")}?order=${row.id}` }, "Issue invoice"));
            }
          }
          if (page === "quotations" && SALES_ROLES.has(role)) {
            const runAction = async (action, label) => {
              const changed = await request(`/sales/quotations/${row.id}/${action}/`, { method: "POST", body: "{}" });
              if (!changed.ok) toast(errorText(changed.data), true);
              else { toast(label); load(currentPage); }
            };
            if (row.status === "draft") {
              const sent = node("button", { class: "btn small", type: "button" }, "Mark sent");
              sent.addEventListener("click", () => runAction("mark-sent", "Quotation marked as sent.")); td.append(sent);
            } else if (row.status === "sent") {
              const accept = node("button", { class: "btn small primary", type: "button" }, "Accept");
              const reject = node("button", { class: "btn small", type: "button" }, "Reject");
              accept.addEventListener("click", () => runAction("accept", "Quotation accepted."));
              reject.addEventListener("click", () => runAction("reject", "Quotation rejected.")); td.append(accept, reject);
            } else if (row.status === "accepted") {
              const convert = node("button", { class: "btn small primary", type: "button" }, "Create order");
              convert.addEventListener("click", async () => {
                const changed = await request(`/sales/quotations/${row.id}/convert-to-order/`, { method: "POST", body: "{}" });
                if (!changed.ok) toast(errorText(changed.data), true);
                else { toast(`Sales order ${changed.data.number} created.`); location.href = pageUrl("orders"); }
              }); td.append(convert);
            }
          }
          tr.append(td);
        }
        tbody.append(tr);
      });
      table.append(thead, tbody); host.replaceChildren(table);
    }
    prev.addEventListener("click", () => load(currentPage - 1));
    next.addEventListener("click", () => load(currentPage + 1));
    refresh.addEventListener("click", () => load(currentPage));
    let timer; search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load(1), 250); });
    await load(1);
  }
  async function downloadPdf(path, filename) {
    const result = await request(path, {}, false);
    if (!result.ok) { toast(errorText(result.data), true); return; }
    const blob = new Blob([result.data], { type: "application/pdf" });
    const url = URL.createObjectURL(blob); const a = node("a", { href: url, download: filename }); document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  }
  const forms = {
    "lead-form": { title: "New Lead", endpoint: "/crm/leads/", back: "leads", fields: [["name", "Full name", "text", true], ["phone", "Phone", "tel"], ["email", "Email", "email"], ["company_name", "Company", "text"], ["source", "Lead source", "select"], ["status", "Status", "select", false, ["new", "contacted", "qualified", "proposal", "won", "lost"]], ["priority", "Priority", "select", false, ["low", "normal", "high", "urgent"]], ["notes", "Notes", "textarea"]] },
    "customer-form": { title: "New Customer", endpoint: "/crm/customers/", back: "customers", fields: [["name", "Customer name", "text", true], ["kind", "Customer type", "select", true, ["individual", "business"]], ["company", "Company", "select"], ["phone", "Phone", "tel"], ["email", "Email", "email"], ["gstin", "GSTIN", "text"], ["state_code", "GST state code", "text"], ["billing_address", "Billing address", "textarea"], ["shipping_address", "Shipping address", "textarea"], ["notes", "Notes", "textarea"]] },
    "product-form": { title: "New Product", endpoint: "/catalog/products/", back: "products", fields: [["sku", "SKU", "text", true], ["name", "Product name", "text", true], ["hsn_sac", "HSN / SAC", "text"], ["unit", "Unit", "text"], ["tax_treatment", "Tax treatment", "select", true, ["taxable", "exempt", "nil", "non_gst"]], ["tax_rate", "GST rate (%)", "number"], ["selling_price", "Selling price", "number"], ["purchase_cost", "Purchase cost", "number"], ["serialized", "Serialized (true/false)", "select", true, ["false", "true"]], ["reorder_level", "Reorder level", "number"]] },
    "supplier-form": { title: "New Supplier", endpoint: "/inventory/suppliers/", back: "suppliers", fields: [["name", "Supplier name", "text", true], ["contact_person", "Contact person", "text"], ["phone", "Phone", "tel"], ["email", "Email", "email"], ["gstin", "GSTIN", "text"], ["state_code", "State code", "text"], ["address", "Address", "textarea"]] }
  };
  function duplicateDialog(matches, allowCustomerLink = true) {
    return new Promise(resolve => {
      const backdrop = node("div", { class: "modal-backdrop", role: "presentation" });
      const dialog = node("section", { class: "modal-card", role: "dialog", "aria-modal": "true", "aria-labelledby": "duplicate-title" });
      dialog.append(node("div", { class: "modal-kicker" }, "Duplicate check"));
      dialog.append(node("h2", { id: "duplicate-title" }, "Possible matching records found"));
      dialog.append(node("p", { class: "muted" }, "The phone number or email matches an existing lead or customer. Review the records before continuing."));
      const list = node("div", { class: "duplicate-list" });
      (matches.customers || []).forEach(customer => {
        const row = node("div", { class: "duplicate-row" });
        const details = node("div");
        details.append(node("strong", {}, customer.name || "Customer"), node("span", {}, [customer.phone, customer.email].filter(Boolean).join(" · ") || "No contact details"));
        if (allowCustomerLink) {
          const link = node("button", { class: "btn primary", type: "button" }, "Link this customer");
          link.addEventListener("click", () => finish({ customerId: customer.id }));
          row.append(details, link);
        } else {
          row.append(details, node("span", { class: "status" }, "Existing customer"));
        }
        list.append(row);
      });
      (matches.leads || []).forEach(lead => {
        const row = node("div", { class: "duplicate-row" });
        const details = node("div");
        details.append(node("strong", {}, `${lead.name || "Lead"} · Existing lead`), node("span", {}, [lead.phone, lead.email].filter(Boolean).join(" · ") || "No contact details"));
        row.append(details, node("span", { class: "status" }, "Review")); list.append(row);
      });
      if (!list.children.length) list.append(node("p", { class: "muted" }, "No matching records found."));
      dialog.append(list);
      const actions = node("div", { class: "modal-actions" });
      const cancel = node("button", { class: "btn", type: "button" }, "Cancel");
      const create = node("button", { class: "btn", type: "button" }, "Create separate record");
      cancel.addEventListener("click", () => finish(null));
      create.addEventListener("click", () => finish({ customerId: null }));
      actions.append(cancel, create); dialog.append(actions); backdrop.append(dialog); document.body.append(backdrop);
      function finish(value) { backdrop.remove(); resolve(value); }
      backdrop.addEventListener("click", event => { if (event.target === backdrop) finish(null); });
      cancel.focus();
    });
  }
  async function findDuplicates(data) {
    const phone = String(data.phone || "").trim();
    const email = String(data.email || "").trim();
    if (!phone && !email) return null;
    const query = new URLSearchParams();
    if (phone) query.set("phone", phone);
    if (email) query.set("email", email);
    const result = await request(`/crm/leads/duplicates/?${query.toString()}`);
    if (!result.ok) throw new Error(errorText(result.data));
    const matches = result.data || {};
    return ((matches.leads || []).length || (matches.customers || []).length) ? matches : null;
  }
  async function renderForm(page, root) {
    const cfg = forms[page]; pageHead(root, cfg.title, "Enter the details below. The API validates and stores the record.");
    const user = auth.user() || {}; const extraOptions = {};
    try {
      if (page === "lead-form") extraOptions.source = await fetchRows("/crm/lead-sources/");
      if (page === "customer-form") extraOptions.company = await fetchRows("/crm/companies/");
      if (page === "lead-form" && ["super_admin", "manager"].includes(user.role)) extraOptions.assigned_to = await fetchRows("/directory/users/?role=sales_1,sales_2");
    } catch (error) { root.append(node("div", { class: "card error" }, `Lookup data could not load: ${error.message}`)); return; }
    const fieldSpecs = cfg.fields.slice();
    if (extraOptions.assigned_to) fieldSpecs.push(["assigned_to", "Assign to salesperson", "select"]);
    const panel = node("section", { class: "card" }); const form = node("form"); const grid = node("div", { class: "form-grid" });
    fieldSpecs.forEach(([name, label, type, required, options]) => {
      const wrap = node("div", { class: "field" + (type === "textarea" ? " full" : "") }); wrap.append(node("label", { for: `f-${name}` }, label + (required ? " *" : "")));
      let input;
      if (type === "select") {
        input = node("select", { id: `f-${name}`, name });
        input.append(node("option", { value: "" }, "Choose…"));
        const dynamic = extraOptions[name];
        if (dynamic) dynamic.forEach(option => input.append(node("option", { value: option.id }, option.name || option.title || option.username || String(option.id))));
        else (options || []).forEach(opt => input.append(node("option", { value: opt }, opt.replaceAll("_", " "))));
        if (name === "priority") input.value = "normal";
      } else if (type === "textarea") input = node("textarea", { id: `f-${name}`, name });
      else input = node("input", { id: `f-${name}`, name, type: type || "text", step: type === "number" ? "0.01" : undefined });
      if (required) input.required = true; if (type === "number") input.value = name === "tax_rate" ? "18.00" : "0";
      wrap.append(input); grid.append(wrap);
    });
    const info = node("div", { class: "notice full" }, "This static UI sends data to the authenticated Django REST API. Backend permissions and validation remain authoritative."); grid.append(info);
    const actions = node("div", { class: "form-actions full" }); actions.append(node("a", { class: "btn", href: pageUrl(cfg.back) }, "Cancel"), node("button", { class: "btn primary", type: "submit" }, "Save"));
    form.append(grid, actions); form.addEventListener("submit", async event => {
      event.preventDefault(); const data = {};
      fieldSpecs.forEach(([name, , type]) => {
        const raw = form.elements[name]?.value;
        if (raw !== undefined && raw !== "") data[name] = type === "number" ? Number(raw) : ["serialized"].includes(name) ? raw === "true" : ["source", "company", "assigned_to"].includes(name) ? Number(raw) : raw;
      });
      const save = async payload => {
        const result = await request(cfg.endpoint, { method: "POST", body: JSON.stringify(payload) });
        if (!result.ok) { toast(errorText(result.data), true); return; }
        toast("Record saved successfully."); location.href = pageUrl(cfg.back);
      };
      if (page === "lead-form" || page === "customer-form") {
        try {
          const duplicates = await findDuplicates(data);
          if (duplicates) {
            const choice = await duplicateDialog(duplicates, page === "lead-form");
            if (!choice) return;
            if (page === "lead-form" && choice.customerId) data.customer = choice.customerId;
          }
        } catch (error) { toast(`Duplicate check failed: ${error.message}`, true); return; }
      }
      await save(data);
    }); panel.append(form); root.append(panel);
  }
  async function fetchRows(path) {
    const rows = [];
    let next = path + (path.includes("?") ? "&" : "?") + "page_size=200";
    let pages = 0;
    while (next && pages < 5) {
      const result = await request(next);
      if (!result.ok) throw new Error(errorText(result.data));
      if (Array.isArray(result.data)) return result.data;
      rows.push(...(result.data.results || []));
      next = result.data.next || null;
      pages += 1;
    }
    if (next) throw new Error("This lookup contains more than 1,000 records. Narrow the list/search before continuing.");
    return rows;
  }
  function formField(label, control, full = false) {
    const wrap = node("div", { class: `field${full ? " full" : ""}` });
    wrap.append(node("label", {}, label), control);
    return wrap;
  }
  function addProductLineEditor(host, products, defaults = {}) {
    const tableBox = node("div", { class: "table-wrap" });
    const table = node("table");
    const head = node("thead"); const header = node("tr");
    ["Product", "Quantity", defaults.purchase ? "Unit cost" : "Unit price", "GST %", ""].forEach(label => header.append(node("th", {}, label)));
    head.append(header); const body = node("tbody"); table.append(head, body); tableBox.append(table); host.append(tableBox);
    function addRow() {
      const tr = node("tr"); const productSelect = node("select", { required: "required" });
      productSelect.append(node("option", { value: "" }, "Choose product…"));
      products.forEach(product => productSelect.append(node("option", { value: product.id }, `${product.sku} — ${product.name}`)));
      const qty = node("input", { type: "number", min: 1, step: 1, value: "1", required: "required" });
      const price = node("input", { type: "number", min: 0, step: "0.01", value: "0.00", required: "required" });
      const rate = node("input", { type: "number", min: 0, max: 100, step: "0.01", value: "18.00" });
      const initial = node("td"); initial.append(productSelect); tr.append(initial);
      [qty, price, rate].forEach(control => { const td = node("td"); td.append(control); tr.append(td); });
      const removeCell = node("td"); const remove = node("button", { type: "button", class: "btn danger small" }, "Remove");
      remove.addEventListener("click", () => { if (body.children.length > 1) tr.remove(); });
      removeCell.append(remove); tr.append(removeCell); body.append(tr);
      productSelect.addEventListener("change", () => {
        const product = products.find(item => String(item.id) === productSelect.value);
        if (!product) return;
        price.value = String(defaults.purchase ? product.purchase_cost || 0 : product.selling_price || 0);
        rate.value = String(product.tax_rate || 0);
      });
    }
    addRow();
    const add = node("button", { type: "button", class: "btn" }, "+ Add line");
    add.addEventListener("click", addRow); host.append(add);
    return () => Array.from(body.querySelectorAll("tr")).map(tr => ({
      product: Number(tr.querySelector("select").value),
      quantity: Number(tr.querySelectorAll("input")[0].value),
      price: Number(tr.querySelectorAll("input")[1].value),
      tax_rate: Number(tr.querySelectorAll("input")[2].value || 0)
    })).filter(row => row.product && row.quantity > 0);
  }
  async function renderPurchaseOrderForm(root) {
    pageHead(root, "New Purchase Order", "Create a supplier purchase order. Goods are added to stock only when received.");
    let suppliers, products;
    try { [suppliers, products] = await Promise.all([fetchRows("/inventory/suppliers/"), fetchRows("/catalog/products/")]); }
    catch (error) { root.append(node("div", { class: "card error" }, error.message)); return; }
    const panel = node("section", { class: "card" }); const form = node("form"); const grid = node("div", { class: "form-grid" });
    const supplier = node("select", { required: "required" }); supplier.append(node("option", { value: "" }, "Choose supplier…"));
    suppliers.filter(x => x.is_active !== false).forEach(x => supplier.append(node("option", { value: x.id }, x.name)));
    const date = node("input", { type: "date", required: "required", value: new Date().toISOString().slice(0, 10) });
    const expected = node("input", { type: "date" }); const notes = node("textarea");
    grid.append(formField("Supplier *", supplier), formField("Order date *", date), formField("Expected delivery", expected), formField("Notes", notes, true));
    const lines = node("div", { class: "field full" }); lines.append(node("label", {}, "Purchase order lines")); const lineHost = node("div"); lines.append(lineHost); grid.append(lines);
    const collect = addProductLineEditor(lineHost, products, { purchase: true });
    const actions = node("div", { class: "form-actions full" }); actions.append(node("a", { class: "btn", href: pageUrl("purchase-orders") }, "Cancel"), node("button", { class: "btn primary", type: "submit" }, "Save draft PO"));
    form.append(grid, actions); panel.append(form); root.append(panel);
    form.addEventListener("submit", async event => {
      event.preventDefault(); const rows = collect();
      if (!supplier.value || !rows.length) { toast("Choose a supplier and add at least one valid product line.", true); return; }
      const result = await request("/inventory/purchase-orders/", { method: "POST", body: JSON.stringify({ supplier: Number(supplier.value), order_date: date.value, expected_date: expected.value || null, notes: notes.value.trim(), lines: rows.map(r => ({ product: r.product, quantity: r.quantity, unit_cost: r.price, tax_rate: r.tax_rate })) }) });
      if (!result.ok) { toast(errorText(result.data), true); return; }
      toast(`Purchase order ${result.data.number} saved as draft.`); location.href = pageUrl("purchase-orders");
    });
  }
  async function renderGoodsReceiptForm(root) {
    pageHead(root, "Receive Goods", "Receive a delivery against an ordered purchase order and enter each serial number when required.");
    let orders;
    try { orders = await fetchRows("/inventory/purchase-orders/"); }
    catch (error) { root.append(node("div", { class: "card error" }, error.message)); return; }
    orders = orders.filter(po => ["ordered", "partially_received"].includes(po.status));
    const panel = node("section", { class: "card" }); const wrap = node("div", { class: "field" }); wrap.append(node("label", {}, "Purchase order"));
    const select = node("select", { required: "required" }); select.append(node("option", { value: "" }, "Choose an ordered PO…"));
    orders.forEach(po => select.append(node("option", { value: po.id }, `${po.number} — ${po.supplier_name || "Supplier"} (${po.status})`)));
    const ref = node("input", { placeholder: "Supplier delivery note / reference" }); const notes = node("textarea", { placeholder: "Receiving notes" });
    wrap.append(select); panel.append(wrap, formField("Reference", ref), formField("Notes", notes, true));
    const linesHost = node("div"); panel.append(linesHost);
    const submit = node("button", { class: "btn primary", type: "button", disabled: "disabled" }, "Receive goods");
    const actions = node("div", { class: "form-actions" }); actions.append(node("a", { class: "btn", href: pageUrl("receipts") }, "Cancel"), submit); panel.append(actions); root.append(panel);
    const requested = new URLSearchParams(location.search).get("po"); if (requested && orders.some(po => String(po.id) === requested)) select.value = requested;
    let receiveRows = [];
    async function loadOrder() {
      linesHost.replaceChildren(); receiveRows = []; submit.disabled = true;
      if (!select.value) return;
      const detail = await request(`/inventory/purchase-orders/${select.value}/`);
      if (!detail.ok) { toast(errorText(detail.data), true); return; }
      const productIds = [...new Set((detail.data.lines || []).map(line => line.product))];
      const productRows = await Promise.all(productIds.map(id => request(`/catalog/products/${id}/`)));
      const productsById = new Map(productRows.filter(x => x.ok).map(x => [x.data.id, x.data]));
      const tableBox = node("div", { class: "table-wrap" }); const table = node("table");
      const head = node("thead"); const hr = node("tr"); ["Product", "Ordered", "Received", "Remaining", "Receive now", "Serial numbers (one per line)"].forEach(x => hr.append(node("th", {}, x))); head.append(hr); const body = node("tbody");
      for (const line of detail.data.lines || []) {
        const product = productsById.get(line.product) || {}; const remaining = Number(line.quantity) - Number(line.received_quantity || 0);
        if (remaining <= 0) continue;
        const tr = node("tr"); tr.append(node("td", {}, `${product.sku || ""} — ${product.name || `Product ${line.product}`}`), node("td", {}, line.quantity), node("td", {}, line.received_quantity || 0), node("td", {}, remaining));
        const qty = node("input", { type: "number", min: 0, max: remaining, step: 1, value: "0", style: "width:90px" }); const serials = node("textarea", { placeholder: "SN-001\nSN-002", rows: 2, style: "min-width:190px" });
        const qtyCell = node("td"); qtyCell.append(qty); tr.append(qtyCell);
        const serialCell = node("td");
        if (product.serialized) serialCell.append(serials, node("div", { class: "muted" }, "Enter exactly one serial for each unit received."));
        else serialCell.append(node("span", { class: "muted" }, "Not a serialized product"));
        tr.append(serialCell); body.append(tr);
        receiveRows.push({ purchase_order_line: line.id, product, qty, serials });
      }
      table.append(head, body); tableBox.append(table); linesHost.append(tableBox);
      if (!receiveRows.length) linesHost.append(node("div", { class: "notice" }, "There are no outstanding quantities on this purchase order."));
      submit.disabled = !receiveRows.length;
    }
    select.addEventListener("change", loadOrder); if (select.value) await loadOrder();
    submit.addEventListener("click", async () => {
      const lines = []; const serialMap = {}; let hasLine = false;
      for (const row of receiveRows) {
        const quantity = Number(row.qty.value || 0);
        if (quantity < 0 || quantity > Number(row.qty.max)) { toast("Receiving quantity is outside the remaining quantity.", true); return; }
        if (!quantity) continue;
        hasLine = true; lines.push({ purchase_order_line: row.purchase_order_line, quantity });
        if (row.product.serialized) {
          const serials = row.serials.value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
          if (serials.length !== quantity) { toast(`Enter exactly ${quantity} serial number(s) for ${row.product.sku}.`, true); return; }
          serialMap[String(row.purchase_order_line)] = serials;
        }
      }
      if (!hasLine) { toast("Enter a quantity for at least one line.", true); return; }
      const result = await request("/inventory/receipts/", { method: "POST", body: JSON.stringify({ purchase_order: Number(select.value), reference: ref.value.trim(), notes: notes.value.trim(), lines, serials: serialMap }) });
      if (!result.ok) { toast(errorText(result.data), true); return; }
      toast(`Goods receipt ${result.data.number} created.`); location.href = pageUrl("receipts");
    });
  }
  async function renderSalesDocumentForm(root, kind) {
    const isOrder = kind === "order"; const title = isOrder ? "New Sales Order" : "New Quotation";
    pageHead(root, title, isOrder ? "Create a sales order for a customer. Confirm the order before issuing invoices." : "Prepare a customer quotation with product-level pricing and GST rates.");
    let customers, products;
    try { [customers, products] = await Promise.all([fetchRows("/crm/customers/"), fetchRows("/catalog/products/")]); }
    catch (error) { root.append(node("div", { class: "card error" }, error.message)); return; }
    const panel = node("section", { class: "card" }); const form = node("form"); const grid = node("div", { class: "form-grid" });
    const customer = node("select", { required: "required" }); customer.append(node("option", { value: "" }, "Choose customer…")); customers.forEach(x => customer.append(node("option", { value: x.id }, x.name)));
    const date = node("input", { type: "date", required: "required", value: new Date().toISOString().slice(0, 10) });
    grid.append(formField("Customer *", customer), formField(isOrder ? "Order date *" : "Issue date *", date));
    if (isOrder) {
      const supply = node("select"); [["counter", "Customer collects at shop"], ["delivery", "Deliver to customer"]].forEach(([v, l]) => supply.append(node("option", { value: v }, l)));
      const state = node("input", { placeholder: "Two-digit GST state code (delivery only)", maxLength: 2 });
      grid.append(formField("Supply mode", supply), formField("Ship-to state code", state));
      const notes = node("textarea"); grid.append(formField("Notes", notes, true));
      var orderState = state; var supplyMode = supply; var orderNotes = notes;
    } else {
      const valid = node("input", { type: "date" }); grid.append(formField("Valid until", valid)); var validUntil = valid;
      const notes = node("textarea"); grid.append(formField("Notes", notes, true)); var quoteNotes = notes;
    }
    const lines = node("div", { class: "field full" }); lines.append(node("label", {}, "Items")); const lineHost = node("div"); lines.append(lineHost); grid.append(lines);
    const collect = addProductLineEditor(lineHost, products, { purchase: false });
    const actions = node("div", { class: "form-actions full" }); actions.append(node("a", { class: "btn", href: pageUrl(isOrder ? "orders" : "quotations") }, "Cancel"), node("button", { class: "btn primary", type: "submit" }, isOrder ? "Save draft order" : "Save quotation"));
    form.append(grid, actions); panel.append(form); root.append(panel);
    form.addEventListener("submit", async event => {
      event.preventDefault(); const rows = collect();
      if (!customer.value || !rows.length) { toast("Choose a customer and add at least one valid item.", true); return; }
      const body = { customer: Number(customer.value), lines: rows.map(r => ({ product: r.product, quantity: r.quantity, unit_price: r.price, tax_rate: r.tax_rate })), notes: isOrder ? orderNotes.value.trim() : quoteNotes.value.trim() };
      if (isOrder) { body.order_date = date.value; body.supply_mode = supplyMode.value; body.ship_to_state_code = orderState.value.trim(); }
      else { body.issue_date = date.value; body.valid_until = validUntil.value || null; }
      const result = await request(isOrder ? "/sales/orders/" : "/sales/quotations/", { method: "POST", body: JSON.stringify(body) });
      if (!result.ok) { toast(errorText(result.data), true); return; }
      toast(`${isOrder ? "Sales order" : "Quotation"} ${result.data.number} saved.`); location.href = pageUrl(isOrder ? "orders" : "quotations");
    });
  }
  async function renderPaymentForm(root) {
    pageHead(root, "Record Payment", "Record a customer receipt and optionally allocate it to an issued invoice.");
    let customers, invoices;
    try { [customers, invoices] = await Promise.all([fetchRows("/crm/customers/"), fetchRows("/sales/invoices/")]); }
    catch (error) { root.append(node("div", { class: "card error" }, error.message)); return; }
    const panel = node("section", { class: "card" }); const form = node("form"); const grid = node("div", { class: "form-grid" });
    const customer = node("select", { required: "required" }); customer.append(node("option", { value: "" }, "Choose customer…")); customers.forEach(x => customer.append(node("option", { value: x.id }, x.name)));
    const date = node("input", { type: "date", required: "required", value: new Date().toISOString().slice(0, 10) });
    const amount = node("input", { type: "number", min: "0.01", step: "0.01", required: "required" });
    const method = node("select"); [["cash", "Cash"], ["upi", "UPI"], ["bank", "Bank transfer"], ["card", "Card"], ["cheque", "Cheque"]].forEach(([v,l]) => method.append(node("option", { value: v }, l)));
    const reference = node("input", { placeholder: "Transaction / UTR reference" }); const notes = node("textarea");
    const invoice = node("select"); invoice.append(node("option", { value: "" }, "Leave unallocated / choose invoice…"));
    const allocation = node("input", { type: "number", min: "0", step: "0.01", placeholder: "Amount to allocate" });
    const invoiceRows = invoices.filter(x => !["paid", "cancelled"].includes(x.status));
    function updateInvoices() { invoice.replaceChildren(node("option", { value: "" }, "Leave unallocated / choose invoice…")); invoiceRows.filter(x => String(x.customer) === customer.value).forEach(x => invoice.append(node("option", { value: x.id }, `${x.number} — balance ${money(x.balance_due ?? x.grand_total)}`))); }
    customer.addEventListener("change", updateInvoices);
    grid.append(formField("Customer *", customer), formField("Payment date *", date), formField("Amount (₹) *", amount), formField("Method", method), formField("Reference", reference), formField("Invoice allocation", invoice), formField("Allocation amount (₹)", allocation), formField("Notes", notes, true));
    const actions = node("div", { class: "form-actions full" }); actions.append(node("a", { class: "btn", href: pageUrl("payments") }, "Cancel"), node("button", { class: "btn primary", type: "submit" }, "Record payment")); form.append(grid, actions); panel.append(form); root.append(panel);
    form.addEventListener("submit", async event => {
      event.preventDefault(); const value = Number(amount.value || 0); const allocationValue = Number(allocation.value || 0);
      if (!customer.value || value <= 0 || allocationValue < 0 || allocationValue > value || (invoice.value && allocationValue <= 0)) { toast("Check the customer, amount and optional invoice allocation.", true); return; }
      const body = { customer: Number(customer.value), amount: value, method: method.value, payment_date: date.value, reference: reference.value.trim(), notes: notes.value.trim(), allocations: invoice.value ? [{ invoice: Number(invoice.value), amount: allocationValue }] : [] };
      const result = await request("/sales/payments/", { method: "POST", body: JSON.stringify(body) });
      if (!result.ok) { toast(errorText(result.data), true); return; }
      toast(`Payment ${result.data.number} recorded.`); location.href = pageUrl("payments");
    });
  }
  async function renderDashboard(root) {
    pageHead(root, "Dashboard", "Your Sree Computers business overview.");
    const result = await request("/dashboard/");
    if (!result.ok) { root.append(node("div", { class: "card error" }, errorText(result.data))); return; }
    const cards = result.data.cards || {}; const grid = node("div", { class: "grid cards" });
    const labels = [["leads", "Visible leads"], ["leads_added_this_month", "Leads this month"], ["invoices_this_month", "Invoices this month"], ["invoice_value_this_month", "Invoice value this month"], ["customers", "Active customers"], ["serialized_units_available", "Serialized units available"], ["stock_movements_recorded", "Stock movements"]];
    labels.filter(([key]) => cards[key] !== undefined).forEach(([key, label]) => { const card = node("div", { class: "card" }); card.append(node("div", { class: "kpi-label" }, label), node("div", { class: "kpi-value" }, key.includes("value") ? money(cards[key]) : String(cards[key])), node("div", { class: "kpi-note" }, "From authorized records")); grid.append(card); });
    root.append(grid);
    const box = node("section", { class: "card" }); box.append(node("h2", { class: "panel-title" }, "Quick access")); const links = node("div", { class: "report-grid" });
    [["Create lead", "lead-form"], ["View customers", "customers"], ["Products", "products"], ["Invoices", "invoices"], ["Reports", "reports"], ["Business settings", "settings"]].filter(([, href]) => canAccessPage(href, (auth.user() || {}).role)).forEach(([label, href]) => { const a = node("a", { class: "report-link", href: pageUrl(href) }); a.append(node("strong", {}, label), node("span", {}, "Open module →")); links.append(a); }); box.append(links); root.append(box);
  }
  async function renderReports(root) {
    pageHead(root, "Reports", "Open the reports your role is permitted to access.");
    const result = await request("/reports/");
    if (!result.ok) { root.append(node("div", { class: "card error" }, errorText(result.data))); return; }
    const grid = node("div", { class: "report-grid" });
    (Array.isArray(result.data) ? result.data : []).forEach(report => { const a = node("a", { class: "report-link", href: `${pageUrl("report-viewer")}?slug=${encodeURIComponent(report.slug)}` }); a.append(node("strong", {}, report.title), node("span", {}, "View data, filter dates and export CSV →")); grid.append(a); });
    if (!grid.children.length) grid.append(node("div", { class: "card empty" }, "No reports are available for this role.")); root.append(grid);
  }
  async function renderReportViewer(root) {
    const slug = new URLSearchParams(location.search).get("slug") || "sales";
    const title = slug.replaceAll("-", " ").replace(/\b\w/g, c => c.toUpperCase());
    pageHead(root, title, "Choose a date range, review the summary and export the authorized report.");
    const panel = node("section", { class: "card" }); const toolbar = node("div", { class: "toolbar" });
    const from = node("input", { class: "date-input", type: "date" }); const to = node("input", { class: "date-input", type: "date" });
    const today = new Date(); const first = new Date(today.getFullYear(), today.getMonth(), 1); const iso = d => d.toISOString().slice(0, 10); from.value = iso(first); to.value = iso(today);
    const apply = node("button", { class: "btn primary", type: "button" }, "Apply filters"); const csv = node("button", { class: "btn", type: "button" }, "Export CSV"); const print = node("button", { class: "btn", type: "button" }, "Print report"); toolbar.append(from, to, apply, csv, print); panel.append(toolbar); root.append(panel);
    const output = node("div"); root.append(output);
    let payload;
    async function load() {
      output.replaceChildren(node("div", { class: "card loading" }, "Loading report…"));
      const query = `?from=${encodeURIComponent(from.value)}&to=${encodeURIComponent(to.value)}`;
      const res = await request(`/reports/${encodeURIComponent(slug)}/${query}`);
      if (!res.ok) { output.replaceChildren(node("div", { class: "card error" }, errorText(res.data))); return; }
      payload = res.data; output.replaceChildren();
      const summary = payload.summary || {}; const cards = node("div", { class: "grid cards" });
      Object.entries(summary).forEach(([key, value]) => { const c = node("div", { class: "card" }); c.append(node("div", { class: "kpi-label" }, key.replaceAll("_", " ")), node("div", { class: "kpi-value" }, typeof value === "string" && /^-?\d+\.\d{2}$/.test(value) ? money(value) : String(value)), node("div", { class: "kpi-note" }, "Report summary")); cards.append(c); });
      if (cards.children.length) output.append(cards);
      Object.entries(payload).filter(([key, value]) => Array.isArray(value) && value.length && typeof value[0] === "object").forEach(([key, rows]) => {
        const section = node("section", { class: "card", style: "margin-top:15px" }); section.append(node("h2", { class: "panel-title" }, key.replaceAll("_", " ")));
        const tableBox = node("div", { class: "table-wrap" }); const table = node("table"); const headers = Object.keys(rows[0]); const thead = node("thead"); const trh = node("tr"); headers.forEach(h => trh.append(node("th", {}, h.replaceAll("_", " ")))); thead.append(trh); const tbody = node("tbody");
        rows.forEach(row => { const tr = node("tr"); headers.forEach(h => tr.append(node("td", {}, valueOf(row, h)))); tbody.append(tr); }); table.append(thead, tbody); tableBox.append(table); section.append(tableBox); output.append(section);
      });
      if (payload.note) output.append(node("div", { class: "notice warn" }, payload.note));
    }
    apply.addEventListener("click", load);
    print.addEventListener("click", () => window.print());
    csv.addEventListener("click", async () => {
      const res = await request(`/reports/${encodeURIComponent(slug)}/?from=${encodeURIComponent(from.value)}&to=${encodeURIComponent(to.value)}&export=csv`, {}, false);
      if (!res.ok) { toast(errorText(res.data), true); return; }
      const blob = new Blob([res.data], { type: "text/csv;charset=utf-8" }); const url = URL.createObjectURL(blob); const a = node("a", { href: url, download: `${slug}-${from.value}-${to.value}.csv` }); document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    }); await load();
  }
  async function renderInvoiceBuilder(root) {
    pageHead(root, "Invoice Builder", "Issue an invoice from a confirmed sales order and select exact serial-numbered units.");
    const panel = node("section", { class: "card" });
    const orderWrap = node("div", { class: "field" }); orderWrap.append(node("label", {}, "Sales order"));
    const orderSelect = node("select"); orderSelect.append(node("option", { value: "" }, "Choose a confirmed order…")); orderWrap.append(orderSelect); panel.append(orderWrap);
    const notice = node("div", { class: "notice" }, "Only confirmed or partially invoiced orders can be invoiced. Serialized product lines require selecting the exact available units."); panel.append(notice);
    const linesHost = node("div"); panel.append(linesHost);
    const issue = node("button", { class: "btn primary", type: "button", disabled: "disabled" }, "Issue Invoice");
    const actions = node("div", { class: "form-actions" }); actions.append(node("a", { class: "btn", href: pageUrl("orders") }, "Back to orders"), issue); panel.append(actions); root.append(panel);
    const ordersRes = await request("/sales/orders/");
    if (!ordersRes.ok) { toast(errorText(ordersRes.data), true); return; }
    const orders = Array.isArray(ordersRes.data) ? ordersRes.data : ordersRes.data.results || [];
    orders.filter(order => ["confirmed", "partially_invoiced"].includes(order.status)).forEach(order => orderSelect.append(node("option", { value: order.id }, `${order.number} — ${order.customer_name || `Customer ${order.customer}`} (${order.status})`)));
    const requestedOrder = new URLSearchParams(location.search).get("order");
    if (requestedOrder && orders.some(order => String(order.id) === requestedOrder)) { orderSelect.value = requestedOrder; }
    let activeLines = [];
    orderSelect.addEventListener("change", async () => {
      linesHost.replaceChildren(); issue.disabled = true; activeLines = [];
      const id = orderSelect.value; if (!id) return;
      const detail = await request(`/sales/orders/${id}/`);
      if (!detail.ok) { toast(errorText(detail.data), true); return; }
      for (const line of (detail.data.lines || [])) {
        const productRes = await request(`/catalog/products/${line.product}/`);
        const product = productRes.ok ? productRes.data : {};
        const row = { order_line: line.id, product, orderQuantity: line.quantity - (line.invoiced_quantity || 0) };
        if (product.serialized) {
          const unitRes = await request(`/inventory/stock/units/?product=${line.product}&status=available`);
          row.units = unitRes.ok ? (Array.isArray(unitRes.data) ? unitRes.data : unitRes.data.results || []) : [];
        }
        activeLines.push(row);
      }
      const tableBox = node("div", { class: "table-wrap", style: "margin-top:16px" }); const table = node("table");
      const thead = node("thead"); const hr = node("tr"); ["Product", "Remaining", "Invoice quantity", "Serial units"].forEach(label => hr.append(node("th", {}, label))); thead.append(hr); const tbody = node("tbody");
      activeLines.forEach((row, index) => {
        const tr = node("tr"); tr.append(node("td", {}, `${row.product.name || `Product ${row.product.id || ""}`} · ${row.product.sku || ""}`), node("td", {}, row.orderQuantity));
        const qtyCell = node("td"); const qty = node("input", { type: "number", min: 1, max: row.orderQuantity, value: row.orderQuantity, style: "width:85px" }); qtyCell.append(qty); tr.append(qtyCell);
        const serialCell = node("td");
        if (row.product.serialized) {
          const select = node("select", { multiple: "multiple", size: 3, style: "min-width:220px;height:auto" });
          row.units.forEach(unit => select.append(node("option", { value: unit.id }, unit.serial_number)));
          serialCell.append(select, node("div", { class: "muted", style: "font-size:10px" }, `${row.units.length} available · select exactly the invoice quantity`));
          row.serialSelect = select;
        } else serialCell.append(node("span", { class: "muted" }, "Quantity-based stock"));
        qty.addEventListener("input", () => { const max = row.orderQuantity; const value = Math.max(1, Math.min(max, Number(qty.value || 1))); qty.value = String(value); row.quantity = value; });
        row.quantity = row.orderQuantity; row.qtyInput = qty; tr.append(serialCell); tbody.append(tr);
      });
      table.append(thead, tbody); tableBox.append(table); linesHost.append(tableBox); issue.disabled = activeLines.length === 0;
    });
    if (orderSelect.value) orderSelect.dispatchEvent(new Event("change"));
    issue.addEventListener("click", async () => {
      const id = orderSelect.value; if (!id) return;
      const rows = [];
      for (const row of activeLines) {
        const quantity = Number(row.qtyInput.value || 0);
        const unit_ids = row.serialSelect ? Array.from(row.serialSelect.selectedOptions).map(option => Number(option.value)) : [];
        if (row.product.serialized && unit_ids.length !== quantity) { toast(`Select exactly ${quantity} serial unit(s) for ${row.product.sku}.`, true); return; }
        rows.push({ order_line: row.order_line, quantity, unit_ids });
      }
      const result = await request(`/sales/orders/${id}/issue-invoice/`, { method: "POST", body: JSON.stringify({ lines: rows }) });
      if (!result.ok) { toast(errorText(result.data), true); return; }
      toast(`Invoice ${result.data.number || ""} issued.`); location.href = pageUrl("invoices");
    });
  }
  async function renderCreditNoteForm(root) {
    pageHead(root, "Create Credit Note", "Create a credit note against an issued invoice. Quantities cannot exceed previously uncredited units.");
    const panel = node("section", { class: "card" }); const form = node("form"); const grid = node("div", { class: "form-grid" });
    const invoiceWrap = node("div", { class: "field full" }); invoiceWrap.append(node("label", {}, "Invoice")); const invoiceSelect = node("select", { required: "required" }); invoiceSelect.append(node("option", { value: "" }, "Choose invoice…")); invoiceWrap.append(invoiceSelect); grid.append(invoiceWrap);
    const reasonWrap = node("div", { class: "field full" }); reasonWrap.append(node("label", {}, "Reason")); const reason = node("textarea", { required: "required", name: "reason" }); reasonWrap.append(reason); grid.append(reasonWrap);
    const linesHost = node("div", { class: "field full" }); linesHost.append(node("label", {}, "Items to credit")); grid.append(linesHost);
    const actions = node("div", { class: "form-actions full" }); actions.append(node("a", { class: "btn", href: pageUrl("invoices") }, "Cancel"), node("button", { class: "btn primary", type: "submit" }, "Issue credit note")); form.append(grid, actions); panel.append(form); root.append(panel);
    const list = await request("/sales/invoices/"); if (!list.ok) { toast(errorText(list.data), true); return; }
    (Array.isArray(list.data) ? list.data : list.data.results || []).filter(x => x.status !== "cancelled").forEach(x => invoiceSelect.append(node("option", { value: x.id }, `${x.number} — ${x.customer_name} — ${money(x.grand_total)}`)));
    const requestedInvoice = new URLSearchParams(location.search).get("invoice");
    if (requestedInvoice && Array.from(invoiceSelect.options).some(option => option.value === requestedInvoice)) invoiceSelect.value = requestedInvoice;
    let invoiceLines = [];
    invoiceSelect.addEventListener("change", async () => {
      linesHost.replaceChildren(node("label", {}, "Items to credit"));
      const detail = await request(`/sales/invoices/${invoiceSelect.value}/`); if (!detail.ok) { toast(errorText(detail.data), true); return; }
      invoiceLines = detail.data.lines || [];
      invoiceLines.forEach(line => { const wrap = node("div", { class: "summary-row" }); wrap.append(node("span", {}, `${line.product_name} · ${line.sku} · qty ${line.quantity}`)); const qty = node("input", { type: "number", min: 0, max: line.quantity, value: 0, style: "width:90px" }); qty.dataset.lineId = line.id; wrap.append(qty); linesHost.append(wrap); });
    });
    if (invoiceSelect.value) invoiceSelect.dispatchEvent(new Event("change"));
    form.addEventListener("submit", async event => { event.preventDefault(); const rows = Array.from(linesHost.querySelectorAll("input[data-line-id]" )).map(input => ({ invoice_line: Number(input.dataset.lineId), quantity: Number(input.value || 0) })).filter(x => x.quantity > 0); if (!invoiceSelect.value || !rows.length || !reason.value.trim()) { toast("Choose an invoice, enter a reason and select at least one quantity.", true); return; }
      const result = await request(`/sales/invoices/${invoiceSelect.value}/credit-notes/`, { method: "POST", body: JSON.stringify({ reason: reason.value.trim(), lines: rows }) });
      if (!result.ok) { toast(errorText(result.data), true); return; } toast(`Credit note ${result.data.number} issued.`); location.href = pageUrl("credit-notes");
    });
  }
  async function renderInvoiceDetail(root) {
    const id = new URLSearchParams(location.search).get("id");
    if (!id) { root.append(node("div", { class: "card error" }, "Invoice ID is missing.")); return; }
    const result = await request(`/sales/invoices/${encodeURIComponent(id)}/`);
    if (!result.ok) { root.append(node("div", { class: "card error" }, errorText(result.data))); return; }
    const invoice = result.data; const role = (auth.user() || {}).role;
    pageHead(root, `Invoice ${invoice.number}`, `${invoice.customer_name || "Customer"} · Issued ${invoice.issue_date || "—"}`);
    const actionBar = node("div", { class: "actions", style: "margin-bottom:16px;display:flex;gap:8px;flex-wrap:wrap" });
    const pdf = node("button", { class: "btn", type: "button" }, "Download PDF");
    pdf.addEventListener("click", () => downloadPdf(`/sales/invoices/${id}/pdf/`, `${String(invoice.number).replaceAll("/", "-")}.pdf`));
    actionBar.append(pdf);
    if (canAccessPage("credit-note-form", role) && invoice.status !== "cancelled") {
      actionBar.append(node("a", { class: "btn", href: `${pageUrl("credit-note-form")}?invoice=${id}` }, "Create credit note"));
    }
    if (canAccessPage("invoice-builder", role) && invoice.status !== "cancelled" && Number(invoice.amount_paid || 0) === 0 && Number(invoice.amount_credited || 0) === 0) {
      const cancel = node("button", { class: "btn danger", type: "button" }, "Cancel invoice");
      cancel.addEventListener("click", async () => {
        const reason = window.prompt("Enter the invoice cancellation reason (at least 5 characters):");
        if (!reason || reason.trim().length < 5) return;
        if (!window.confirm(`Cancel ${invoice.number}? This will restore its stock quantities/serial units.`)) return;
        const response = await request(`/sales/invoices/${id}/cancel/`, { method: "POST", body: JSON.stringify({ reason: reason.trim() }) });
        if (!response.ok) toast(errorText(response.data), true);
        else { toast("Invoice cancelled and stock restored."); location.reload(); }
      }); actionBar.append(cancel);
    }
    root.append(actionBar);
    const overview = node("section", { class: "grid cards" });
    [["Invoice total", money(invoice.grand_total)], ["Paid", money(invoice.amount_paid)], ["Credit notes", money(invoice.amount_credited)], ["Balance due", money(invoice.balance_due)]].forEach(([label, value]) => {
      const card = node("div", { class: "card" }); card.append(node("div", { class: "kpi-label" }, label), node("div", { class: "kpi-value" }, value)); overview.append(card);
    }); root.append(overview);
    const summary = node("section", { class: "card" }); summary.append(node("h2", { class: "panel-title" }, "Invoice information"));
    const summaryGrid = node("div", { class: "form-grid" });
    const details = [
      ["Customer", invoice.customer_name], ["Customer GSTIN", invoice.customer_gstin_snapshot || "—"],
      ["Invoice date", invoice.issue_date], ["Due date", invoice.due_date || "—"],
      ["Place of supply", invoice.place_of_supply_name || "—"], ["Status", String(invoice.status || "—").replaceAll("_", " ")],
      ["Taxable value", money(invoice.taxable_total)], ["CGST", money(invoice.cgst_total)],
      ["SGST", money(invoice.sgst_total)], ["IGST", money(invoice.igst_total)],
      ["Round off", money(invoice.round_off)], ["Grand total", money(invoice.grand_total)],
    ];
    details.forEach(([label, value]) => { const item = node("div", { class: "summary-row" }); item.append(node("strong", {}, label), node("span", {}, String(value ?? "—"))); summaryGrid.append(item); });
    summary.append(summaryGrid); root.append(summary);
    const lineCard = node("section", { class: "card" }); lineCard.append(node("h2", { class: "panel-title" }, "Invoice items"));
    const lineTable = node("table"); const thead = node("thead"); const hr = node("tr");
    ["Product", "HSN / SAC", "Qty", "Rate", "Taxable", "GST", "Line total", "Serial numbers"].forEach(x => hr.append(node("th", {}, x))); thead.append(hr);
    const tbody = node("tbody");
    (invoice.lines || []).forEach(line => { const tr = node("tr");
      [line.product_name, line.hsn_sac || "—", line.quantity, money(line.unit_price), money(line.taxable_value), `${line.tax_rate}%`, money(line.line_total), (line.serial_numbers || []).join(", ") || "—"].forEach(value => tr.append(node("td", {}, String(value))));
      tbody.append(tr);
    });
    lineTable.append(thead, tbody); const tableWrap = node("div", { class: "table-wrap" }); tableWrap.append(lineTable); lineCard.append(tableWrap); root.append(lineCard);
    const historyGrid = node("div", { class: "split" });
    const paymentCard = node("section", { class: "card" }); paymentCard.append(node("h2", { class: "panel-title" }, "Payment history"));
    const payments = invoice.payment_history || [];
    if (!payments.length) paymentCard.append(node("div", { class: "empty" }, "No payments have been allocated to this invoice."));
    else { const t = node("table"), h = node("thead"), r = node("tr"); ["Receipt", "Date", "Method", "Reference", "Allocated"].forEach(x => r.append(node("th", {}, x))); h.append(r); const b = node("tbody"); payments.forEach(x => { const row = node("tr"); [x.number, x.date, x.method, x.reference || "—", money(x.allocated_amount)].forEach(v => row.append(node("td", {}, String(v)))); b.append(row); }); t.append(h,b); const w=node("div",{class:"table-wrap"});w.append(t);paymentCard.append(w); }
    const creditCard = node("section", { class: "card" }); creditCard.append(node("h2", { class: "panel-title" }, "Credit notes"));
    const credits = invoice.credit_note_history || [];
    if (!credits.length) creditCard.append(node("div", { class: "empty" }, "No credit notes have been issued."));
    else { const t=node("table"),h=node("thead"),r=node("tr"); ["Credit note","Date","Reason","Amount"].forEach(x=>r.append(node("th",{},x)));h.append(r);const b=node("tbody");credits.forEach(x=>{const row=node("tr");[x.number,x.date,x.reason,money(x.grand_total)].forEach(v=>row.append(node("td",{},String(v))));b.append(row);});t.append(h,b);const w=node("div",{class:"table-wrap"});w.append(t);creditCard.append(w); }
    historyGrid.append(paymentCard, creditCard); root.append(historyGrid);
  }

  async function renderPurchaseOrderDetail(root) {
    const id = new URLSearchParams(location.search).get("id");
    if (!id) { root.append(node("div", { class: "card error" }, "Purchase order ID is missing.")); return; }
    const result = await request(`/inventory/purchase-orders/${encodeURIComponent(id)}/`);
    if (!result.ok) { root.append(node("div", { class: "card error" }, errorText(result.data))); return; }
    const po = result.data; const role = (auth.user() || {}).role;
    pageHead(root, `Purchase Order ${po.number}`, `${po.supplier_name || "Supplier"} · ${po.order_date || "—"}`);
    const actions = node("div", { class: "actions", style: "margin-bottom:16px;display:flex;gap:8px;flex-wrap:wrap" });
    if (["super_admin", "accounts_stock"].includes(role) && po.status === "draft") {
      const mark = node("button", { class: "btn primary", type: "button" }, "Mark as ordered");
      mark.addEventListener("click", async () => { const r=await request(`/inventory/purchase-orders/${id}/mark-ordered/`,{method:"POST",body:"{}"}); if(!r.ok) toast(errorText(r.data),true); else { toast("Purchase order marked as ordered."); location.reload(); } }); actions.append(mark);
    }
    if (["super_admin", "accounts_stock"].includes(role) && ["ordered", "partially_received"].includes(po.status)) actions.append(node("a", { class: "btn primary", href: `${pageUrl("receive-goods")}?po=${id}` }, "Receive goods"));
    root.append(actions);
    const info = node("section", { class: "card" }); info.append(node("h2", { class: "panel-title" }, "Order details"));
    [["Supplier", po.supplier_name], ["Order date", po.order_date], ["Expected date", po.expected_date || "—"], ["Status", po.status], ["Subtotal", money(po.subtotal)], ["Tax", money(po.tax_total)], ["Total", money(po.grand_total)], ["Notes", po.notes || "—"]].forEach(([label,value])=>{const row=node("div",{class:"summary-row"});row.append(node("strong",{},label),node("span",{},String(value ?? "—")));info.append(row);}); root.append(info);
    const items=node("section",{class:"card"});items.append(node("h2",{class:"panel-title"},"Purchase order items"));const t=node("table"),h=node("thead"),hr=node("tr");["Product ID","Ordered","Received","Remaining","Unit cost","Tax %"].forEach(x=>hr.append(node("th",{},x)));h.append(hr);const b=node("tbody");(po.lines||[]).forEach(line=>{const row=node("tr");[line.product,line.quantity,line.received_quantity,Math.max(0,Number(line.quantity)-Number(line.received_quantity||0)),money(line.unit_cost),`${line.tax_rate}%`].forEach(v=>row.append(node("td",{},String(v))));b.append(row);});t.append(h,b);const w=node("div",{class:"table-wrap"});w.append(t);items.append(w);root.append(items);
    const receiptCard=node("section",{class:"card"});receiptCard.append(node("h2",{class:"panel-title"},"Goods receipt history"));
    const receipts=await request(`/inventory/receipts/?purchase_order=${encodeURIComponent(id)}&page_size=200`);
    if(!receipts.ok) receiptCard.append(node("div",{class:"error"},errorText(receipts.data)));
    else { const rows=Array.isArray(receipts.data)?receipts.data:(receipts.data.results||[]); if(!rows.length) receiptCard.append(node("div",{class:"empty"},"No goods receipts recorded yet.")); else {const rt=node("table"),rh=node("thead"),rr=node("tr");["Receipt","Date","Reference","Notes"].forEach(x=>rr.append(node("th",{},x)));rh.append(rr);const rb=node("tbody");rows.forEach(x=>{const tr=node("tr");[x.number,x.received_at,x.reference||"—",x.notes||"—"].forEach(v=>tr.append(node("td",{},String(v))));rb.append(tr);});rt.append(rh,rb);const rw=node("div",{class:"table-wrap"});rw.append(rt);receiptCard.append(rw);} }
    root.append(receiptCard);
  }

  async function renderSettings(root) {
    pageHead(root, "Business Settings", "Company details used for GST and issued business documents.");
    const res = await request("/company-settings/");
    if (!res.ok) { root.append(node("div", { class: "card error" }, errorText(res.data))); return; }
    const data = res.data;
    const canEdit = (auth.user() || {}).role === "super_admin";
    const panel = node("section", { class: "card" });
    if (!canEdit) panel.append(node("div", { class: "notice" }, "You can view these company settings. Only a Super Admin can change them."));
    const form = node("form"); const grid = node("div", { class: "form-grid" });
    const fields = [["legal_name", "Legal name"], ["trade_name", "Trade name"], ["gstin", "GSTIN"], ["state_code", "State code"], ["phone", "Phone"], ["email", "Email"], ["address", "Registered address"], ["payment_terms_days", "Payment terms (days)"], ["invoice_terms", "Invoice terms"], ["bank_details", "Bank details"]];
    fields.forEach(([key, label]) => {
      const large = ["address", "invoice_terms", "bank_details"].includes(key);
      const wrap = node("div", { class: `field${large ? " full" : ""}` }); wrap.append(node("label", {}, label));
      const value = data[key] ?? "";
      const input = large ? node("textarea", { name: key }, value) : node("input", { name: key, value: String(value), type: key === "email" ? "email" : key === "payment_terms_days" ? "number" : "text" });
      input.disabled = !canEdit; wrap.append(input); grid.append(wrap);
    });
    const gstWrap = node("div", { class: "field" }); gstWrap.append(node("label", {}, "GST registered"));
    const select = node("select", { name: "gst_registered" });
    [["true", "Yes"], ["false", "No"]].forEach(([value, label]) => select.append(node("option", { value }, label)));
    select.value = String(!!data.gst_registered); select.disabled = !canEdit; gstWrap.append(select); grid.append(gstWrap);
    form.append(grid);
    if (canEdit) {
      const actions = node("div", { class: "form-actions" });
      actions.append(node("button", { class: "btn primary", type: "submit" }, "Save settings")); form.append(actions);
      form.addEventListener("submit", async event => {
        event.preventDefault(); const body = {};
        fields.forEach(([key]) => { body[key] = form.elements[key].value; });
        body.payment_terms_days = Number(body.payment_terms_days || 0);
        body.gst_registered = form.elements.gst_registered.value === "true";
        const saved = await request("/company-settings/", { method: "PATCH", body: JSON.stringify(body) });
        if (!saved.ok) toast(errorText(saved.data), true); else toast("Business settings saved.");
      });
    }
    panel.append(form); root.append(panel);
  }
  async function start() {
    const page = document.body.dataset.page || "dashboard";
    if (page === "login") return;
    if (!auth.access()) { location.href = pageUrl("login"); return; }
    const me = await request("/auth/me/", {}, false); if (!me.ok) { auth.clear(); location.href = pageUrl("login"); return; }
    sessionStorage.setItem("sc_user", JSON.stringify(me.data));
    if (!canAccessPage(page, me.data.role)) {
      toast("Your role does not have access to this page.", true);
      location.href = pageUrl("dashboard");
      return;
    }
    const root = buildShell(page);
    if (page === "dashboard") return renderDashboard(root);
    if (page === "reports") return renderReports(root);
    if (page === "report-viewer") return renderReportViewer(root);
    if (page === "settings") return renderSettings(root);
    if (page === "invoice-builder") return renderInvoiceBuilder(root);
    if (page === "invoice-detail") return renderInvoiceDetail(root);
    if (page === "purchase-order-detail") return renderPurchaseOrderDetail(root);
    if (page === "credit-note-form") return renderCreditNoteForm(root);
    if (page === "purchase-order-form") return renderPurchaseOrderForm(root);
    if (page === "receive-goods") return renderGoodsReceiptForm(root);
    if (page === "quotation-form") return renderSalesDocumentForm(root, "quotation");
    if (page === "order-form") return renderSalesDocumentForm(root, "order");
    if (page === "payment-form") return renderPaymentForm(root);
    if (config[page]) return renderList(page, root);
    if (forms[page]) return renderForm(page, root);
    pageHead(root, "Not available", "This screen is not registered in the current frontend build.");
  }
  document.addEventListener("DOMContentLoaded", () => {
    if (document.body.dataset.page === "login") {
      const form = $("#login-form"); if (!form) return;
      form.addEventListener("submit", async event => {
        event.preventDefault(); const message = $("#login-error"); message.textContent = "Signing in…";
        const username = $("#username").value.trim(); const password = $("#password").value;
        const res = await request("/auth/login/", { method: "POST", body: JSON.stringify({ username, password }) }, false);
        if (!res.ok) { message.textContent = errorText(res.data); return; }
        sessionStorage.setItem("sc_access", res.data.access); sessionStorage.setItem("sc_refresh", res.data.refresh); sessionStorage.setItem("sc_user", JSON.stringify(res.data.user)); location.href = pageUrl("dashboard");
      });
      return;
    }
    start().catch(error => { console.error(error); toast("The page could not load. Check the API and try again.", true); });
  });
  window.SC = { request, toast, money, pageUrl };
})();
