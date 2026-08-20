export function normalizeCommand(value) {
  return String(value ?? "").trim().replace(/\s+/g, " ").toUpperCase();
}

const SPECIAL_DESTINATIONS = {
  svinja3: {
    game_over: { kind: "game_over" },
    outside_return: { kind: "scene", scene: "landing" },
    building_return: { kind: "scene", scene: "building_front" }
  }
};

const SCENE_LABELS = {
  svinja2: {
    bedroom_initial: "Soba — početak",
    stair_chase: "Stepenište zgrade",
    window_escape: "Bekstvo kroz prozor",
    outside_home: "Ispred zgrade",
    west_street: "Ulica zapadno od kuće",
    container_street: "Ulica kod kontejnera",
    bedroom_return: "Povratak u sobu",
    junction: "Raskrsnica kod prodavnice",
    dark_street: "Mračna ulica",
    butcher_shop: "Mesara",
    junction_after_butcher: "Raskrsnica kod mesare",
    shop: "Prodavnica",
    junction_after_shop: "Raskrsnica kod prodavnice",
    alley_web: "Ćorsokak sa paučinom",
    junction_after_web: "Povratak na raskrsnicu",
    confrontation: "Završni obračun"
  },
  svinja3: {
    bedroom: "Soba",
    landing: "Hodnik i lift",
    neighbor_room: "Komšijina soba",
    building_front: "Ispred zgrade",
    street: "Ulica",
    park: "Svinjolend park",
    bridge: "Most u parku",
    cafe_exterior: "Ispred kafića",
    bar: "Kafić",
    toilet: "WC kafića",
    container: "Kod kontejnera"
  }
};

const NESTED = {
  svinja2: {
    "0x3941": {
      prompt: "Izbor (1/2)",
      options: {
        "1": { scene: "stair_chase" },
        "2": { scene: "bedroom_return" }
      }
    }
  },
  svinja3: {
    "0x3004": {
      prompt: "SIFRA",
      options: {
        "19799": {
          scene: "park",
          messages: [
            "NEMOGUCE! Kako si pogodio... Mora da si varao :0), otvorio si kutiju i u njoj si",
            "nasao papiric (oh, ne opet) na kome pise neka bolestina : DACETEMIKIWONAMAMAKA.",
            "Hmmmmmz... Sta li je ovo? Ali, 'ajde da nastavimo sa nasom bolesnom avanturom..."
          ]
        }
      },
      failure: ["Nope... Nije tacno... Udri malo glavom... Seti se, tj. provali :)"]
    },
    "0x40ba": {
      prompt: "Izbor Br. (1/2/3)",
      options: {
        "1": {
          gameOver: true,
          messages: [
            "CUVAR : Sta????? Ma dodji ovamo... !@#$%",
            "Cuvar te je uhvatio i poceo da te bije i bije do imbecilnosti dok ti sva mast nije iscurela... A ondaK si umro...",
            "GAME OVER, MAN :("
          ]
        },
        "2": {
          next: {
            prompt: "SIFRA",
            options: {
              "DACETEMIKIWONAMAMAKA": {
                scene: "bar",
                messages: ["CUVAR : U redu... Ajd' ulazi!", "Jupiiiii!!! Uspeli smo... A sada... Let's ROLL (tm) :)"]
              }
            },
            failure: ["CUVAR : Nope... Nije tacna... Aj vidimo se! Vise srece sledeci put!"],
            failureScene: "cafe_exterior"
          },
          messages: ["CUVAR : Koja je sifra?", "Uh-oh... Sta cemo sad??? Koja li je sifra???"]
        },
        "3": {
          scene: "cafe_exterior",
          messages: ["CUVAR : Bezi ondaK... Bolje ti je :>>>", "Bas je seljak, zar ne??? :)))"]
        }
      }
    },
    "0x5064": {
      prompt: "Izbor Br. (1/2/3)",
      options: {
        "1": { scene: "bar", messages: ["BARMEN : Evo, nista... Smaram se po ceo dan :(", "Hm. Pa sta si ocekivao od debila i da radi..."] },
        "2": { scene: "bar", messages: ["BARMEN : Eve ti... To ti je 3 kile masti...", "Uzeo si malo PIVE i izmastiJo se... Pocele su malo i bale da ti cure :)"] },
        "3": { scene: "bar", messages: ["BARMEN : Evo nikako... Retko ko vise dolazi ovamo...", "Pa ne znam ni ja koji smo moj mi dolazili ovamo... Ovde stvarno STINX :>"] }
      }
    }
  }
};

function lines(values) {
  return (values || []).map(value => String(value).trimEnd()).filter(Boolean);
}

export class GameSession {
  constructor(game) {
    this.game = game;
    this.restart();
  }

  restart() {
    this.status = "playing";
    this.pending = null;
    this.sequenceArt = [];
    this.turns = 0;
    this.sceneId = this.game.scenes?.[0]?.id ?? null;
    this.nodeId = this.game.start_node ?? null;
    return this.view();
  }

  get scene() {
    return this.game.scenes?.find(scene => scene.id === this.sceneId) ?? null;
  }

  get node() {
    return this.game.nodes?.find(node => node.id === this.nodeId) ?? null;
  }

  suggestions() {
    if (this.pending?.options) return Object.keys(this.pending.options);
    if (this.game.interaction_model === "numbered_choice") {
      return this.node?.options.map(option => `${option.value} — ${option.label}`) ?? [];
    }
    return this.scene?.actions
      .filter(action => action.shadowed_aliases.length < action.aliases.length)
      .map(action => action.aliases.find(alias => !action.shadowed_aliases.includes(alias)))
      .filter(Boolean) ?? [];
  }

  view() {
    return {
      status: this.status,
      interactionModel: this.game.interaction_model,
      title: this.game.title,
      location: this.scene
        ? (SCENE_LABELS[this.game.game_id]?.[this.scene.id] ?? this.scene.label)
        : (this.node ? `Poglavlje ${Number(this.node.id.slice(-2))}` : "Igra je završena"),
      art: this.scene?.art ?? this.node?.art ?? null,
      sequenceArt: this.sequenceArt,
      sceneText: lines(this.scene?.entry_literals).filter(text =>
        text.trim() !== ">" && !/^[ \\]*[A-Z0-9]+\.DAT$/i.test(text)
      ),
      promptEvidence: this.node?.prompt_evidence ?? [],
      options: this.node?.options ?? [],
      prompt: this.pending?.prompt ?? (this.game.interaction_model === "numbered_choice" ? "Izaberi 1, 2 ili 3" : "Šta ćeš da uradiš?"),
      suggestions: this.suggestions(),
      turns: this.turns
    };
  }

  submit(rawInput) {
    const input = normalizeCommand(rawInput);
    if (!input) return { messages: ["Unesi komandu."], view: this.view() };
    if (this.status !== "playing") return { messages: ["Igra je završena. Pokreni novu igru."], view: this.view() };
    this.turns += 1;
    if (this.pending) return this.resolvePending(input);
    if (this.game.interaction_model === "numbered_choice") return this.choose(input);
    return this.command(input);
  }

  choose(input) {
    const option = this.node?.options.find(option => String(option.value) === input);
    if (!option) return { messages: ["Izaberi 1, 2 ili 3."], view: this.view() };
    const messages = lines(option.narrative);
    if (option.outcome === "continue") this.nodeId = option.next_node;
    else {
      this.status = option.outcome;
      this.sequenceArt = option.sequence_art || [];
    }
    return { messages, kind: option.outcome, view: this.view() };
  }

  command(input) {
    const action = this.scene?.actions.find(action =>
      action.aliases.some(alias => normalizeCommand(alias) === input && !action.shadowed_aliases.includes(alias))
    );
    if (!action) return { messages: ["Ne razumem te... Pokusaj drugacije."], kind: "unknown", view: this.view() };

    const messages = lines(action.display_literals || action.evidence_literals);
    if (action.behavior === "restart") {
      this.restart();
      return { messages: ["— NOVA IGRA —"], kind: "restart", view: this.view() };
    }
    if (action.behavior === "quit") {
      this.status = "quit";
      return { messages: messages.length ? messages : ["Igra je završena."], kind: "quit", view: this.view() };
    }
    if (action.behavior === "ending") {
      this.status = "ending";
      this.sequenceArt = action.sequence_art || [];
      return { messages, kind: "ending", view: this.view() };
    }
    if (action.behavior === "game_over_interaction") {
      this.sequenceArt = action.sequence_art || [];
      this.pending = {
        prompt: "Da li hoces ponovo da igras? (D/N)",
        options: { D: { restart: true }, N: { quit: true } }
      };
      return { messages, kind: "game_over", view: this.view() };
    }
    if (action.behavior === "nested_interaction") {
      const nested = NESTED[this.game.game_id]?.[action.target_offset];
      if (nested) this.pending = nested;
      return { messages, kind: "nested", view: this.view() };
    }
    if (action.behavior === "transition") {
      return this.transition(action.reachable_scenes[0], messages);
    }
    return { messages, kind: "stay", view: this.view() };
  }

  resolvePending(input) {
    const pending = this.pending;
    const outcome = pending.options?.[input];
    if (!outcome) {
      const messages = lines(pending.failure || ["Pogresan izbor. Pokusaj ponovo."]);
      if (pending.failureScene) {
        this.sceneId = pending.failureScene;
        this.pending = null;
      }
      return { messages, kind: "invalid", view: this.view() };
    }
    const messages = lines(outcome.messages);
    if (outcome.restart) {
      this.restart();
      return { messages: messages.concat("— NOVA IGRA —"), kind: "restart", view: this.view() };
    }
    if (outcome.quit) {
      this.status = "quit";
      this.pending = null;
      return { messages: messages.concat("Igra je završena."), kind: "quit", view: this.view() };
    }
    if (outcome.gameOver) {
      this.sequenceArt = this.game.progression?.game_over_art
        ? [this.game.progression.game_over_art]
        : [];
      this.pending = { prompt: "Da li hoćeš ponovo da igraš? (D/N)", options: { D: { restart: true }, N: { quit: true } } };
      return { messages, kind: "game_over", view: this.view() };
    }
    if (outcome.next) {
      this.pending = outcome.next;
      return { messages, kind: "nested", view: this.view() };
    }
    this.pending = null;
    if (outcome.scene) this.sceneId = outcome.scene;
    return { messages, kind: "transition", view: this.view() };
  }

  transition(destination, messages) {
    const special = SPECIAL_DESTINATIONS[this.game.game_id]?.[destination];
    if (special?.kind === "scene") destination = special.scene;
    if (special?.kind === "game_over") {
      this.pending = { prompt: "Da li hoćeš ponovo da igraš? (D/N)", options: { D: { restart: true }, N: { quit: true } } };
      return { messages: messages.concat("GAME OVER"), kind: "game_over", view: this.view() };
    }
    if (this.game.scenes.some(scene => scene.id === destination)) this.sceneId = destination;
    return { messages, kind: "transition", view: this.view() };
  }
}
