import { access, readdir, readFile, stat } from "node:fs/promises";
import path from "node:path";

const outputRoot = path.resolve(process.argv[2] || "dist-pages");
const requiredFiles = new Set([
  "index.html",
  "404.html",
  "rewrite/web/index.html",
  "rewrite/web/styles.css",
  "rewrite/web/app.js",
  "rewrite/web/engine.mjs"
]);

async function walk(directory, prefix = "") {
  const files = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const relative = path.posix.join(prefix, entry.name);
    if (entry.isDirectory()) files.push(...await walk(path.join(directory, entry.name), relative));
    else files.push(relative);
  }
  return files;
}

function collectArt(value, destination = []) {
  if (Array.isArray(value)) {
    for (const item of value) collectArt(item, destination);
    return destination;
  }
  if (!value || typeof value !== "object") return destination;

  if (typeof value.art === "string" && value.art) destination.push(value.art);
  if (Array.isArray(value.sequence_art)) {
    destination.push(...value.sequence_art.filter(item => typeof item === "string" && item));
  }
  for (const [key, child] of Object.entries(value)) {
    if (key !== "art" && key !== "sequence_art") collectArt(child, destination);
  }
  return destination;
}

function deployedArtPath(gameId, art) {
  if (art.toLowerCase().endsWith(".png")) {
    return path.posix.join("analysis/assets", gameId, art);
  }
  const png = art.replace(/\.dat$/i, "").toLowerCase() + ".png";
  return path.posix.join("analysis/assets", gameId, "screens", png);
}

const files = await walk(outputRoot);
for (const file of requiredFiles) {
  if (!files.includes(file)) throw new Error(`Nedostaje obavezni fajl: ${file}`);
}

const forbidden = files.filter(file => /\.(?:exe|asm|dat|ansi|txt|ico)$/i.test(file));
if (forbidden.length) throw new Error(`Pages paket sadrži razvojne fajlove:\n${forbidden.join("\n")}`);

for (const gameId of ["svinja", "svinja2", "svinja3"]) {
  const gameFile = path.join(outputRoot, "rewrite/games", `${gameId}.json`);
  const game = JSON.parse(await readFile(gameFile, "utf8"));
  for (const art of new Set(collectArt(game))) {
    const relative = deployedArtPath(game.game_id, art);
    await access(path.join(outputRoot, relative)).catch(() => {
      throw new Error(`${game.game_id}: grafika nije spakovana: ${relative}`);
    });
  }
}

let bytes = 0;
for (const file of files) bytes += (await stat(path.join(outputRoot, file))).size;
console.log(`Pages provera je prošla: ${files.length} fajlova, ${(bytes / 1024 / 1024).toFixed(2)} MiB.`);
