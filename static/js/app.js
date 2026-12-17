(() => {
  "use strict";
  const API = "/api/v1";
  const tokenKey = "sree_access_token";
  const page = document.body.dataset.page || "dashboard";
  const root = document.getElementById("page-root");
  const alertBox = document.getElementById("app-alert");
  const dialog = document.getElementById("record-dialog");
  const $ = (tag, attrs = {}, children = []) => {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([key, value]) => {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value ?? "";
      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
      else if (value !== undefined && value !== null) node.setAttribute(key, value);
    });
    children.forEach(child => node.append(child));
    return node;
  };
  const money = value => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(Number(value || 0));
  const showError = message => { alertBox.hidden = false; alertBox.textContent = message || "Something went wrong."; window.scrollTo({ top: 0, behavior: "smooth" }); };
  const clearError = () => { alertBox.hidden = true; alertBox.textContent = ""; };
  const accessToken = () => sessionStorage.getItem(tokenKey);
  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (accessToken()) headers.set("Authorization", `Bearer ${accessToken()}`);
    if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
    const response = await fetch(`${API}${path}`, { ...options, headers });
    if (response.status === 204) return { response, data: null };
    const type = response.headers.get("content-type") || "";
    const data = type.includes("application/json") ? await response.json() : await response.text();
    if (!response.ok) {
      const message = typeof data === "object" ? (data.detail || JSON.stringify(data)) : data;
      throw new Error(message || `Request failed (${response.status})`);
    }
    return { response, data };
  }
  function setUser(user) {
    document.getElementById("user-label").textContent = user ? (user.first_name || user.username) : "Signed out";
    document.getElementById("user-avatar").textContent = user ? (user.first_name || user.username || "SC").slice(0, 2).toUpperCase() : "SC";
    document.getElementById("logout-btn").hidden = !user;
  }
  function badge(value) {
    const val = String(value ?? "—");
    const map = { paid: "success", issued: "info", active: "success", received: "success", completed: "success", won: "success", partially_paid: "warning", partially_received: "warning", draft: "", cancelled: "danger", lost: "danger", overdue: "danger", new: "info" };
    return $("span", { class: `badge ${map[val.toLowerCase()] || ""}`, text: val.replaceAll("_", " ") });
  }
  function pageHeading(title, subtitle, actionText, action) {
    const right = actionText ? $("button", { class: "btn btn-primary", text: actionText, onClick: action }) : $("span");
    return $("div", { class: "page-heading" }, [$("div", {}, [$("h1", { text: title }), $("p", { class: "subheading", text: subtitle || "Manage your business records." })]), right]);
  }
  function kpi(label, value, foot) {
    return $("div", { class: "card" }, [$("div", { class: "kpi-label", text: label }), $("div", { class: "kpi-value", text: value }), $("div", { class: "kpi-foot", text: foot || "" })]);
  }
  function renderTable(container, columns, records) {
    if (!records || !records.length) { container.append($("div", { class: "empty", text: "No records found for the selected filters." })); return; }
    const table = $("table"), head = $("thead"), body = $("tbody");
    const tr = $("tr"); columns.forEach(col => tr.append($("th", { text: col.label }))); head.append(tr);
    records.forEach(record => {
      const row = $("tr");
      columns.forEach(col => {
        const td = $("td"); const value = col.value ? col.value(record) : record[col.key];
        if (col.badge) td.append(badge(value));
        else td.textContent = col.money ? money(value) : (value === null || value === undefined || value === "" ? "—" : String(value));
        row.append(td);
      }); body.append(row);
    }); table.append(head, body); container.append($("div", { class: "table-wrap" }, [table]));
  }
  const resources = {
    leads: { title: "Leads", subtitle: "Manage enquiries, owners and follow-ups.", url: "/crm/leads/", search: "name,phone,email", columns: [{key:"name",label:"Lead"},{key:"phone",label:"Phone"},{key:"email",label:"Email"},{key:"source_name",label:"Source"},{key:"status",label:"Status",badge:true},{key:"priority",label:"Priority"},{key:"assigned_name",label:"Assigned to"}], fields: [{name:"name",label:"Lead name",required:true},{name:"phone",label:"Phone"},{name:"email",label:"Email",type:"email"},{name:"company_name",label:"Company"},{name:"status",label:"Status",type:"select",options:["new","contacted","qualified","proposal","won","lost"]},{name:"priority",label:"Priority",type:"select",options:["low","normal","high","urgent"]},{name:"notes",label:"Notes",type:"textarea",full:true}] },
    customers: { title: "Customers", subtitle: "Customer directory and contact information.", url: "/crm/customers/", search: "name,phone,email", columns: [{key:"name",label:"Customer"},{key:"kind",label:"Type"},{key:"phone",label:"Phone"},{key:"email",label:"Email"},{key:"gstin",label:"GSTIN"},{key:"state_code",label:"State code"},{key:"is_active",label:"Active",value:r=>r.is_active?"Active":"Inactive",badge:true}], fields: [{name:"name",label:"Customer name",required:true},{name:"kind",label:"Type",type:"select",options:["individual","business"]},{name:"phone",label:"Phone"},{name:"email",label:"Email",type:"email"},{name:"gstin",label:"GSTIN"},{name:"state_code",label:"State code"},{name:"billing_address",label:"Billing address",type:"textarea",full:true}] },
    products: { title: "Products", subtitle: "Catalog, pricing, tax classification and serialized tracking.", url: "/catalog/products/", search:"sku,name,hsn_sac", columns:[{key:"sku",label:"SKU"},{key:"name",label:"Product"},{key:"hsn_sac",label:"HSN/SAC"},{key:"selling_price",label:"Selling price",money:true},{key:"tax_rate",label:"GST %"},{key:"serialized",label:"Serial tracked",value:r=>r.serialized?"Yes":"No",badge:true}], fields:[{name:"sku",label:"SKU",required:true},{name:"name",label:"Product name",required:true},{name:"hsn_sac",label:"HSN/SAC"},{name:"unit",label:"Unit"},{name:"selling_price",label:"Selling price",type:"number"},{name:"purchase_cost",label:"Purchase cost",type:"number"},{name:"tax_rate",label:"GST rate",type:"number"},{name:"serialized",label:"Track serial numbers",type:"checkbox"},{name:"reorder_level",label:"Reorder level",type:"number"}] },
    suppliers: { title:"Suppliers", subtitle:"Supplier directory and tax details.", url:"/inventory/suppliers/", search:"name,contact_person,phone,gstin", columns:[{key:"name",label:"Supplier"},{key:"contact_person",label:"Contact"},{key:"phone",label:"Phone"},{key:"email",label:"Email"},{key:"gstin",label:"GSTIN"},{key:"state_code",label:"State"}], fields:[{name:"name",label:"Supplier name",required:true},{name:"contact_person",label:"Contact person"},{name:"phone",label:"Phone"},{name:"email",label:"Email",type:"email"},{name:"gstin",label:"GSTIN"},{name:"state_code",label:"State code"},{name:"address",label:"Address",type:"textarea",full:true}] },
    "purchase-orders": { title:"Purchase Orders", subtitle:"Track supplier orders and receiving status.", url:"/inventory/purchase-orders/", search:"number,supplier__name", columns:[{key:"number",label:"PO number"},{key:"supplier_name",label:"Supplier"},{key:"order_date",label:"Order date"},{key:"expected_date",label:"Expected"},{key:"grand_total",label:"Total",money:true},{key:"status",label:"Status",badge:true}] },
    receipts: { title:"Goods Receipts", subtitle:"Review incoming stock receipts.", url:"/inventory/receipts/", search:"number,reference", columns:[{key:"number",label:"Receipt"},{key:"purchase_order",label:"Purchase order"},{key:"reference",label:"Reference"},{key:"received_at",label:"Received at"}] },
    quotations: { title:"Quotations", subtitle:"Prepare and track customer quotations.", url:"/sales/quotations/", search:"number,customer__name", columns:[{key:"number",label:"Quotation"},{key:"customer",label:"Customer"},{key:"issue_date",label:"Date"},{key:"valid_until",label:"Valid until"},{key:"total",label:"Total",money:true},{key:"status",label:"Status",badge:true}] },
    orders: { title:"Sales Orders", subtitle:"Confirmed customer orders and invoicing progress.", url:"/sales/orders/", search:"number,customer__name", columns:[{key:"number",label:"Order"},{key:"customer_name",label:"Customer"},{key:"order_date",label:"Date"},{key:"total",label:"Total",money:true},{key:"status",label:"Status",badge:true}] },
    invoices: { title:"Invoices", subtitle:"Issued tax invoices, payment status and PDF documents.", url:"/sales/invoices/", search:"number,customer_name_snapshot", columns:[{key:"number",label:"Invoice"},{key:"issue_date",label:"Date"},{key:"customer_name_snapshot",label:"Customer"},{key:"grand_total",label:"Total",money:true},{key:"status",label:"Status",badge:true}] },
    payments: { title:"Payments", subtitle:"Customer receipts and payment references.", url:"/sales/payments/", search:"number,reference", columns:[{key:"number",label:"Receipt"},{key:"payment_date",label:"Date"},{key:"customer",label:"Customer ID"},{key:"amount",label:"Amount",money:true},{key:"method",label:"Method"},{key:"reference",label:"Reference"}] },
    stock: { title:"Stock & Serial Units", subtitle:"Serialized units and stock movement history.", url:"/inventory/stock/units/", search:"serial_number,product__sku", columns:[{key:"product_sku",label:"SKU"},{key:"serial_number",label:"Serial number"},{key:"purchase_cost",label:"Unit cost",money:true},{key:"status",label:"Status",badge:true},{key:"warranty_end",label:"Warranty end"}] }
  };
  function fieldInput(field) {
    const wrap = $("div", { class: `field ${field.full ? "full" : ""}` }); wrap.append($("label", { for: `f-${field.name}`, text: field.label }));
    let input;
    if (field.type === "textarea") input = $("textarea", { id:`f-${field.name}`, name:field.name, rows:"3" });
    else if (field.type === "select") { input = $("select", { id:`f-${field.name}`, name:field.name }); input.append($("option", { value:"", text:"Select…" })); field.options.forEach(v=>input.append($("option",{value:v,text:v.replaceAll("_"," ")}))); }
    else if (field.type === "checkbox") input = $("input", { id:`f-${field.name}`, name:field.name, type:"checkbox" });
    else input = $("input", { id:`f-${field.name}`, name:field.name, type:field.type || "text", required:field.required?"required":null, step:field.type==="number"?"0.01":null });
    wrap.append(input); return wrap;
  }
  function openCreate(resource) {
    if (!resource.fields) return showError("Creation for this workflow is handled by the purchasing or sales process API; use the detailed workflow screen.");
    document.getElementById("dialog-title").textContent = `New ${resource.title.slice(0,-1)}`;
    const fields = document.getElementById("dialog-fields"); fields.replaceChildren(); resource.fields.forEach(f=>fields.append(fieldInput(f)));
    dialog.showModal();
    document.getElementById("record-form").onsubmit = async event => {
      event.preventDefault(); clearError(); const payload = {};
      resource.fields.forEach(f=>{const el=fields.querySelector(`[name="${f.name}"]`); if(el.type==="checkbox")payload[f.name]=el.checked; else if(el.value!=="")payload[f.name]=f.type==="number"?Number(el.value):el.value;});
      try { await api(resource.url,{method:"POST",body:JSON.stringify(payload)}); dialog.close(); loadList(page); }
      catch(error){showError(error.message);}
    };
  }
  async function loadList(key) {
    const config=resources[key]; if(!config)return;
    root.replaceChildren(pageHeading(config.title,config.subtitle,config.fields?`+ New ${config.title.slice(0,-1)}`:null,()=>openCreate(config)));
    const search=$("input",{type:"search",placeholder:"Search this list…"});
    const toolbar=$("div",{class:"toolbar"},[search,$("span",{class:"muted",text:"Search is applied locally to the current page."})]);
    const card=$("section",{class:"card"},[$("h2",{text:"Records"}),toolbar]); const tableArea=$("div"); card.append(tableArea); root.append(card);
    try { const {data}=await api(config.url); const records=Array.isArray(data)?data:(data.results||[]); const draw=()=>{tableArea.replaceChildren();const term=search.value.toLowerCase();const filtered=records.filter(r=>JSON.stringify(r).toLowerCase().includes(term));renderTable(tableArea,config.columns,filtered);}; search.addEventListener("input",draw);draw(); }
    catch(error){tableArea.append($("div",{class:"empty",text:error.message}));}
  }
  async function loadDashboard() {
    root.replaceChildren(pageHeading("Dashboard","Welcome to Sree Computers Management System"));
    try { const {data}=await api("/dashboard/"); const cards=Object.entries(data.cards||{}); const grid=$("div",{class:"grid kpi-grid"}); cards.forEach(([k,v])=>grid.append(kpi(k.replaceAll("_"," ").replace(/\b\w/g,c=>c.toUpperCase()),typeof v==="string"&&k.includes("value")?money(v):String(v),"Live API summary"))); root.append(grid);
      const card=$("section",{class:"card"},[$("h2",{text:"Recent activity"})]); const rows=(data.recent_activity||[]).map(x=>({action:x.action,target_id:x.target_id,created_at:new Date(x.created_at).toLocaleString()})); renderTable(card,[{key:"action",label:"Action"},{key:"target_id",label:"Record"},{key:"created_at",label:"When"}],rows); root.append(card);
    } catch(error){root.append($("div",{class:"empty",text:error.message}));}
  }
  async function loadReports() {
    const params=new URLSearchParams(location.search);const selected=params.get("report");
    root.replaceChildren(pageHeading("Reports","Role-authorized business reports and exports"));
    if(!selected){try{const {data}=await api("/reports/");const grid=$("div",{class:"grid",style:"grid-template-columns:repeat(auto-fit,minmax(250px,1fr))"});data.forEach(r=>grid.append($("div",{class:"card report-card"},[$("div",{},[$("h2",{text:r.title}),$("p",{class:"muted",text:r.slug})]),$("a",{href:`?report=${encodeURIComponent(r.slug)}`,text:"Open report →"})])));root.append(grid);}catch(e){root.append($("div",{class:"empty",text:e.message}));}return;}
    const controls=$("div",{class:"toolbar"});const from=$("input",{type:"date"}),to=$("input",{type:"date"});const today=new Date();const iso=d=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10);from.value=iso(new Date(today.getFullYear(),today.getMonth(),1));to.value=iso(today);const run=$("button",{class:"btn btn-primary",text:"Run report"});const csv=$("a",{class:"btn btn-outline",text:"Export CSV",href:"#"});controls.append(from,to,run,csv);root.append(controls);const summary=$("div",{class:"grid kpi-grid"}),table=$("section",{class:"card"});root.append(summary,table);
    async function draw(){try{const qs=new URLSearchParams({from:from.value,to:to.value});const {data}=await api(`/reports/${selected}/?${qs}`);summary.replaceChildren();Object.entries(data.summary||{}).forEach(([k,v])=>summary.append(kpi(k.replaceAll("_"," "),typeof v==="string"&&/^\d+\.\d+$/.test(v)?money(v):String(v),"Report summary")));table.replaceChildren($("h2",{text:data.title||selected}));const rows=data.invoices||data.products||data.outstanding||data.rows||data.by_hsn||data.by_employee||data.by_source||data.by_rate||data.buckets||[];renderTable(table,Object.keys(rows[0]||{}).map(key=>({key,label:key.replaceAll("_"," ").replace(/\b\w/g,c=>c.toUpperCase())})),rows);csv.href=`/api/v1/reports/${selected}/?${qs}&export=csv`;csv.target="_blank";}catch(e){table.replaceChildren($("div",{class:"empty",text:e.message}));}}
    run.addEventListener("click",draw);draw();
  }
  async function loadSettings(){root.replaceChildren(pageHeading("Business Settings","Company identity and GST registration details"));try{const {data}=await api("/company-settings/");const card=$("section",{class:"card"});const fields=[{name:"legal_name",label:"Legal name"},{name:"trade_name",label:"Trade name"},{name:"gst_registered",label:"GST registered",type:"checkbox"},{name:"gstin",label:"GSTIN"},{name:"state_code",label:"State code"},{name:"phone",label:"Phone"},{name:"email",label:"Email"},{name:"address",label:"Address",type:"textarea",full:true}];const form=$("form",{class:"form-grid"});fields.forEach(f=>{const field=fieldInput(f);const el=field.querySelector(`[name="${f.name}"]`);if(f.type==="checkbox")el.checked=!!data[f.name];else el.value=data[f.name]||"";form.append(field);});form.append($("div",{class:"field full"},[$("button",{class:"btn btn-primary",type:"submit",text:"Save settings"})]));form.addEventListener("submit",async e=>{e.preventDefault();const payload={};fields.forEach(f=>{const el=form.querySelector(`[name="${f.name}"]`);payload[f.name]=el.type==="checkbox"?el.checked:el.value;});try{await api("/company-settings/",{method:"PATCH",body:JSON.stringify(payload)});showError("Settings saved successfully.");}catch(err){showError(err.message);}});card.append(form);root.append(card);}catch(e){root.append($("div",{class:"empty",text:e.message}));}}
  function loadLogin(){root.replaceChildren();const card=$("section",{class:"card",style:"max-width:440px;margin:50px auto"},[$("h1",{text:"Sign in"}),$("p",{class:"muted",text:"Use your Sree Computers employee account."})]);const form=$("form",{class:"form-grid"});[{name:"username",label:"Username"},{name:"password",label:"Password",type:"password"}].forEach(f=>{const w=$("div",{class:"field full"},[$("label",{for:f.name,text:f.label}),$("input",{id:f.name,name:f.name,type:f.type||"text",required:"required"})]);form.append(w);});const submit=$("button",{class:"btn btn-primary",type:"submit",text:"Sign in"});form.append($("div",{class:"field full"},[submit]));form.addEventListener("submit",async e=>{e.preventDefault();try{const payload=Object.fromEntries(new FormData(form));const {data}=await api("/auth/login/",{method:"POST",body:JSON.stringify(payload)});sessionStorage.setItem(tokenKey,data.access);sessionStorage.setItem("sree_refresh_token",data.refresh);location.href="/app/";}catch(err){showError(err.message);}});card.append(form);root.append(card);}
  document.querySelectorAll("[data-nav]").forEach(link=>{if(link.dataset.nav===page)link.classList.add("active");});
  document.getElementById("current-date").textContent=new Date().toLocaleDateString("en-IN");
  document.getElementById("menu-toggle").addEventListener("click",()=>document.getElementById("sidebar").classList.toggle("open"));
  document.getElementById("logout-btn").addEventListener("click",async()=>{try{const refresh=sessionStorage.getItem("sree_refresh_token");if(refresh)await api("/auth/logout/",{method:"POST",body:JSON.stringify({refresh})});}catch(_){}sessionStorage.removeItem(tokenKey);sessionStorage.removeItem("sree_refresh_token");location.href="/app/login/";});
  if(page==="login"){loadLogin();return;}
  if(!accessToken()){setUser(null);showError("Please sign in to access the workspace.");root.append($("a",{class:"btn btn-primary",href:"/app/login/",text:"Go to sign in"}));return;}
  setUser({username:"Employee"});
  if(page==="dashboard")loadDashboard();else if(page==="reports")loadReports();else if(page==="settings")loadSettings();else loadList(page);
})();
