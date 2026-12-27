"use strict";

const $ = (id) => document.getElementById(id);
const { cases, images, summary } = JSON.parse($("evidence").textContent);
const offline = !!images;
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
  const target = step.observed[0];
  const panel = $(mode);
  const find = (selector) => panel.querySelector(selector);
  const put = (selector, value) => (find(selector).textContent = value);
  const action = explainAction(step);
  const [status, reason] = outcomes[run.outcome];
  const final = i === last;
  put(".v-badge", final ? status : action);
  find(".v-badge").className = "v-badge" + (final ? (run.outcome === "pass" ? " accept" : " fail") : "");
  put(".v-tag", (decision > last ? "Final · " : "") + (i + 1) + " / " + run.steps.length);
  const inference = Math.round(step.model_ms) + " ms inference";
  const duration = (run.elapsed_ms / 1000).toFixed(2) + " s total";
  put(".v-time", final ? duration : inference);
  put(".pixels", (target?.pixels ?? 0).toLocaleString("en") + " px");
  put(".yaw", target ? angle(target.yaw_error) : "—");
  put(".pitch", target ? angle(target.pitch_error) : "—");
  put(".action", action);
  put(".outcome", final ? inference : "Final · " + status + " · " + duration);
  put(
    ".explain",
    final
      ? reason
      : step.action.kind === "search"
        ? "No detection. Sweep to a new heading and request another image."
        : mode === "step"
          ? "Move by 10° on each axis outside the target window."
          : "Turn by the angle of the ray through the predicted centre.",
  );
  put(
    "pre",
    step.raw +
      "\n\n" +
      JSON.stringify(
        {
          action: step.action,
          matching_instances: step.observed,
          confirmation: step.confirmation?.observed,
          model_ms: step.model_ms,
          jpeg_sha256: step.jpeg_sha256,
        },
        null,
        2,
      ),
  );
  const image = find("img");
  image.alt = modes[mode] + ", " + cases[index].name + ", decision " + (i + 1);
  if (image.dataset.frame !== step.jpeg_sha256) {
    image.dataset.frame = step.jpeg_sha256;
    find(".image-error").hidden = true;
    image.src = offline
      ? "data:image/jpeg;base64," + images[step.jpeg_sha256]
      : "frames/" + step.jpeg_sha256 + ".jpg";
  }
  draw(find("svg"), step);
}

// Keep the seven hand-picked examples separate from the full evaluation.
const outcomeGroups = [
  ["Projected only", false, true],
  ["Fixed only", true, false],
  ["Both pass", true, true],
  ["Neither passes", false, false],
];
const examples = [];
for (const [label, fixed, projected] of outcomeGroups) {
  const indices = cases.flatMap(({ pair }, i) =>
    (pair.step.outcome === "pass") === fixed && (pair.ray.outcome === "pass") === projected ? [i] : [],
  );
  if (!indices.length) continue;
  const link = document.createElement("button");
  link.textContent = label;
  link.onclick = () => {
    openCase(indices.find((i) => i > index) ?? indices[0]);
    $("cases").focus({ preventScroll: true });
    $("cases").scrollIntoView({ block: "nearest" });
  };
  examples.push({ indices, link });
  $("examples").append(link);
}
$("examples").hidden = examples.length < 2;

function show(next) {
  decision = Math.max(0, Math.min(total() - 1, next));
  const current = cases[index];
  for (const { indices, link } of examples) {
    link.setAttribute("aria-current", String(indices.includes(index)));
    const nextIndex = indices.find((i) => i > index) ?? indices[0];
    link.title = "Show " + cases[nextIndex].name + " / " + cases[nextIndex].key;
  }
  $("cases").value = String(index);
  $("case-id").textContent =
    "Paired replay　/　" +
    current.key +
    "　/　" +
    (current.pair.ray.regime === "near" ? "Narrow" : "Wide") +
    " start";
  $("target").textContent =
    "Photograph " + (current.name === "Outdoor chair" ? "an " : "a ") + current.name.toLowerCase();
  $("note").textContent =
    current.note || "Both controllers start from the same camera pose. Each has up to four decisions.";
  const bar = $("steps");
  if (bar.children.length !== total()) {
    bar.replaceChildren();
    for (let i = 0; i < total(); i++) {
      const button = document.createElement("button");
      button.textContent = i + 1;
      button.setAttribute("aria-label", "Decision " + (i + 1));
      button.onclick = () => show(i);
      bar.append(button);
    }
  }
  [...bar.children].forEach((btn, i) => btn.setAttribute("aria-pressed", String(i === decision)));
  for (const mode of Object.keys(modes)) render(mode);
  if ($("split-view").open) showFrames();
  $("announcement").textContent =
    `${current.name}, decision ${decision + 1} of ${total()}. Fixed: ${$("step").querySelector(".v-badge").textContent}. Projected: ${$("ray").querySelector(".v-badge").textContent}.`;
  // File previews can run in a restricted origin without history access.
  try {
    history.replaceState(
      null,
      "",
      "#" + new URLSearchParams({ case: current.key, decision: decision + 1 }),
    );
  } catch {}
}

function openCase(i) {
  index = (i + cases.length) % cases.length;
  show(total() - 1);
}
function restore() {
  const params = new URLSearchParams(location.hash.slice(1));
  index = Math.max(
    0,
    cases.findIndex((c) => c.key === params.get("case")),
  );
  const value = Number(params.get("decision"));
  show(Number.isInteger(value) && value > 0 ? value - 1 : total() - 1);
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
cases.forEach((c, i) => {
  const label =
    String(i + 1).padStart(2, "0") +
    "　" +
    c.name +
    " / " +
    c.key +
    " / " +
    (c.pair.ray.regime === "near" ? "narrow" : "wide");
  $("cases").add(new Option(label, String(i)));
});
$("cases").onchange = () => openCase(Number($("cases").value));
$("prev").onclick = () => openCase(index - 1);
$("next").onclick = () => openCase(index + 1);
$("final").onclick = () => show(total() - 1);
$("protocol").onclick = () => $("method").showModal();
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
  $("split-title").textContent = cases[index].name + " · " + cases[index].key;
  const captures = ["step", "ray"].map((mode, i) => {
    const panel = $(mode);
    const tag = panel.querySelector(".v-tag").textContent;
    $(i ? "projected-label" : "fixed-label").textContent = modes[mode] + " · " + tag;
    const photo = panel.querySelector(".v-photo").cloneNode(true);
    photo.querySelectorAll(".v-tag, .v-time").forEach((el) => el.remove());
    photo.querySelector("img").onerror = () => (photo.querySelector(".image-error").hidden = false);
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
    $("split-view").open ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.target.tagName === "SELECT"
  )
    return;
  if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
    event.preventDefault();
    show(decision + (event.key === "ArrowRight" ? 1 : -1));
  }
});
const percentage = (n) => ((100 * n) / summary.pairs).toFixed(1) + "%";
$("total").textContent = "Completion across " + summary.pairs + " pairs";
$("fixed-result").textContent = percentage(summary.step);
$("ray-result").textContent = percentage(summary.ray);
$("comparison").textContent =
  `Fixed turns completed ${summary.step} of ${summary.pairs} tasks. Projected turns completed ${summary.ray}. The ${cases.length} selected examples come from one map.`;
$("caption").textContent =
  `Qwen3-VL-2B · ${cases.length} selected pairs on one map · 768 × 448 captures${offline ? " · Offline" : ""}`;
window.addEventListener("hashchange", restore);
restore();
