// Exerce les deux scripts, de la présence jusqu'à la réception du paquet de monde.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const mode = process.argv[2];
const handlers = {};
const server = vm.createContext({
  console,
  Java: { loadClass: () => class {} },
  Platform: { isLoaded: () => false },
  NetworkEvents: { dataReceived: (channel, handler) => (handlers[channel] = handler) },
  ServerEvents: { tick() {} },
});
vm.runInContext(fs.readFileSync("serveur/assistant_ia_serveur.js", "utf8"), server);
const clientSource = fs.readFileSync("jeu/assistant_ia.js", "utf8");
let packet;
const client = vm.createContext({
  str: String,
  premiereValeur: (f) => f[0](),
  nombre: (f) => f[0](),
  contexte: {},
  contexteCourant() {
    return thisContext;
  },
  memeContexte: () => true,
  Visuels: {
    receptionDistante(ticket, dim, json) {
      packet = { ticket, dim, rows: JSON.parse(json), json };
    },
  },
  Echanges: { erreurMonde: () => "", transmettreMonde() {} },
});
const thisContext = {};
vm.runInContext(
  clientSource.slice(
    clientSource.indexOf("function lirePartie("),
    clientSource.indexOf("NetworkEvents.dataReceived('assistant_ia_monde'"),
  ),
  client,
);
class Other {}
class Hatch {}
class Generator {}
const types = {
  chest: Other,
  barrel: Other,
  fil: Other,
  bus: Other,
  hatch: Hatch,
  capacites: {
    INPUT_ENERGY: { isApplicable: (type) => type === "in" },
    OUTPUT_ENERGY: { isApplicable: (type) => type === "out" },
  },
  generateur: Generator,
  eu: { CAP: {} },
  gt: { V: [32], VN: ["LV"] },
};
server.typesVisuels = () => types;
server.droitMachine = (_, machine) => machine.access;
let blocks = [];
const level = {
  dimension: "test:world",
  mayInteract: (_, p) => p.access !== false,
  getBlock: (p) => p.block,
  getChunkSource: () => ({
    getChunkNow: (cx, cz) => ({
      getBlockEntitiesPos: () =>
        blocks.filter((p) => Math.floor(p.x / 16) === cx && Math.floor(p.z / 16) === cz),
    }),
  }),
};
const player = {
  x: 0,
  y: 0,
  z: 0,
  getName: () => ({ getString: () => "test" }),
  getX: () => 0,
  getZ: () => 0,
  level,
  sendData: (_, d) =>
    client.recevoirMonde({ data: { getInt: (k) => d[k], getString: (k) => d[k] || "" } }),
};
let reasons = [];
function reason(dir, cap) {
  return {
    contents: { getKey: () => "gtceu.recipe_logic.insufficient_" + dir },
    siblings: [{ contents: { getKey: () => "recipe.capability." + cap + ".name" } }],
  };
}
function add(id, x, y, z, machine = {}) {
  const pos = { x, y, z, getX: () => x, getY: () => y, getZ: () => z };
  const logic = {
    getStatus: () => "IDLE",
    getProgress: () => 0,
    getDuration: () => 0,
    getWaitingReason: () => null,
    isWaiting: () => false,
    isIdle: () => true,
    getFailureReasonMap: () => ({ values: () => reasons }),
  };
  Object.assign(machine, {
    getRecipeLogic: () => logic,
    getFrontFacing: () => "north",
    access: true,
  });
  pos.block = { id, x, y, z, pos, entity: { metaMachine: machine } };
  blocks.push(pos);
  return machine;
}
function scan(opts) {
  const ticket = "00000000-0000-0000-0000-000000000001:" + opts;
  handlers.assistant_ia_present({ player, data: { getString: () => ticket } });
  server.scannerPour(player, []);
  assert.equal(packet.ticket, ticket);
  assert.equal(packet.dim, "test:world");
  return packet.rows;
}
const eu = reason("in", "eu");
if (mode === "wire") {
  reasons = [eu];
  add("gtceu:lv_electric_furnace", 1, 0, 0);
  const wire = add("gtceu:lv_wiremill", 2, 0, 0);
  const hatch = Object.assign(new Hatch(), {
    getDefinition: () => ({ getBlock: () => "in" }),
    getPos: () => ({}),
    access: true,
    energyContainer: { getInputVoltage: () => 32, getInputAmperage: () => 2 },
  });
  const dynamo = Object.assign(new Hatch(), {
    getPos: () => ({}),
    access: false,
    getDefinition: () => ({ getBlock: () => "out" }),
    energyContainer: null,
  });
  add("gtceu:large_wiremill", 3, 0, 0, { isFormed: () => true, getParts: () => [hatch, dynamo] });
  const rows = scan("ENTREE,BATTERIE,AE2");
  assert.deepEqual(
    rows.filter((r) => r[4] === "BATTERIE").map((r) => r[0]),
    [1, 2, 3],
  );
  assert.equal(rows.find((r) => r[4] === "ENTREE")[6], "Entrée max · 2 A LV");
  for (const access of [false, null]) {
    wire.access = hatch.access = access;
    const kept = scan("ENTREE,BATTERIE");
    assert.deepEqual(
      kept.map((r) => [r[0], r[4]]),
      [
        [1, "BATTERIE"],
        [3, "BATTERIE"],
      ],
    );
  }
} else if (mode === "alerts") {
  add("gtceu:lv_electric_furnace", 0, 0, 0);
  for (const cap of ["item", "fluid"]) {
    const out = reason("out", cap);
    for (const order of [
      [eu, out],
      [out, eu],
    ]) {
      reasons = order;
      for (const options of ["SORTIE", "BATTERIE", "BATTERIE,SORTIE"])
        assert.deepEqual(
          scan(options)
            .map((r) => r[4])
            .sort(),
          options.split(",").sort(),
        );
    }
    for (const [causes, expected] of [
      [[eu], ["BATTERIE"]],
      [[out], ["SORTIE"]],
      [[], []],
    ]) {
      reasons = causes;
      assert.deepEqual(
        scan("BATTERIE,SORTIE").map((r) => r[4]),
        expected,
      );
    }
  }
} else {
  reasons = [eu];
  for (let i = 180; i >= 0; i--)
    add("gtceu:" + (mode === "chars" ? "f".repeat(145) : "furnace"), i % 13, Math.floor(i / 13), 0);
  if (mode === "chars") blocks.shift();
  const rows = scan("BATTERIE");
  assert.equal(rows[0][0], 0);
  assert.equal(rows[0][1], 0);
  assert.ok(packet.json.length <= 20000);
  if (mode === "count") assert.equal(rows.length, 180);
  else {
    assert.ok(rows.length > 0 && rows.length < 180);
    assert.ok(packet.json.length + JSON.stringify(rows.at(-1)).length + 1 > 20000);
  }
  const first = packet.json;
  blocks.reverse();
  scan("BATTERIE");
  assert.equal(packet.json, first);
  blocks = [];
  assert.deepEqual(scan("BATTERIE"), []);
}
