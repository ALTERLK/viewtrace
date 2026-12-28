const $ = (id) => document.getElementById(id);
const { cases, images, summary, masks, sheets } = JSON.parse($("evidence").textContent);
const offline = !!images;
const originals = cases.flatMap((c, i) => (c.original ? [i] : []));
const modes = { step: "Fixed 10°", ray: "Projected turn" };
const outcomes = {
  pass: ["Accepted", "The same instance passed both checks on two fresh frames."],
  off_centre: ["Off centre", "The submitted photo placed the target outside the acceptance window."],
  not_visible: ["Target absent", "The engine found no matching instance in the submitted photo."],
  too_small: ["Too small", "The visible target occupied fewer than 360 pixels."],
  not_stable: ["Unstable", "The second frame did not confirm the same instance."],
  budget: ["Out of decisions", "The next turn would exceed the four-decision limit."],
  give_up: ["Search ended", "The model returned no box after the available search turns."],
  parse_error: ["Invalid output", "The response contained neither one valid box nor an empty list."],
};

const angle = (value) =>
  Math.abs(value) < 0.05 ? "0.0°" : (value > 0 ? "+" : "") + value.toFixed(1) + "°";
const radians = (degrees) => (degrees * Math.PI) / 180;
const focal = 384 / Math.tan(radians(41));
const offset = (degrees) => focal * Math.tan(radians(degrees));
const total = () => Math.max(...Object.values(cases[index].pair).map((r) => r.steps.length));
const layers = ["pred", "truth", "gate"];
let index = 0;
let decision = 0;
let enabled = true;
let dataMode = false;
let checking = false;
let timer = null;
let lastOriginal = originals[0];
let previousData;

const canCheck = () =>
  dataMode && Object.values(cases[index].pair).some((r) => r.steps.at(-1).confirmation);

// The sheet has two columns. Each run's confirmation immediately follows its
// last decision, even when the other controller took more decisions.
function showImage(panel, mode, step, row, confirmed) {
  const current = cases[index];
  const photo = panel.querySelector(".v-photo");
  const img = photo.querySelector("img");
  const caption = confirmed ? "shutter check" : "decision " + (row + 1);
  const type = dataMode ? "engine mask" : "original camera frame";
  img.alt = [modes[mode], current.name, current.key, caption, type].join(", ");
  photo.classList.toggle("mask-sheet", dataMode);
  if (dataMode) {
    const height = Math.max(
      ...Object.values(current.pair).map((r) => r.steps.length + Number(!!r.steps.at(-1).confirmation)),
    );
    img.style.height = height * 100 + "%";
    img.style.top = -(row + Number(confirmed)) * 100 + "%";
    img.style.left = mode === "step" ? "0" : "-100%";
  } else {
    img.style.height = img.style.top = img.style.left = "";
  }
  const id = dataMode ? current.key : step.jpeg_sha256;
  if (img.dataset.frame === id) return;
  img.dataset.frame = id;
  photo.querySelector(".image-error").hidden = true;
  img.style.visibility = "hidden";
  img.onload = () => {
    if (img.complete && img.naturalWidth) img.style.visibility = "";
  };
  if (dataMode) {
    img.src = offline ? "data:image/png;base64," + sheets[id] : "masks/" + id + ".png";
  } else {
    img.src = offline ? "data:image/jpeg;base64," + images[id] : "frames/" + id + ".jpg";
  }
  if (img.complete && img.naturalWidth) img.style.visibility = "";
}

function explainAction(step) {
  const { action } = step;
  if (action.kind === "aim" || action.kind === "search") {
    const yaw = ((action.yaw - step.yaw + 540) % 360) - 180;
    const pitch = action.pitch - step.pitch;
    if (action.kind === "search") return "Scan " + angle(yaw);
    return (
      [
        ["Yaw", yaw],
        ["Pitch", pitch],
      ]
        .filter(([, v]) => Math.abs(v) >= 0.05)
        .map(([label, v]) => label + " " + angle(v))
        .join(" · ") || "Hold pose"
    );
  }
  return (
    { shutter: "Take photo", budget: "Decision limit", parse_error: "Reject invalid box" }[
      action.kind
    ] || "End search"
  );
}

// Convert recorded model coordinates (0–1000) and engine angles to image pixels.
function draw(svg, step) {
  svg.replaceChildren();
  function add(tag, layer, attrs) {
    const shape = document.createElementNS(svg.namespaceURI, tag);
    shape.setAttribute("class", layer);
    for (const [key, value] of Object.entries(attrs)) shape.setAttribute(key, value);
    svg.append(shape);
  }
  const w = offset(5.5),
    h = offset(8);
  const windowBox = { x: 384 - w, y: 224 - h, width: 2 * w, height: 2 * h };
  add("rect", "gate shadow", windowBox);
  add("rect", "gate", windowBox);
  add("path", "gate", { d: "M371 224h26M384 211v26" });
  if (step.box) {
    const [x, y, x2, y2] = step.box;
    add("rect", "pred", {
      x: x * 0.768,
      y: y * 0.448,
      width: (x2 - x) * 0.768,
      height: (y2 - y) * 0.448,
      rx: 3,
    });
  }
  for (const obs of step.observed) {
    add("circle", "truth", {
      cx: 384 + offset(obs.yaw_error),
      cy: 224 - offset(obs.pitch_error),
      r: 6.5,
    });
  }
}

function render(mode) {
  const run = cases[index].pair[mode];
  const last = run.steps.length - 1;
  const i = Math.min(decision, last);
  const step = run.steps[i];
  const confirmed = checking && !!step.confirmation;
  const frame = confirmed ? step.confirmation : step;
  const target = frame.observed[0];
  const panel = $(mode);
  const find = (selector) => panel.querySelector(selector);
  const put = (selector, value) => (find(selector).textContent = value);
  const action = confirmed ? "Check photo" : explainAction(step);
  const [status, reason] = outcomes[run.outcome];
  const final = i === last;
  put(".v-badge", final ? status : action);
  find(".v-badge").className = "v-badge" + (final ? (run.outcome === "pass" ? " accept" : " fail") : "");
  const held = decision > last || (checking && !confirmed);
  const position = (held ? "Held · " : "") + (i + 1) + " / " + run.steps.length;
  put(".v-tag", (dataMode ? "Mask · " : "RGB · ") + (confirmed ? "Check" : position));
  const empty = find(".mask-empty");
  empty.hidden = !dataMode || !!target;
  empty.textContent = target ? "" : "No matching pixels";
  const inference = Math.round(step.model_ms) + " ms inference";
  const duration = (run.elapsed_ms / 1000).toFixed(2) + " s total";
  put(".v-time", confirmed ? "Second frame" : final ? duration : inference);
  put(".pixels", (target?.pixels ?? 0).toLocaleString("en") + " px");
  put(".v-stats small", dataMode && target ? `Area · #${target.actor_id}` : "Target area");
  put(".yaw", target ? angle(target.yaw_error) : "—");
  put(".pitch", target ? angle(target.pitch_error) : "—");
  put(".action", action);
  put(".outcome", confirmed ? "Engine only" : final ? inference : "Final · " + status + " · " + duration);
  put(
    ".explain",
    checking && !confirmed
      ? "No photo was submitted. The last decision stays on screen."
      : final
      ? reason
      : step.action.kind === "search"
        ? "No detection. Sweep to a new heading and request another image."
        : mode === "step"
          ? "Move by 10° on each axis outside the target window."
          : "Turn by the angle of the ray through the predicted centre.",
  );
  // A shutter triggers a second capture without making a new model call.
  // Keep its measurements separate from the inputs to the last decision.
  const capture = (f) => ({
    camera: { yaw: f.yaw, pitch: f.pitch },
    matching_instances: f.observed,
    jpeg_sha256: f.jpeg_sha256,
    mask_sha256: f.mask_sha256,
  });
  const prediction = { decision: i + 1, action: step.action, model_ms: step.model_ms };
  const evidence = confirmed
    ? {
        displayed_frame: "confirmation",
        ...capture(frame),
        shutter_decision: { ...prediction, ...capture(step) },
      }
    : {
        displayed_frame: "decision",
        ...capture(step),
        ...prediction,
        confirmation: step.confirmation && capture(step.confirmation),
      };
  const heading = confirmed
    ? `Decision ${i + 1} triggered this check. No new model call.\nModel response at shutter`
    : `Model response at decision ${i + 1}`;
  put("pre", heading + "\n" + step.raw + "\n\n" + JSON.stringify(evidence, null, 2));
  showImage(panel, mode, step, i, confirmed);
  draw(find("svg"), frame);
}

const outcomeGroups = [
  ["Projected only", false, true],
  ["Fixed only", true, false],
  ["Both pass", true, true],
  ["Neither passes", false, false],
];
const library = pairBrowser(cases, (i) => openCase(i), outcomeGroups, outcomes);
const sequence = () => (dataMode ? library.indices : originals);
const examples = outcomeGroups.map(([label, fixed, projected]) => {
  const link = document.createElement("button");
  link.textContent = label;
  link.onclick = () => {
    openCase(Number(link.value));
    const selector = dataMode ? $("browse") : $("cases");
    selector.focus({ preventScroll: true });
    selector.scrollIntoView({ block: "nearest" });
  };
  $("examples").append(link);
  return { link, fixed, projected };
});

function shortcuts() {
  const order = sequence();
  const at = order.indexOf(index);
  let available = 0;
  for (const { link, fixed, projected } of examples) {
    const matches = order.filter((n) => {
      const { step, ray } = cases[n].pair;
      return (step.outcome === "pass") === fixed && (ray.outcome === "pass") === projected;
    });
    link.hidden = !matches.length;
    if (link.hidden) continue;
    available++;
    const next = matches.find((n) => order.indexOf(n) > at) ?? matches[0];
    link.setAttribute("aria-current", String(matches.includes(index)));
    link.title = "Show " + cases[next].name + " / " + cases[next].key;
    link.value = next;
  }
  $("examples").hidden = available < 2;
}

function shortReport({ step, ray }) {
  const a = step.steps.length;
  const b = ray.steps.length;
  if (step.outcome === "pass" && ray.outcome === "pass") {
    const accepted = (run) => {
      const photo = run.steps.at(-1);
      const passed = ({ observed }) =>
        observed.filter((o) => o.verdict === "pass").map((o) => o.actor_id);
      const again = passed(photo.confirmation);
      const ids = passed(photo).filter((id) => again.includes(id)).sort((x, y) => x - y);
      const names = new Intl.ListFormat("en-GB").format(ids.map((id) => "#" + id));
      return (ids.length === 1 ? "object " : "objects ") + names;
    };
    const fixed = accepted(step);
    const projected = accepted(ray);
    if (fixed !== projected)
      return (
        `The fixed controller photographed ${fixed} on decision ${a} and the projected one ` +
        `photographed ${projected} on decision ${b}. Any instance of the requested class counts.`
      );
    if (a === b) return `Both controllers photographed ${fixed} on decision ${a}.`;
    return `Both controllers photographed ${fixed}, the fixed one on decision ${a} and the projected one on decision ${b}.`;
  }
  const unfinished = {
    budget: "used all four decisions without a photo",
    give_up: "ended the search without a detection in the last view",
    parse_error: "received an invalid prediction",
  };
  const verdict = (run) => `“${outcomes[run.outcome][0].toLowerCase()}”`;
  if (step.outcome === ray.outcome) {
    if (step.outcome in unfinished) return `Both controllers ${unfinished[step.outcome]}.`;
    const submitted = a === b
      ? `Both controllers submitted a photo on decision ${a}.`
      : `The fixed controller submitted a photo on decision ${a} and the projected one on decision ${b}.`;
    return `${submitted} The engine marked both ${verdict(step)}.`;
  }
  const ending = (run) => {
    if (run.outcome in unfinished) return unfinished[run.outcome];
    const n = run.steps.length;
    if (run.outcome === "pass") return `took an accepted photo on decision ${n}`;
    return `submitted a photo on decision ${n}. The engine marked it ${verdict(run)}`;
  };
  return `The fixed controller ${ending(step)}. The projected controller ${ending(ray)}.`;
}

function selectPair() {
  const current = cases[index];
  if (!dataMode) lastOriginal = index;
  $("source").hidden = !masks;
  $("originals").setAttribute("aria-pressed", String(!dataMode));
  $("data").setAttribute("aria-pressed", String(dataMode));
  $("originals").title = current.original
    ? "View the camera inputs for this pair"
    : `No camera images for ${current.key}. Return to ${cases[lastOriginal].key}.`;
  $("original-select").hidden = dataMode;
  $("source-notice").hidden = true;
  $("browse").hidden = !dataMode;
  $("mask-key").hidden = !dataMode;
  $("data-caption").hidden = !dataMode;
  $("clear-filter").hidden = !library.filtered;
  $("confirm").hidden = !canCheck();
  $("prev").disabled = $("next").disabled = sequence().length < 2;
  $("position").textContent = `${sequence().indexOf(index) + 1} / ${sequence().length}`;
  $("browse").querySelector("span").textContent = library.filtered ? "Filtered pairs" : "Browse pairs";
  $("browse").title = library.filtered ? "Browse filtered pairs" : "Browse all recorded pairs";
  $("cases").value = String(index);
  $("case-id").textContent =
    (dataMode ? "Data replay" : "Original frames") + "　/　" +
    current.key + "　/　" + (current.pair.ray.regime === "near" ? "Narrow" : "Wide") + " start";
  $("target").textContent =
    "Photograph " + (current.name === "Outdoor chair" ? "an " : "a ") + current.name.toLowerCase();
  $("note").textContent = current.note || shortReport(current.pair);
  shortcuts();
}

function show(next, check = false) {
  decision = Math.max(0, Math.min(total() - 1, next));
  checking = check && canCheck() && decision === total() - 1;
  const current = cases[index];
  const bar = $("steps");
  if (bar.children.length !== total()) {
    bar.replaceChildren();
    for (let i = 0; i < total(); i++) {
      const button = document.createElement("button");
      button.textContent = i + 1;
      button.setAttribute("aria-label", "Decision " + (i + 1));
      button.onclick = () => seek(i);
      bar.append(button);
    }
  }
  [...bar.children].forEach((btn, i) => btn.setAttribute("aria-pressed", String(!checking && i === decision)));
  $("confirm").setAttribute("aria-pressed", String(checking));
  $("confirm").setAttribute("aria-label", checking ? "Return to shutter decisions" : "Show shutter confirmation");
  $("mask-description").textContent = checking
    ? "Check shows the fresh mask after each photo. A controller that took none holds its last view."
    : current.original
      ? "This pair also has the original camera frames. Switch views to compare the same decision."
      : "Only the recorded data is available for this pair. The model saw a camera image, never this mask.";
  for (const mode of Object.keys(modes)) render(mode);
  if ($("split-view").open) showFrames();
  const beat = checking ? "shutter check" : `decision ${decision + 1} of ${total()}`;
  $("announcement").textContent =
    `${current.name}, ${current.key}, ${dataMode ? "engine masks" : "original camera frames"}, ${beat}. Fixed: ${$("step").querySelector(".v-badge").textContent}. Projected: ${$("ray").querySelector(".v-badge").textContent}.`;
  // Existing camera links omit the source. Keep their URLs stable.
  const params = new URLSearchParams({ case: current.key, decision: decision + 1 });
  if (dataMode) params.set("view", "data");
  if (checking) params.set("check", "1");
  try {
    history.replaceState(null, "", "#" + params);
  } catch {
    // Some offline previews restrict history access.
  }
}

function pause() {
  if (timer !== null) clearInterval(timer);
  timer = null;
  $("play-icon").setAttribute("d", "M4 2l10 6-10 6z");
  $("play").setAttribute("aria-label", "Play decisions");
  $("play").title = "Play decisions";
}
function seek(i, check = false) {
  pause();
  show(i, check);
}
function play() {
  if (timer !== null) return pause();
  if (decision === total() - 1) show(0);
  $("play-icon").setAttribute("d", "M3 2h4v12H3zM10 2h4v12h-4z");
  $("play").setAttribute("aria-label", "Pause replay");
  $("play").title = "Pause replay";
  timer = setInterval(() => {
    if (decision < total() - 1) show(decision + 1);
    else if (canCheck()) show(decision, true);
    if (decision === total() - 1 && (!canCheck() || checking)) pause();
  }, 1450);
}

function openCase(i, frame, check = false) {
  pause();
  index = i;
  selectPair();
  show(frame ?? total() - 1, check);
}
function movePair(delta) {
  const indices = sequence();
  openCase(indices[(indices.indexOf(index) + delta + indices.length) % indices.length]);
}
function switchSource(data) {
  if (data === dataMode || !masks) return;
  if (data && !$("source-notice").hidden) {
    dataMode = true;
    openCase(previousData.index, previousData.decision, previousData.checking);
    return;
  }
  dataMode = data;
  if (dataMode && !library.indices.includes(index)) library.clear();
  if (dataMode || cases[index].original) openCase(index, decision);
  else {
    previousData = { index, decision, checking };
    const key = cases[index].key;
    openCase(lastOriginal);
    $("source-change").textContent =
      `No camera images were released for ${key}. Showing original frames for ${cases[index].key}.`;
    $("source-notice").hidden = false;
  }
}
function restore() {
  const params = new URLSearchParams(location.hash.slice(1));
  const candidate = cases.findIndex((c) => c.key === params.get("case"));
  const i = candidate < 0 ? 0 : candidate;
  dataMode = !!masks && (params.get("view") === "data" || !cases[i].original);
  if (dataMode && !library.indices.includes(i)) library.clear();
  const value = Number(params.get("decision"));
  openCase(i, Number.isInteger(value) && value > 0 ? value - 1 : undefined, params.get("check") === "1");
}
function updateLayers() {
  for (const key of layers) $("shots").classList.toggle("hide-" + key, !$(key).checked);
  $("shots").classList.toggle("v-clean", !enabled);
  $("v-mask").setAttribute("aria-pressed", String(enabled && layers.some((key) => $(key).checked)));
  document.querySelector(".v-labels").classList.toggle("muted", !enabled);
  if ($("split-view").open) syncOverlays();
}
for (const key of layers)
  $(key).onchange = () => {
    enabled = true;
    updateLayers();
  };
$("v-mask").onclick = () => {
  if (layers.every((key) => !$(key).checked)) {
    for (const key of layers) $(key).checked = true;
    enabled = true;
  } else enabled = !enabled;
  updateLayers();
};

for (const [mode, name] of Object.entries(modes)) {
  const panel = $(mode);
  panel.append($("camera").content.cloneNode(true));
  const title = panel.querySelector("h2");
  title.id = mode + "-heading";
  title.textContent = name;
  panel.querySelector("img").onerror = () => (panel.querySelector(".image-error").hidden = false);
}
originals.forEach((i, ordinal) => {
  const c = cases[i];
  const label =
    String(ordinal + 1).padStart(2, "0") +
    "　" +
    c.name +
    " / " +
    c.key +
    " / " +
    (c.pair.ray.regime === "near" ? "narrow" : "wide");
  $("cases").add(new Option(label, String(i)));
});
$("cases").onchange = () => openCase(Number($("cases").value));
$("prev").onclick = () => movePair(-1);
$("next").onclick = () => movePair(1);
$("final").onclick = () => seek(total() - 1);
$("confirm").onclick = () => seek(total() - 1, !checking);
$("play").onclick = play;
$("camera-count").textContent = originals.length + (originals.length === 1 ? " pair" : " pairs");
$("pair-count").textContent = cases.length + (cases.length === 1 ? " pair" : " pairs");
$("data").onclick = () => switchSource(true);
$("return-data").onclick = () => {
  switchSource(true);
  $("data").focus({ preventScroll: true });
};
$("originals").onclick = () => switchSource(false);
$("browse").onclick = () => {
  pause();
  library.open(index);
};
$("clear-filter").onclick = () => {
  library.clear();
  selectPair();
  $("browse").focus({ preventScroll: true });
};
$("protocol").onclick = () => {
  pause();
  $("method").showModal();
};
$("close").onclick = () => $("method").close();
$("method").onclick = (event) => {
  if (event.target === $("method")) $("method").close();
};
// Compare the two visible frames, including the held final frame of a shorter run.
function syncOverlays() {
  for (const cls of ["v-clean", ...layers.map((key) => "hide-" + key)])
    $("captures").classList.toggle(cls, $("shots").classList.contains(cls));
}
function showFrames() {
  const type = dataMode ? "Engine masks" : "Original frames";
  $("split-title").textContent = type + " · " + cases[index].name + " · " + cases[index].key;
  const captures = ["step", "ray"].map((mode, i) => {
    const panel = $(mode);
    const tag = panel.querySelector(".v-tag").textContent;
    $(i ? "projected-label" : "fixed-label").textContent = modes[mode] + " · " + tag;
    const photo = panel.querySelector(".v-photo").cloneNode(true);
    photo.querySelectorAll(".v-tag, .v-time").forEach((el) => el.remove());
    const img = photo.querySelector("img");
    img.onload = () => (img.style.visibility = "");
    if (img.complete && img.naturalWidth) img.style.visibility = "";
    img.onerror = () => (photo.querySelector(".image-error").hidden = false);
    return photo;
  });
  $("captures").replaceChildren(...captures);
  syncOverlays();
}
const slider = $("reveal");
function slide(value) {
  slider.value = value;
  $("blend").style.setProperty("--split", slider.value + "%");
  slider.setAttribute("aria-valuetext", slider.value + "% fixed, " + (100 - slider.valueAsNumber) + "% projected");
}
function drag(event) {
  const box = slider.getBoundingClientRect();
  slide(Math.round(((event.clientX - box.left) / box.width) * 100));
}
slider.oninput = () => slide(slider.value);
slider.onpointerdown = (event) => {
  if (!event.isPrimary || event.button !== 0) return;
  event.preventDefault();
  slider.focus({ preventScroll: true });
  slider.setPointerCapture(event.pointerId);
  drag(event);
};
slider.onpointermove = (event) => {
  if (slider.hasPointerCapture(event.pointerId)) drag(event);
};
$("split").onclick = () => {
  pause();
  showFrames();
  slide(50);
  $("split-view").showModal();
};
$("centre").onclick = () => {
  slide(50);
  slider.focus();
};
$("split-close").onclick = () => $("split-view").close();
$("split-view").onclick = (event) => {
  if (event.target === $("split-view")) $("split-view").close();
};
$("split-view").onclose = () => $("captures").replaceChildren();
document.addEventListener("keydown", (event) => {
  if (
    $("method").open ||
    $("library").open ||
    $("split-view").open ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    ["SELECT", "INPUT", "TEXTAREA"].includes(event.target.tagName)
  )
    return;
  if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
    event.preventDefault();
    if (event.key === "ArrowRight" && decision === total() - 1 && canCheck())
      seek(decision, true);
    else if (event.key === "ArrowLeft" && checking) seek(decision);
    else seek(decision + (event.key === "ArrowRight" ? 1 : -1));
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) pause();
});
const percentage = (n) => ((100 * n) / summary.pairs).toFixed(1) + "%";
$("total").textContent = "Completion across " + summary.pairs + " pairs";
$("fixed-result").textContent = percentage(summary.step);
$("ray-result").textContent = percentage(summary.ray);
$("comparison").textContent =
  `Fixed turns completed ${summary.step} of ${summary.pairs} tasks. Projected turns completed ${summary.ray}. All starts are on one map.`;
$("sources-help").hidden = !masks;
$("caption").textContent =
  `Qwen3-VL-2B · ${originals.length} camera pairs` +
  (masks ? ` · ${cases.length} data pairs` : "") +
  ` · 768 × 448${offline ? " · Offline" : ""}`;
window.addEventListener("hashchange", restore);
restore();
