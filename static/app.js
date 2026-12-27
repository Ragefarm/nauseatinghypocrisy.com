// Sortable, filterable roster tables. No dependencies.
(function () {
  document.querySelectorAll("table.sortable").forEach(function (table) {
    var body = table.tBodies[0];
    table.querySelectorAll("th").forEach(function (th, col) {
      th.addEventListener("click", function () {
        var asc = th.getAttribute("aria-sort") === "descending";
        if (!th.hasAttribute("aria-sort")) asc = th.classList.contains("l");
        table.querySelectorAll("th").forEach(function (o) { o.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        var rows = Array.prototype.slice.call(body.rows);
        rows.sort(function (a, b) {
          var x = a.cells[col].dataset.v, y = b.cells[col].dataset.v;
          if (x === "" && y !== "") return 1;   // blanks always last
          if (y === "" && x !== "") return -1;
          var nx = parseFloat(x), ny = parseFloat(y);
          var c = isNaN(nx) || isNaN(ny) ? x.localeCompare(y) : nx - ny;
          return asc ? c : -c;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      });
    });
  });

  var q = document.getElementById("q");
  if (!q) return;
  var selects = document.querySelectorAll(".tools select");
  var rows = document.querySelectorAll("table.sortable tbody tr");
  var count = document.getElementById("count");
  function apply() {
    var text = q.value.trim().toLowerCase(), shown = 0;
    rows.forEach(function (r) {
      var ok = !text || r.dataset.s.indexOf(text) !== -1;
      selects.forEach(function (s) { if (s.value && r.dataset[s.name] !== s.value) ok = false; });
      r.hidden = !ok;
      if (ok) shown++;
    });
    if (count) count.textContent = shown + " shown";
  }
  q.addEventListener("input", apply);
  selects.forEach(function (s) { s.addEventListener("change", apply); });
})();
