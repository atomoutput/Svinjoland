import { GameSession } from "./engine.mjs";

const GAME_META = [
  { id: "svinja", number: "01", year: "1998", subtitle: "Originalna avantura na brojeve", icon: "../../analysis/assets/svinja/icon.png" },
  { id: "svinja2", number: "02", year: "1999", subtitle: "Košmar se nastavlja", icon: "../../analysis/assets/svinja2/icon.png" },
  { id: "svinja3", number: "03", year: "2000", subtitle: "Svinja zauvek", icon: "../../analysis/assets/svinja3/icon.png" }
];

const STATUS_LABELS = {
  playing: "IGRA U TOKU",
  ending: "KRAJ IGRE",
  game_over: "GAME OVER",
  quit: "ZAVRŠENO"
};

const $ = selector => document.querySelector(selector);
const launcher = $("#launcher");
const player = $("#player");
const transcript = $("#transcript");
const input = $("#game-input");
let session = null;
let lastRenderedNode = null;
let lastRenderedScene = null;

function createGameCards() {
  const grid = $("#game-grid");
  for (const meta of GAME_META) {
    const button = document.createElement("button");
    button.className = "game-card";
    button.type = "button";
    button.innerHTML = `
      <span class="card-number">${meta.number}</span>
      <img src="${meta.icon}" alt="" width="48" height="48">
      <span class="card-year">${meta.year}</span>
      <strong>${meta.id === "svinja" ? "Svinjoland" : `Svinjoland ${meta.number.slice(-1)}`}</strong>
      <span>${meta.subtitle}</span>
      <i>Pokreni igru &gt;&gt;</i>`;
    button.addEventListener("click", () => launch(meta));
    grid.append(button);
  }
}

async function launch(meta) {
  let response;
  try {
    response = await fetch(`../games/${meta.id}.json`);
    if (!response.ok) throw new Error(`Ne mogu da učitam ${meta.id}.json`);
    session = new GameSession(await response.json());
  } catch (error) {
    launcher.querySelector(".content-note").textContent = `${error.message}. Ovu verziju treba pokrenuti preko lokalnog veb-servera.`;
    return;
  }
  history.replaceState(null, "", `?game=${meta.id}`);
  document.body.classList.add("game-active");
  launcher.hidden = true;
  player.hidden = false;
  player.classList.add("player-artwork");
  transcript.replaceChildren();
  lastRenderedNode = null;
  lastRenderedScene = null;
  $("#window-title").textContent = `${session.game.title} — igra`;
  $("#status-text").textContent = "Igra je pokrenuta";
  appendLine("system", `${session.game.title} je učitan.`);
  appendLine("system", session.game.interaction_model === "numbered_choice"
    ? "Izaberite odgovor brojem 1, 2 ili 3."
    : "Ukucajte komandu na srpskom. Velika i mala slova se ne razlikuju.");
  render();
  input.focus({ preventScroll: true });
}

function artPath(art) {
  if (!art) return null;
  if (art.toLowerCase().endsWith(".png")) {
    return `../../analysis/assets/${session.game.game_id}/${art}`;
  }
  return `../../analysis/assets/${session.game.game_id}/screens/${art.replace(/\.dat$/i, "").toLowerCase()}.png`;
}

function sceneArt(view) {
  if (view.sequenceArt[0] || view.art) return artPath(view.sequenceArt[0] || view.art);
  if (session.game.game_id === "svinja2") return "../../analysis/assets/svinja2/intro.gif";
  return null;
}

function render() {
  const view = session.view();
  $("#game-kicker").textContent = session.game.game_id.toUpperCase();
  $("#scene-title").textContent = view.status === "ending" ? "Kraj" : view.location;
  $("#scene-counter").textContent = `${view.turns.toString().padStart(2, "0")} UNETIH KOMANDI`;
  $("#terminal-title").textContent = session.game.title;
  $("#terminal-mode").textContent = STATUS_LABELS[view.status] || view.status.toUpperCase();
  $("#prompt-label").textContent = view.interactionModel === "numbered_choice" ? "#" : ">";
  $("#input-help").textContent = view.prompt;
  input.placeholder = view.status === "playing" ? view.prompt : "Pokrenite novu igru";
  input.disabled = view.status !== "playing";

  const image = $("#scene-image");
  const placeholder = $("#scene-placeholder");
  const path = sceneArt(view);
  image.hidden = !path;
  placeholder.hidden = Boolean(path);
  if (path) {
    image.src = path;
    image.alt = `${view.location} — ${session.game.game_id === "svinja3" ? "sačuvana originalna" : "rekonstruisana"} grafika`;
  }
  $("#art-caption").textContent = path
    ? (session.game.game_id === "svinja3" ? "ORIGINALNA GRAFIKA" : "NOVA REKONSTRUISANA GRAFIKA")
    : "TEKSTUALNI PRIKAZ";

  const suggestions = $("#suggestions");
  suggestions.replaceChildren();
  for (const suggestion of view.suggestions) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = suggestion;
    button.addEventListener("click", () => {
      input.value = suggestion.split(" — ")[0];
      input.focus({ preventScroll: true });
    });
    suggestions.append(button);
  }

  if (view.interactionModel === "numbered_choice" && view.status === "playing") {
    if (lastRenderedNode !== session.nodeId) {
      appendLine("scene", view.promptEvidence.join("\n"), session.nodeId);
      for (const option of view.options) appendLine("option", `${option.value} — ${option.label}`);
      lastRenderedNode = session.nodeId;
    }
  } else if (view.status === "playing" && lastRenderedScene !== session.sceneId) {
    for (const sceneLine of view.sceneText) appendLine("scene", sceneLine);
    lastRenderedScene = session.sceneId;
  }
}

function appendLine(kind, value, node = "") {
  if (!value) return;
  const line = document.createElement("div");
  line.className = `line line-${kind}`;
  line.dataset.node = node;
  line.textContent = value;
  transcript.append(line);
  followTranscript();
}

function followTranscript() {
  // Layout can grow once wrapping and images settle. Following it on the next
  // two paint frames keeps the newest line visible without scrolling the page.
  requestAnimationFrame(() => {
    transcript.scrollTop = transcript.scrollHeight;
    requestAnimationFrame(() => {
      transcript.scrollTop = transcript.scrollHeight;
    });
  });
}

function appendSequence(artFiles) {
  const gallery = document.createElement("div");
  gallery.className = "ending-gallery";
  for (const art of artFiles) {
    const image = document.createElement("img");
    image.src = artPath(art);
    image.alt = `${art} — sačuvani završni ekran`;
    image.addEventListener("load", followTranscript, { once: true });
    gallery.append(image);
  }
  transcript.append(gallery);
  followTranscript();
}

$("#input-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!session || !input.value.trim()) return;
  const entered = input.value;
  input.value = "";
  appendLine("input", entered);
  const result = session.submit(entered);
  for (const message of result.messages) appendLine(result.kind === "game_over" ? "danger" : "output", message);
  if (result.kind === "ending" && result.view.sequenceArt.length) {
    appendSequence(result.view.sequenceArt);
  }
  if (result.kind === "restart") {
    lastRenderedNode = null;
    lastRenderedScene = null;
  }
  render();
});

$("#restart-button").addEventListener("click", () => {
  session.restart();
  transcript.replaceChildren();
  lastRenderedNode = null;
  lastRenderedScene = null;
  appendLine("system", "— NOVA IGRA —");
  render();
  input.focus({ preventScroll: true });
});

$("#home-button").addEventListener("click", () => {
  session = null;
  history.replaceState(null, "", location.pathname);
  document.body.classList.remove("game-active");
  player.hidden = true;
  player.classList.remove("player-artwork");
  launcher.hidden = false;
  $("#window-title").textContent = "Svinjoland — kompletna trilogija";
  $("#status-text").textContent = "Spremno";
});

$("#menu-home").addEventListener("click", () => $("#home-button").click());

function updateClock() {
  $("#clock").textContent = new Intl.DateTimeFormat("sr-Latn", {
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date());
}

updateClock();
setInterval(updateClock, 30000);

createGameCards();
const requestedGame = new URLSearchParams(location.search).get("game");
const requestedMeta = GAME_META.find(meta => meta.id === requestedGame);
if (requestedMeta) launch(requestedMeta);
