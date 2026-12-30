"use strict";
(() => {
  const data = JSON.parse(document.getElementById("shop-data").textContent);
  const items = Object.fromEntries(data.products.map(p => [p.sku, p]));
  const carts = {self: [], club: []};
  let mode = data.mode === "club" ? "club" : "self";
  let filter = "all";
  carts[mode] = data.cart.filter(line => items[line.sku]);
  const $ = id => document.getElementById(id);
  const cards = [...document.querySelectorAll(".product-card")];
  const filterButtons = [...document.querySelectorAll(".filter")];
  const total = () => carts[mode].reduce((sum, item) => sum + item.qty, 0);
  const element = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function renderProducts() {
    let count = 0;
    document.querySelector(".product-grid").dataset.mode = mode;
    for (const card of cards) {
      const product = items[card.dataset.sku];
      const visible = mode === "club" ? product.new_member :
        filter === "all" ||
        (filter === "Sweatjacke" && (product.category.includes("Sweatjacke") || product.category.includes("Kapuzenjacke")) && !product.category.includes("Kinder")) ||
        (filter !== "Sweatjacke" && product.category.includes(filter));
      card.hidden = !visible;
      if (visible) count++;
      card.querySelector(".quantity-label").hidden = mode === "club";
      card.querySelector(".card-error").textContent = "";
      const button = card.querySelector(".add");
      button.disabled = mode === "club" && !product.new_member;
      button.firstChild.textContent = mode === "club" ? "Jacke auswählen " : "In den Warenkorb ";
    }
    $("filters").hidden = mode === "club";
    $("product-count").textContent = count + " Artikel";
    $("products-heading").textContent = mode === "club" ? "Deine Willkommensjacke" : "Entdecke die Kollektion";
    $("mode-note").textContent = mode === "club" ?
      "Für berechtigte Neumitglieder: eine PANAMA+ in Marineblau. Der Verein prüft die Berechtigung." :
      "Preise werden im Rahmen der Sammelbestellung bekanntgegeben. Die Abbildungen zeigen die ausgewählten Katalogfarben.";
  }
  function renderCart() {
    $("cart-items").replaceChildren();
    $("cart-error").textContent = "";
    $("cart-mode").textContent = mode === "club" ? "Neumitglieder-Bestellung · Vereinskosten" : "Selbstzahler-Bestellung";
    if (!carts[mode].length) {
      $("cart-items").append(element("p", "Dein Warenkorb ist noch leer. Wähle einen Artikel aus der Kollektion.", "empty-cart"));
    }
    carts[mode].forEach((line, index) => {
      const product = items[line.sku];
      const row = element("div", undefined, "cart-row");
      const image = element("img");
      image.src = cards.find(c => c.dataset.sku === line.sku).querySelector("img").src;
      image.alt = "";
      const info = element("div", undefined, "cart-info");
      info.append(element("strong", product.name), element("small", product.color + " · " + line.size));
      const controls = element("div", undefined, "cart-controls");
      if (mode === "self") {
        const minus = element("button", "−", "stepper");
        minus.type = "button";
        minus.setAttribute("aria-label", "Menge " + product.name + " reduzieren");
        minus.onclick = () => {
          if (line.qty > 1) line.qty--;
          else carts[mode].splice(index, 1);
          renderCart();
        };
        const plus = element("button", "+", "stepper");
        plus.type = "button";
        plus.disabled = total() >= data.maxQuantity;
        plus.setAttribute("aria-label", "Menge " + product.name + " erhöhen");
        plus.onclick = () => { if (total() < data.maxQuantity) line.qty++; renderCart(); };
        controls.append(minus, element("span", line.qty), plus);
      } else controls.append(element("span", "1 Stück"));
      const remove = element("button", "Entfernen", "remove");
      remove.type = "button";
      remove.setAttribute("aria-label", product.name + " entfernen");
      remove.onclick = () => { carts[mode].splice(index, 1); renderCart(); };
      controls.append(remove);
      info.append(controls);
      row.append(image, info);
      $("cart-items").append(row);
    });
    const quantity = total();
    $("header-count").textContent = quantity;
    $("cart-count").textContent = quantity;
    $("cart-total").textContent = quantity + (quantity === 1 ? " Teil" : " Teile");
    $("cart-input").value = JSON.stringify(carts[mode]);
    $("order-type").value = mode;
    $("checkout-note").textContent = mode === "club" ?
      "Die einzige Neumitglieder-Jacke wird auf Vereinskosten bestellt. Keine Online-Zahlung." :
      "Du trägst die Kosten selbst. Die Preise und Zahlungsinformationen folgen über den Verein.";
    $("submit-order").disabled = quantity === 0;
  }
  document.querySelectorAll('input[name="type-switch"]').forEach(radio =>
    radio.addEventListener("change", () => { mode = radio.value; renderProducts(); renderCart(); }));
  filterButtons.forEach(button => button.addEventListener("click", () => {
    filter = button.dataset.filter;
    filterButtons.forEach(b => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    renderProducts();
  }));
  cards.forEach(card => {
    const button = card.querySelector(".add");
    button.addEventListener("click", () => {
      const product = items[card.dataset.sku];
      const size = card.querySelector(".size").value;
      const qty = mode === "club" ? 1 : Number(card.querySelector(".quantity").value);
      const error = card.querySelector(".card-error");
      if (!product.sizes.includes(size)) { error.textContent = "Bitte wähle eine Größe."; return; }
      if (!Number.isInteger(qty) || qty < 1 || qty > data.maxQuantity) { error.textContent = "Bitte gültige Menge wählen."; return; }
      if (mode === "club") {
        if (!product.new_member) return;
        carts.club = [{sku: product.sku, size, qty: 1}];
      } else {
        if (total() + qty > data.maxQuantity) { error.textContent = "Maximal 50 Teile pro Bestellung."; return; }
        const existing = carts.self.find(line => line.sku === product.sku && line.size === size);
        if (existing) existing.qty += qty;
        else carts.self.push({sku: product.sku, size, qty});
      }
      error.textContent = "Hinzugefügt ✓";
      renderCart();
    });
  });
  $("order-form").addEventListener("submit", event => {
    if (!total()) { event.preventDefault(); $("cart-error").textContent = "Dein Warenkorb ist leer."; return; }
    $("submit-order").disabled = true;
    $("submit-order").textContent = "Wird übermittelt …";
  });
  renderProducts();
  renderCart();
})();
