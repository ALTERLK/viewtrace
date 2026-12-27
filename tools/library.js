// A filter only affects navigation once a result is chosen. Closing the picker cancels edits.
function pairBrowser(cases, select, groups, outcomes) {
  const all = cases.map((_, i) => i).sort((a, b) => cases[a].key.localeCompare(cases[b].key));
  const controls = ["query", "category", "outcome", "regime"].map($);
  const dialog = $("library");
  const list = $("matches");
  const fields = cases.map(({ key, name, pair }) =>
    [key, name, pair.step.category.replaceAll("_", " ")].join(" ").toLowerCase(),
  );
  const read = () => controls.map((control) => control.value);
  const blank = read();
  let saved = blank;
  let active = all;
  let found = all;
  let current;

  const targets = [...new Set(cases.map((c) => c.name))].sort();
  for (const name of targets) $("category").add(new Option(name, name));
  for (const [title] of groups) $("outcome").add(new Option(title, title));

  function cell(parent, text, style) {
    const span = document.createElement("span");
    span.textContent = text;
    if (style) span.className = style;
    parent.append(span);
    return span;
  }

  function choose(i) {
    active = found;
    saved = read();
    dialog.close();
    select(i);
  }

  function refresh() {
    const [search, target, outcome, regime] = read();
    const needle = search.trim().toLowerCase().replaceAll("_", " ");
    const group = groups.find(([title]) => outcome === title);
    found = all.filter((i) => {
      const { name, pair } = cases[i];
      return (
        (!target || name === target) &&
        (!regime || pair.step.regime === regime) &&
        (!group ||
          ((pair.step.outcome === "pass") === group[1] &&
            (pair.ray.outcome === "pass") === group[2])) &&
        fields[i].includes(needle)
      );
    });

    $("matches-count").textContent = `${found.length} of ${all.length} pairs`;
    $("reset-query").disabled = read().every((value) => !value);
    const batch = document.createDocumentFragment();
    if (!found.length)
      cell(batch, "No matching pairs. Try another ID or clear the filters.", "no-match");
    for (const i of found) {
      const { key, pair, name } = cases[i];
      const row = document.createElement("button");
      row.dataset.case = key;
      if (current === i) row.setAttribute("aria-current", "true");
      const start = pair.step.regime === "near" ? "Narrow" : "Wide";
      const description = [key, name, start + " start"];
      cell(row, key, "mono");
      cell(row, name, "row-target");
      cell(row, start, "row-start");
      for (const mode of ["step", "ray"]) {
        const value = pair[mode].outcome;
        const label = outcomes[value][0];
        const short = { budget: "Limit", give_up: "No box", pass: "Pass" }[value] || label;
        description.push((mode === "step" ? "Fixed " : "Projected ") + label);
        cell(row, short, value === "pass" ? "result-pass" : "result-fail");
      }
      row.setAttribute("aria-label", description.join(", "));
      row.onclick = () => choose(i);
      batch.append(row);
    }
    list.replaceChildren(batch);
    list.scrollTop = 0;
  }

  function setValues(values) {
    controls.forEach((field, i) => (field.value = values[i]));
    refresh();
  }
  controls.forEach((field) => (field.oninput = refresh));
  $("reset-query").onclick = () => {
    setValues(blank);
    $("query").focus();
  };
  $("library-close").onclick = () => dialog.close();
  dialog.onclick = (event) => {
    if (event.target === dialog) dialog.close();
  };
  $("query").onkeydown = (event) => {
    if (event.isComposing) return;
    // The native search field would otherwise consume Escape to clear its text.
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
      return;
    }
    if (!found.length) return;
    if (event.key === "Enter") {
      event.preventDefault();
      choose(found[0]);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      list.firstElementChild.focus();
    }
  };
  list.onkeydown = (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const row = event.target.closest("button");
    if (!row) return;
    if (event.key === "ArrowDown") row.nextElementSibling?.focus();
    else (row.previousElementSibling || $("query")).focus();
  };

  return {
    get indices() {
      return active;
    },
    get filtered() {
      return saved.some(Boolean);
    },
    clear() {
      active = all;
      saved = blank;
    },
    open(i) {
      current = i;
      setValues(saved);
      dialog.showModal();
      $("query").select();
      const row = list.querySelector('[aria-current="true"]');
      if (row) list.scrollTop = row.offsetTop - list.clientHeight / 2 + row.clientHeight / 2;
    },
  };
}
