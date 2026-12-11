// Banc d'essai hors jeu du relevé des patterns AE2 du script serveur, avec des simulations de KubeJS,
// d'AE2 et de GregTech. Un réseau ME de 30 nœuds porte un Pattern Provider (LV Macerator), un
// ME Pattern Buffer (Large Chemical Reactor) et un provider dans une zone protégée ; un second
// réseau de 3 nœuds n'a pas de provider.
// Usage : node serveur_patterns.js <script serveur> <fichier de sortie JSON> [normal|vide|autre-dimension]
const fs = require("fs"), vm = require("vm")
const scenario = process.argv[4] || 'normal'
// Une ArrayList Java : copie d'une collection, lue par indice ou par itérateur.
class ArrayList {
  constructor(x) { this.items = Array.from(x.items || x) }
  size() { return this.items.length }
  get(i) { return this.items[i] }
  iterator() { let i = 0, a = this.items; return { hasNext: () => i < a.length, next: () => a[i++] } }
}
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
// Une collection Java : seule une copie en ArrayList se lit (liste() du script).
function collection(valeurs) { return { items: valeurs, iterator() { return new ArrayList(valeurs).iterator() } } }
const handlers = {}, ticks = [], sent = []
const ids = new Map()
function cle(id, fluide) {
  if (!ids.has(id)) {
    const k = { getId: () => ({ toString: () => id }) }
    if (fluide) k.getFluid = () => ({})
    ids.set(id, k)
  }
  return ids.get(id)
}
const pile = (id, n, fluide) => ({ what: () => cle(id, fluide), amount: () => n })
const entree = (variantes, n, fois, fluide) => ({
  getPossibleInputs: () => tableauJava(variantes.map(v => pile(v, n, fluide)), 'appeng.api.stacks.GenericStack'),
  getMultiplier: () => fois
})
function pattern(definition, recette, entrees, sorties) {
  const def = cle(definition)
  const tag = recette ? { contains: k => k === 'recipe', getString: k => k === 'recipe' ? recette : '' } : null
  return {
    getDefinition: () => Object.assign({}, def, { getTag: () => tag }),
    getInputs: () => tableauJava(entrees, 'appeng.api.crafting.IPatternDetails$IInput'),
    getOutputs: () => tableauJava(sorties, 'appeng.api.stacks.GenericStack')
  }
}
// Le même pattern de macération est encodé dans le provider et dans le buffer.
const maceration = () => pattern('ae2:processing_pattern', null,
  [entree(['minecraft:iron_ore', 'minecraft:deepslate_iron_ore'], 1, 1)],
  [pile('gtceu:crushed_iron_ore', 2)])
const baton = pattern('ae2:crafting_pattern', 'minecraft:stick',
  [entree(['minecraft:oak_planks', 'minecraft:spruce_planks', 'minecraft:birch_planks', 'minecraft:jungle_planks',
    'minecraft:acacia_planks', 'minecraft:dark_oak_planks', 'minecraft:mangrove_planks', 'minecraft:cherry_planks'], 1, 2)],
  [pile('minecraft:stick', 4)])
const acide = pattern('ae2:processing_pattern', null,
  [entree(['gtceu:sulfur_dust'], 1, 1), entree(['minecraft:water'], 1000, 1, true)],
  [pile('gtceu:sulfuric_acid', 1000, true)])
const level = {
  dimension: 'minecraft:overworld',
  isLoaded: () => true,
  mayInteract: (p, pos) => !(pos.x === 5 && pos.z === 2),
  getBlock: pos => ({ id: pos.x === 4 ? 'gtceu:me_pattern_buffer' : 'minecraft:air' }),
  getChunkSource: () => ({ getChunkNow: (cx, cz) => chunks[cx + ',' + cz] || null })
}
const groupe = (icone, nom) => ({ icon: () => cle(icone), name: () => ({ getString: () => nom }) })
const entiteBloc = (x, y, z) => ({ getBlockPos: () => new BlockPos(x, y, z), getLevel: () => level })
function provider(x, patterns, icone, nom, priorite) {
  return {
    getLogic: () => ({ getAvailablePatterns: () => collection(patterns) }),
    getBlockEntity: () => entiteBloc(x, 64, 2),
    getTerminalIcon: () => cle('ae2:pattern_provider'),
    getPriority: () => priorite,
    getTerminalGroup: () => groupe(icone, nom),
    getTerminalPatternInventory: () => ({})
  }
}
const visible = provider(3, [maceration(), baton], 'gtceu:lv_macerator', 'LV Macerator', 5)
const protege = provider(5, [maceration()], 'gtceu:lv_macerator', 'LV Macerator', 0)
const buffer = {
  getAvailablePatterns: () => collection([maceration(), acide]),
  getPos: () => new BlockPos(4, 64, 2), getLevel: () => level,
  getTerminalGroup: () => groupe('gtceu:large_chemical_reactor', 'Large Chemical Reactor'),
  getTerminalPatternInventory: () => ({})
}
const stock = new Map([
  ['minecraft:iron_ore', 40], ['minecraft:deepslate_iron_ore', 30], ['minecraft:oak_planks', 12],
  ['gtceu:sulfur_dust', 5], ['minecraft:water', 64000], ['minecraft:cobblestone', 5000], ['minecraft:dirt', 10]
])
const compteur = {
  get: k => stock.get(String(k.getId())) || 0,
  keySet: () => collection([...stock.keys()].map(id => cle(id, id === 'minecraft:water')))
}
function grille(taille, classes) {
  return {
    size: () => taille, equals(autre) { return autre === this },
    getMachineClasses: () => collection([...classes.keys()]),
    getMachines: classe => collection(classes.get(classe) || []),
    getStorageService: () => ({ getCachedInventory: () => compteur })
  }
}
const cable = { name: 'CableBusBlockEntity' }, machineGt = { name: 'MEPatternBufferPartMachine' }
const blocProvider = { name: 'PatternProviderBlockEntity' }, part = { name: 'PatternProviderPart' }
const principal = grille(30, new Map([[cable, [{}]], [blocProvider, [visible, protege]], [machineGt, [buffer]], [part, []]]))
const petit = grille(3, new Map([[cable, [{}]]]))
const noeud = g => ({ getGridNode: d => ({ getGrid: () => g }) })
const chunks = scenario === 'vide' ? {} : {
  '0,0': { getBlockEntities: () => ({ values: () => collection([{ coffre: true }, noeud(principal), noeud(principal)]) }) },
  '1,0': { getBlockEntities: () => ({ values: () => collection([noeud(petit)]) }) }
}
const player = { level, getName: () => ({ getString: () => 'Ben' }), getX: () => 8.5, getY: () => 64, getZ: () => 8.5, sendData: (c, d) => sent.push([c, d]) }
const Java = { loadClass: name => ({
  'java.util.ArrayList': ArrayList, 'net.minecraft.core.BlockPos': BlockPos,
  'com.gregtechceu.gtceu.common.machine.owner.MachineOwner': { canOpenOwnerMachine: () => true }
})[name] || (() => { throw new Error('classe inconnue ' + name) })() }
// Horloge simulée : chaque lecture avance d'une milliseconde, le budget par tick se fait sentir.
let horloge = 1790000000000
const ctx = { Java, console, Platform: { isLoaded: () => false }, Date: { now: () => ++horloge },
  NetworkEvents: { dataReceived: (c, f) => { handlers[c] = f } }, ServerEvents: { tick: f => ticks.push(f) } }
vm.createContext(ctx)
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx)
const dimension = scenario === 'autre-dimension' ? 'minecraft:the_nether' : 'minecraft:overworld'
const data = { getInt: k => ({ n: 3 })[k], contains: k => k === 'n' || k === 'dimension', getString: k => k === 'dimension' ? dimension : '' }
handlers['assistant_ia_patterns']({ data, player })
let tours = 0
for (; tours < 400 && sent.length === 0; tours++) ticks.forEach(f => f({ server: { players: [player] } }))
const sortie = { tours, envois: sent.length }
if (sent.length > 0) {
  const [canal, d] = sent[0]
  let json = ''
  for (let i = 0; i < d.n; i++) json += d['p' + i]
  Object.assign(sortie, { canal, parties: d.n, trame: JSON.parse(json) })
}
fs.writeFileSync(process.argv[3], JSON.stringify(sortie))
