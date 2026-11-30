// Banc d'essai hors jeu du relevé de réseau du script serveur, avec des simulations de KubeJS et de
// GregTech : coffre -> Small Tin Item Pipe (LV Conveyor) -> LV Electric Furnace -> coffre de sortie.
// Usage : node serveur_reseau.js <script serveur> <fichier de sortie JSON>
const fs = require("fs"), vm = require("vm")
const FACES = ['down', 'up', 'north', 'south', 'west', 'east']
const DIRS = FACES.map(n => ({ name: n, toString() { return n } }))
class ArrayList { constructor(x) { this.items = Array.from(x.items || x) } iterator() { let i = 0, a = this.items; return { hasNext: () => i < a.length, next: () => a[i++] } } }
class BlockPos { constructor(x, y, z) { this.x = x; this.y = y; this.z = z } getX() { return this.x } getY() { return this.y } getZ() { return this.z } }
// Un tableau Java vu par Rhino : length et indices seulement, toute autre lecture lève une erreur.
function tableauJava(valeurs, classe) {
  return new Proxy(valeurs, {
    get(cible, cle) {
      if (typeof cle === 'symbol' || cle === 'length' || /^[0-9]+$/.test(cle)) return cible[cle]
      throw new Error('InternalError: Java class "[L' + classe + ';" has no public instance field or method named "' + cle + '".')
    }
  })
}
const handlers = {}, ticks = []
const sent = []
const world = new Map()
const key = (x, y, z) => x + ',' + y + ',' + z
function stack(id, n) { return { id, getCount: () => n, isEmpty: () => n <= 0 } }
function inventory(items) { return { getSlots: () => items.length, getStackInSlot: i => items[i] } }
function covers(map) { return { getCoverAtSide: d => map[d.name] || null } }
function pipe(id, conns, props, coverMap) {
  return { getConnections: () => 1, getNodeData: () => props, isConnected: d => conns.includes(d.name), isBlocked: () => false,
    getCoverContainer: () => covers(coverMap || {}), getCapability: () => ({ orElse: () => null }) }
}
const tin = { getTransferRate: () => 0.25, getPriority: () => 4096 }
const conveyor = { getAttachItem: () => ({ id: 'gtceu:lv_conveyor_module', isEmpty: () => false }), getTransferRate: () => 8, getIo: () => 'IN',
  getDistributionMode: () => 'INSERT_FIRST', getManualIOMode: () => 'DISABLED', isWorkingEnabled: () => true,
  getFilterHandler: () => ({ getFilterItem: () => ({ isEmpty: () => true }) }) }
const recipeLogic = { getStatus: () => 'WORKING', getProgress: () => 20, getDuration: () => 64, getWaitingReason: () => null,
  getLastRecipe: () => ({ id: 'gtceu:electric_furnace/smelt_iron_dust', parallels: 1 }) }
const furnace = {
  getDefinition: () => ({ getTier: () => 1 }), getFrontFacing: () => DIRS[2], hasAutoOutputItem: () => true,
  getOutputFacingItems: () => DIRS[5], isAutoOutputItems: () => true, hasAutoOutputFluid: () => false,
  getRecipeLogic: () => recipeLogic, getOverclockTier: () => 1,
  energyContainer: { getEnergyStored: () => 1200, getEnergyCapacity: () => 16000, getInputVoltage: () => 32, getInputAmperage: () => 2, getOutputVoltage: () => 0, getOutputAmperage: () => 0 },
  importItems: inventory([stack('gtceu:iron_dust', 3)]), exportItems: inventory([stack('minecraft:iron_ingot', 0)]),
  importFluids: null, exportFluids: null, getCoverContainer: () => covers({})
}
function put(p, id, entity, inv) { world.set(key(...p), { id, entity, inventory: inv || null, x: p[0], y: p[1], z: p[2], properties: { get: k => k === 'type' ? 'single' : 'north' } }) }
put([0, 64, 0], 'minecraft:chest', { getCapability: () => ({ orElse: () => null }) }, inventory([stack('gtceu:iron_dust', 120)]))
put([1, 64, 0], 'gtceu:tin_small_item_pipe', pipe('t', ['west', 'east'], tin, { west: conveyor }))
put([2, 64, 0], 'gtceu:tin_small_item_pipe', pipe('t', ['west', 'east'], tin))
put([3, 64, 0], 'gtceu:lv_electric_furnace', { metaMachine: furnace, getCapability: () => ({ orElse: () => null }) })
put([4, 64, 0], 'minecraft:chest', { getCapability: () => ({ orElse: () => null }) }, inventory([stack('minecraft:iron_ingot', 40)]))
put([9, 64, 9], 'minecraft:chest', { getCapability: () => ({ orElse: () => null }) }, inventory([]))  // isolé, proche
const level = {
  dimension: 'minecraft:overworld',
  isLoaded: () => true, mayInteract: () => true,
  getBlock: pos => { const b = world.get(key(pos.x, pos.y, pos.z)); return b ? Object.assign({ pos }, b) : { pos, id: 'minecraft:air', entity: null, x: pos.x, y: pos.y, z: pos.z } },
  getChunkSource: () => ({ getChunkNow: (cx, cz) => ({ getBlockEntitiesPos: () => [...world.values()].filter(b => Math.floor(b.x / 16) === cx && Math.floor(b.z / 16) === cz).map(b => new BlockPos(b.x, b.y, b.z)) }) })
}
const player = { level, getName: () => ({ getString: () => 'Ben' }), getX: () => 2.5, getY: () => 64, getZ: () => 3.5, sendData: (c, d) => sent.push([c, d]) }
const Java = { loadClass: name => ({
  'java.util.ArrayList': ArrayList, 'net.minecraft.core.BlockPos': BlockPos,
  'net.minecraft.core.Direction': { values: () => tableauJava(DIRS, 'net.minecraft.core.Direction') },
  'com.gregtechceu.gtceu.common.machine.owner.MachineOwner': { canOpenOwnerMachine: () => true },
  'net.minecraftforge.common.capabilities.ForgeCapabilities': { FLUID_HANDLER: 'fh' },
  'net.minecraftforge.registries.ForgeRegistries': { FLUIDS: { getKey: () => 'minecraft:water' } }
})[name] || (() => { throw new Error('classe inconnue ' + name) })() }
const ctx = { Java, console, Platform: { isLoaded: () => false },
  NetworkEvents: { dataReceived: (c, f) => { handlers[c] = f } }, ServerEvents: { tick: f => ticks.push(f) } }
vm.createContext(ctx)
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx)
const data = { getInt: k => ({ n: 7, x: 3, y: 64, z: 0 })[k], contains: k => k === 'x', getString: () => 'minecraft:overworld' }
handlers['assistant_ia_reseau']({ data, player })
for (let i = 0; i < 80 && sent.length === 0; i++) ticks.forEach(f => f({ server: { players: [player] } }))
if (sent.length === 0) { console.log('AUCUN ENVOI'); process.exit(1) }
const [canal, d] = sent[0]
let json = ''
for (let i = 0; i < d.n; i++) json += d['p' + i]
const trame = JSON.parse(json)
fs.writeFileSync(process.argv[3], JSON.stringify({ canal, parties: d.n, trame }))
