import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { GameSession, normalizeCommand } from "./engine.mjs";

const load = async name => JSON.parse(await readFile(new URL(`../games/${name}.json`, import.meta.url), "utf8"));

assert.equal(normalizeCommand("  idi   na zapad  "), "IDI NA ZAPAD");

const first = new GameSession(await load("svinja"));
assert.equal(first.nodeId, "choice_01");
assert.equal(first.view().art, "CHOICE_01.DAT");
assert.equal(first.submit("2").view.location, "Poglavlje 2");
assert.equal(first.view().art, "CHOICE_02.DAT");
assert.equal(first.submit("9").messages[0], "Izaberi 1, 2 ili 3.");

const firstFinale = new GameSession(await load("svinja"));
for (const choice of ["2", "3", "2", "2", "1", "1", "3", "1", "2", "3"]) {
  assert.equal(firstFinale.submit(choice).kind, "continue");
}
const firstEnding = firstFinale.submit("2");
assert.equal(firstEnding.kind, "ending");
assert.deepEqual(firstEnding.view.sequenceArt, ["EPILOG.DAT"]);

const second = new GameSession(await load("svinja2"));
const initialScene = second.sceneId;
assert.equal(second.view().art, "BEDROOM_INITIAL.DAT");
assert.equal(second.submit("uzmi radio").kind, "stay");
assert.equal(second.sceneId, initialScene);
assert.equal(second.submit("otvori orman").kind, "game_over");
assert.equal(second.submit("d").kind, "restart");
assert.equal(second.sceneId, "bedroom_initial");
second.sceneId = "bedroom_return";
assert.equal(second.submit("otvori vrata").kind, "nested");
assert.equal(second.submit("1").view.location, "Stepenište zgrade");
second.sceneId = "junction_after_shop";
assert.equal(second.submit("idi u mesaru").view.location, "Mesara");

const third = new GameSession(await load("svinja3"));
assert.equal(third.sceneId, "bedroom");
assert.equal(third.submit("definitely unknown").kind, "unknown");
third.sceneId = "park";
assert.equal(third.submit("pogledaj ispod klupe").kind, "nested");
assert.equal(third.submit("19799").view.location, "Svinjolend park");
third.sceneId = "cafe_exterior";
assert.equal(third.submit("udji u cafe").kind, "nested");
assert.equal(third.submit("2").kind, "nested");
assert.equal(third.submit("dacetemikiwonamamaka").view.location, "Kafić");
assert.equal(third.submit("pricaj sa barmenom").kind, "nested");
assert.equal(third.submit("2").view.location, "Kafić");

const finale = new GameSession(await load("svinja3"));
for (const command of [
  "OTVORI VRATA", "UDJI U LIFT", "IDI NA ISTOK", "ISPITAJ PATIKU",
  "VRATI SE", "IDI NA ZAPAD", "IDI NA JUG", "POGLEDAJ ISPOD KLUPE",
  "19799", "ZAPAD", "ZAPAD", "UDJI U CAFE", "2",
  "DACETEMIKIWONAMAMAKA", "ZAPAD"
]) {
  assert.notEqual(finale.submit(command).kind, "unknown", `golden path rejected ${command}`);
}
const ending = finale.submit("ISPITAJ SOLJU");
assert.equal(ending.kind, "ending");
assert.equal(ending.view.status, "ending");
assert.deepEqual(ending.view.sequenceArt.slice(0, 5), ["KR1.DAT", "KR2.DAT", "KR3.DAT", "KR4.DAT", "KR5.DAT"]);
assert.equal(ending.view.sequenceArt.length, 12);

for (const name of ["svinja2", "svinja3"]) {
  const game = await load(name);
  for (const scene of game.scenes) {
    const aliases = new Map();
    for (const action of scene.actions) {
      for (const alias of action.aliases) {
        if (action.shadowed_aliases.includes(alias)) continue;
        assert(
          !aliases.has(alias) || aliases.get(alias) === action.target_offset,
          `${name}:${scene.id} has two live handlers for ${alias}`
        );
        aliases.set(alias, action.target_offset);
      }
    }
  }
}

console.log("engine tests passed");
