const RES_KEY = "pcpos_web_resellers";
const CUS_KEY = "pcpos_web_customers";
const LIC_KEY = "pcpos_web_licenses";

const resellerForm = document.getElementById("resellerForm");
const customerForm = document.getElementById("customerForm");
const licenseForm = document.getElementById("licenseForm");

const resellerRows = document.getElementById("resellerRows");
const customerRows = document.getElementById("customerRows");
const licenseRows = document.getElementById("licenseRows");

const customerResellerName = document.getElementById("customerResellerName");
const licenseCustomer = document.getElementById("licenseCustomer");
const licenseStartDate = document.getElementById("licenseStartDate");
const licenseTermCount = document.getElementById("licenseTermCount");
const licenseTypeSelect = document.getElementById("licenseType");
const licenseManualStatus = document.getElementById("licenseManualStatus");
const resellerSubmitBtn = resellerForm.querySelector('button[type="submit"]');
const customerSubmitBtn = customerForm.querySelector('button[type="submit"]');
const licenseSubmitBtn = licenseForm.querySelector('button[type="submit"]');

let editingResellerId = null;
let editingCustomerId = null;
let editingLicenseId = null;

const load = (k) => JSON.parse(localStorage.getItem(k) || "[]");
const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));

async function syncToServer() {
  try {
    await fetch("/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        resellers: load(RES_KEY),
        customers: load(CUS_KEY),
        licenses: load(LIC_KEY)
      })
    });
  } catch {
  }
}

async function refreshFromServer() {
  try {
    const res = await fetch("/api/state");
    if (!res.ok) return false;
    const data = await res.json();
    if (!data || !data.ok) return false;
    save(RES_KEY, Array.isArray(data.resellers) ? data.resellers : []);
    save(CUS_KEY, Array.isArray(data.customers) ? data.customers : []);
    save(LIC_KEY, Array.isArray(data.licenses) ? data.licenses : []);
    return true;
  } catch {
    return false;
  }
}

function formatDate(v) {
  if (!v) return "-";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleDateString("tr-TR");
}

function addMonths(date, months) {
  const d = new Date(date);
  d.setMonth(d.getMonth() + months);
  return d;
}

function addYears(date, years) {
  const d = new Date(date);
  d.setFullYear(d.getFullYear() + years);
  return d;
}

function createLicenseKey() {
  const now = new Date();
  const prefix = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, "0")}`;
  const existing = new Set(load(LIC_KEY).map((x) => String(x.licenseKey || "")));
  while (true) {
    const suffix = Array.from({ length: 10 }, () => Math.floor(Math.random() * 10)).join("");
    const key = `${prefix}${suffix}`;
    if (!existing.has(key)) return key;
  }
}

function getLicenseStatus(lic) {
  if (lic.manualStatus === "passive") return { text: "Pasif", cls: "expired" };
  if (lic.type === "perpetual") return { text: "Aktif", cls: "ok" };
  if (!lic.endDate) return { text: "Aktif", cls: "ok" };
  const end = new Date(lic.endDate);
  const now = new Date();
  if (end < now) return { text: "Süresi Doldu", cls: "expired" };
  const diffDays = Math.ceil((end - now) / (1000 * 60 * 60 * 24));
  if (diffDays <= 10) return { text: `Bitime ${diffDays} gün`, cls: "warn" };
  return { text: "Aktif", cls: "ok" };
}

function getLicenseCountByCustomer(customerId) {
  return load(LIC_KEY).filter((x) => x.customerId === customerId).length;
}

function ensureBarkodCenterReseller() {
  const resellers = load(RES_KEY);
  let reseller = resellers.find((r) => (r.company || "").trim().toLowerCase() === "barkod center");
  if (!reseller) {
    reseller = {
      id: crypto.randomUUID(),
      company: "Barkod Center",
      email: "barkodcenter@pcpos.local",
      phone: "",
      tcNo: "",
      taxNo: "",
    };
    resellers.push(reseller);
    save(RES_KEY, resellers);
  }
  if (customerResellerName) customerResellerName.value = `Bayi: ${reseller.company}`;
  return reseller.id;
}

function renderCustomerAndLicenseSelects() {
  const resellers = load(RES_KEY);
  const customers = load(CUS_KEY);

  licenseCustomer.innerHTML = "";
  if (!customers.length) {
    const o = document.createElement("option");
    o.value = "";
    o.textContent = "Önce müşteri ekleyin";
    licenseCustomer.appendChild(o);
    licenseCustomer.disabled = true;
  } else {
    licenseCustomer.disabled = false;
    const resellerMap = Object.fromEntries(resellers.map((r) => [r.id, r.company]));
    customers.forEach((c) => {
      const o = document.createElement("option");
      o.value = c.id;
      o.textContent = `${c.company} (${resellerMap[c.resellerId] || "-"})`;
      licenseCustomer.appendChild(o);
    });
  }
}

function removeReseller(id) {
  save(RES_KEY, load(RES_KEY).filter((x) => x.id !== id));
  const customers = load(CUS_KEY).filter((x) => x.resellerId !== id);
  save(CUS_KEY, customers);
  const customerIds = new Set(customers.map((x) => x.id));
  save(LIC_KEY, load(LIC_KEY).filter((x) => customerIds.has(x.customerId)));
  renderAll();
}

function removeCustomer(id) {
  save(CUS_KEY, load(CUS_KEY).filter((x) => x.id !== id));
  save(LIC_KEY, load(LIC_KEY).filter((x) => x.customerId !== id));
  renderAll();
}

function removeLicense(id) {
  save(LIC_KEY, load(LIC_KEY).filter((x) => x.id !== id));
  renderAll();
}

function toggleLicenseStatus(id) {
  const data = load(LIC_KEY);
  const idx = data.findIndex((x) => x.id === id);
  if (idx < 0) return;
  data[idx].manualStatus = data[idx].manualStatus === "passive" ? "active" : "passive";
  save(LIC_KEY, data);
  renderAll();
}

function resetResellerFormMode() {
  editingResellerId = null;
  if (resellerSubmitBtn) resellerSubmitBtn.textContent = "Bayi Ekle";
}

function resetCustomerFormMode() {
  editingCustomerId = null;
  if (customerSubmitBtn) customerSubmitBtn.textContent = "Müşteri Ekle";
}

function resetLicenseFormMode() {
  editingLicenseId = null;
  if (licenseSubmitBtn) licenseSubmitBtn.textContent = "Lisans Ata";
}

function editCustomer(id) {
  const item = load(CUS_KEY).find((x) => x.id === id);
  if (!item) return;
  editingCustomerId = id;
  document.getElementById("customerCompany").value = item.company || "";
  document.getElementById("customerContact").value = item.contact || "";
  document.getElementById("customerEmail").value = item.email || "";
  document.getElementById("customerTcNo").value = item.tcNo || "";
  document.getElementById("customerGsm").value = item.phone || "";
  if (customerSubmitBtn) customerSubmitBtn.textContent = "Müşteri Güncelle";
}

function editLicense(id) {
  const item = load(LIC_KEY).find((x) => x.id === id);
  if (!item) return;
  editingLicenseId = id;
  licenseCustomer.value = item.customerId || "";
  licenseTypeSelect.value = item.type || "monthly";
  licenseTypeSelect.dispatchEvent(new Event("change"));
  licenseManualStatus.value = item.manualStatus === "passive" ? "passive" : "active";
  licenseTermCount.value = String(item.termCount || 1);
  licenseStartDate.value = item.startDate ? item.startDate.slice(0, 10) : new Date().toISOString().slice(0, 10);
  if (licenseSubmitBtn) licenseSubmitBtn.textContent = "Lisans Güncelle";
}

function editReseller(id) {
  const item = load(RES_KEY).find((x) => x.id === id);
  if (!item) return;
  editingResellerId = id;
  document.getElementById("resellerCompany").value = item.company || "";
  document.getElementById("resellerEmail").value = item.email || "";
  document.getElementById("resellerPhone").value = item.phone || "";
  document.getElementById("resellerTcNo").value = item.tcNo || "";
  document.getElementById("resellerTaxNo").value = item.taxNo || "";
  if (resellerSubmitBtn) resellerSubmitBtn.textContent = "Bayi Güncelle";
}

function renderResellers() {
  const data = load(RES_KEY);
  resellerRows.innerHTML = "";
  data.forEach((r) => {
    const idInfo = [r.tcNo, r.taxNo].filter(Boolean).join(" / ");
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${r.company}</td>
      <td>${r.email}</td>
      <td>${r.phone || ""}</td>
      <td>${idInfo || "-"}</td>
      <td><div class="actions"><button data-id="${r.id}" data-type="reseller-edit">Düzelt</button><button class="danger" data-id="${r.id}" data-type="reseller">Sil</button></div></td>`;
    resellerRows.appendChild(tr);
  });
}

function renderCustomers() {
  const resellers = load(RES_KEY);
  const customers = load(CUS_KEY);
  const resellerMap = Object.fromEntries(resellers.map((r) => [r.id, r.company]));

  customerRows.innerHTML = "";
  customers.forEach((c) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${resellerMap[c.resellerId] || "-"}</td>
      <td>${c.company}</td>
      <td>${c.tcNo || "-"}</td>
      <td>${c.contact}</td>
      <td>${c.email}</td>
      <td>${c.phone || "-"}</td>
      <td>${getLicenseCountByCustomer(c.id)}</td>
      <td><div class="actions"><button data-id="${c.id}" data-type="customer-edit">Düzelt</button><button class="danger" data-id="${c.id}" data-type="customer">Sil</button></div></td>`;
    customerRows.appendChild(tr);
  });
}

function renderLicenses() {
  const customers = load(CUS_KEY);
  const customerMap = Object.fromEntries(customers.map((c) => [c.id, c.company]));
  const data = load(LIC_KEY);

  licenseRows.innerHTML = "";
  data.forEach((l) => {
    const status = getLicenseStatus(l);
    const typeText = l.type === "monthly"
      ? `${l.termCount || 1} Aylık`
      : l.type === "yearly"
        ? `${l.termCount || 1} Yıllık`
        : "Süresiz";
    const tr = document.createElement("tr");
    const toggleLabel = l.manualStatus === "passive" ? "Aktif Yap" : "Pasif Yap";
    tr.innerHTML = `
      <td>${customerMap[l.customerId] || "-"}</td>
      <td>${l.licenseKey}</td>
      <td>${typeText}</td>
      <td>${formatDate(l.startDate)}</td>
      <td>${l.type === "perpetual" ? "Süresiz" : formatDate(l.endDate)}</td>
      <td><span class="badge ${status.cls}">${status.text}</span></td>
      <td>
        <div class="actions">
          <button data-id="${l.id}" data-type="license-edit">Düzelt</button>
          <button data-id="${l.id}" data-type="license-toggle">${toggleLabel}</button>
          <button class="danger" data-id="${l.id}" data-type="license">Sil</button>
        </div>
      </td>`;
    licenseRows.appendChild(tr);
  });
}

function renderAll(sync = true) {
  renderResellers();
  renderCustomers();
  renderLicenses();
  renderCustomerAndLicenseSelects();
  if (sync) syncToServer();
}

resellerForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const company = document.getElementById("resellerCompany").value.trim();
  const email = document.getElementById("resellerEmail").value.trim();
  const phone = document.getElementById("resellerPhone").value.trim();
  const tcNo = document.getElementById("resellerTcNo").value.trim();
  const taxNo = document.getElementById("resellerTaxNo").value.trim();
  if (!tcNo && !taxNo) {
    alert("Bayi kaydında T.C. No veya Vergi No zorunludur.");
    return;
  }
  if (!company || !email) return;
  const items = load(RES_KEY);
  if (editingResellerId) {
    const idx = items.findIndex((x) => x.id === editingResellerId);
    if (idx >= 0) {
      items[idx] = { ...items[idx], company, email, phone, tcNo, taxNo };
    }
  } else {
    items.push({ id: crypto.randomUUID(), company, email, phone, tcNo, taxNo });
  }
  save(RES_KEY, items);
  resellerForm.reset();
  resetResellerFormMode();
  renderAll();
});

customerForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const resellerId = ensureBarkodCenterReseller();
  const company = document.getElementById("customerCompany").value.trim();
  const contact = document.getElementById("customerContact").value.trim();
  const email = document.getElementById("customerEmail").value.trim();
  const tcNo = document.getElementById("customerTcNo").value.trim();
  const phone = document.getElementById("customerGsm").value.trim();
  if (!tcNo) {
    alert("Müşteri kaydında T.C. No zorunludur.");
    return;
  }
  if (!resellerId || !company || !contact || !email || !phone) return;
  const items = load(CUS_KEY);
  if (editingCustomerId) {
    const idx = items.findIndex((x) => x.id === editingCustomerId);
    if (idx >= 0) {
      items[idx] = { ...items[idx], resellerId, company, contact, email, phone, tcNo, taxNo: "" };
    }
  } else {
    items.push({ id: crypto.randomUUID(), resellerId, company, contact, email, phone, tcNo, taxNo: "" });
  }
  save(CUS_KEY, items);
  customerForm.reset();
  if (customerResellerName) customerResellerName.value = "Bayi: Barkod Center";
  resetCustomerFormMode();
  renderAll();
});

licenseForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const customerId = licenseCustomer.value;
  const type = document.getElementById("licenseType").value;
  const termCount = Math.max(1, Number(licenseTermCount.value || 1));
  const startDateRaw = licenseStartDate.value;
  if (!customerId || !type || !startDateRaw) return;

  const startDate = new Date(startDateRaw + "T00:00:00");
  let endDate = null;
  if (type === "monthly") endDate = addMonths(startDate, termCount).toISOString();
  if (type === "yearly") endDate = addYears(startDate, termCount).toISOString();

  const items = load(LIC_KEY);
  if (editingLicenseId) {
    const idx = items.findIndex((x) => x.id === editingLicenseId);
    if (idx >= 0) {
      items[idx] = {
        ...items[idx],
        customerId,
        type,
        termCount,
        startDate: startDate.toISOString(),
        endDate,
        manualStatus: licenseManualStatus.value === "passive" ? "passive" : "active"
      };
    }
  } else {
    items.push({
      id: crypto.randomUUID(),
      customerId,
      type,
      termCount,
      startDate: startDate.toISOString(),
      endDate,
      licenseKey: createLicenseKey(),
      manualStatus: licenseManualStatus.value === "passive" ? "passive" : "active"
    });
  }
  save(LIC_KEY, items);
  licenseManualStatus.value = "active";
  resetLicenseFormMode();
  renderAll();
});

licenseTypeSelect.addEventListener("change", () => {
  const isPerpetual = licenseTypeSelect.value === "perpetual";
  licenseTermCount.disabled = isPerpetual;
  licenseTermCount.required = !isPerpetual;
  if (isPerpetual) {
    licenseTermCount.value = "1";
  }
});

document.addEventListener("click", (e) => {
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  const id = t.dataset.id;
  const type = t.dataset.type;
  if (!id || !type) return;
  if (type === "reseller") removeReseller(id);
  if (type === "reseller-edit") editReseller(id);
  if (type === "customer") removeCustomer(id);
  if (type === "customer-edit") editCustomer(id);
  if (type === "license") removeLicense(id);
  if (type === "license-edit") editLicense(id);
  if (type === "license-toggle") toggleLicenseStatus(id);
});

licenseStartDate.value = new Date().toISOString().slice(0, 10);
licenseTypeSelect.dispatchEvent(new Event("change"));

async function pullAndRender() {
  await refreshFromServer();
  renderAll(false);
}

(async () => {
  ensureBarkodCenterReseller();
  await pullAndRender();
  setInterval(pullAndRender, 5000);
})();
