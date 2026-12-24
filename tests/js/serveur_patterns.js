// Banc d'essai hors jeu du relevé des patterns AE2 du script serveur, avec des simulations de KubeJS,
// d'AE2 et de GregTech. Un réseau ME de 30 nœuds porte un Pattern Provider (LV Macerator), un
// ME Pattern Buffer (Large Chemical Reactor) et un provider dans une zone protégée ; un second
// réseau de 3 nœuds n'a pas de provider.
// Usage : node serveur_patterns.js <script serveur> <fichier de sortie JSON> [normal|vide|autre-dimension]
const fs = require("fs"), vm = require("vm")
const scenario = process.argv[4] || 'normal'
const demande = scenario.startsWith('identites-demande')
const v17 = scenario.startsWith('identites-demande-v17')
const v19 = scenario.startsWith('identites-demande-v19')
const masque = scenario === 'identites-demande-v17-masque'
const matrice = scenario.startsWith('identites-demande-matrice')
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
    const k = { getId: () => ({ toString: () => id }), hasTag: () => false, dropSecondary() { return this }, equals(k) { return k === this } }
    if (fluide) k.getFluid = () => ({})
    else k.getItem = () => ({})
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
const planches = ['minecraft:oak_planks', 'minecraft:spruce_planks', 'minecraft:birch_planks', 'minecraft:jungle_planks',
  'minecraft:acacia_planks', 'minecraft:dark_oak_planks', 'minecraft:mangrove_planks', 'minecraft:cherry_planks']
const baton = pattern('ae2:crafting_pattern', 'minecraft:stick',
  [entree(scenario === 'variantes' ? planches : planches.slice(0, 6), 1, 2)],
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
if (scenario === 'incomplets') {
  const normal = entree(['test:entree'], 1, 1)
  const resultat = pile('test:sortie', 1)
  const rejet = (i,o) => pattern('ae2:processing_pattern', null, i, o)
  cle('test:tag').hasTag = () => true
  cle('test:tag').getTag = () => { throw Error('Ne jamais lire le contenu privé de la clé') }
  delete cle('test:sans_api').hasTag
  const incomplets = [
    rejet([entree(['test:entree', 'test:tag'],1,1)],[resultat]),
    rejet([normal],[pile('test:tag',1)]),
    rejet([normal],[pile('test:sans_api',1)]),
    rejet([entree(['test:fluide'], 1000, 1, true), null],[resultat]),
    rejet([normal],[resultat, null]),
    rejet(Array(33).fill(normal),[resultat]),
    rejet([normal],Array(9).fill(resultat)),
    rejet([{ getPossibleInputs: () => [pile('test:entree',1),pile('test:autre',2)], getMultiplier: () => 1 }], [resultat]),
    rejet([entree(['test:entree'], 1, 0)],[resultat]),
    rejet([normal],[pile('test:sortie',2 ** 53)])
  ]
  visible.getLogic = () => ({ getAvailablePatterns: () => collection([maceration(), ...incomplets, baton]) })
}
const protege = provider(5, [maceration()], 'gtceu:lv_macerator', 'LV Macerator', 0)
if (masque) protege.getLogic = () => { lecturesPrivees++; throw Error('Provider interdit') }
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
if (scenario === 'ambigus') {
  stock.set('test:commun', 128)
  stock.set('test:nbt', 256)
  stock.set('test:fluide', 5000)
  const cles = compteur.keySet()
  delete cle('test:fluide').getItem
  cle('test:fluide').getFluid = () => ({})
  cle('test:nbt').hasTag = () => true
  cles.items.push({getId: () => 'test:commun', getFluid: () => ({}), hasTag: () => false})
  compteur.keySet = () => cles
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
class PatternCore {
  getBlockPos() { return new BlockPos(10,64,2) }
  getLevel() { return level }
  getGrid() { return scenario.endsWith('-grille') ? petit : principal }
  isVisibleInTerminal() { return !scenario.endsWith('-cache') }
  getTerminalPatternInventory() { throw Error('Aucun accès direct aux slots') }
  getTerminalGroup() { return groupe('expatternprovider:assembler_matrix_pattern', 'Pattern Core') }
  equals(other) { return other === this }
  getAvailablePatterns() {
    if (scenario.endsWith('-interdit') || scenario.endsWith('-bloc') || !this.isVisibleInTerminal() || this.getGrid() !== principal) lecturesPrivees++
    return collection([baton])
  }
}
const coeur = new PatternCore()
const classes = new Map([[cable, [{}]], [blocProvider, demande && !masque ? [visible] : [visible, protege]], [machineGt, [buffer]], [part, []]])
if (matrice) {
  classes.set(PatternCore,[coeur])
  const bloc = level.getBlock
  level.getBlock = pos => pos.x === 10 ? {
    id: scenario.endsWith('-bloc') ? 'ae2:drive' : 'expatternprovider:assembler_matrix_pattern',
    entity: stockLu && scenario.endsWith('-remplacement') ? new PatternCore() : coeur
  } : bloc(pos)
}
const principal = grille(30, classes)
const petit = grille(3, new Map([[cable, [{}]]]))
if (demande) {
  // Deux grilles entièrement lisibles. Seule la seconde contient les 1k.
  const c16 = pattern('ae2:processing_pattern', null, [
    entree(['ae2:cell_component_4k'], 2, 1),
    entree(['minecraft:glass'], 2, 1),
    entree(['ae2:engineering_processor'], 1, 1),
    entree(['gtceu:micro_processor_assembly'], 1, 1),
    entree(['gtceu:polyethylene'], 144, 1, true)
  ], [pile('ae2:cell_component_16k', 1)])
  const c4 = pattern('ae2:processing_pattern', null, [entree(['ae2:cell_component_1k'], 3, 1)], [pile('ae2:cell_component_4k', 1)])
  const lot = [c16]
  if (v17) {
    const choix = Array.from({length: 257}, (_,i) => 'example:choice_' + i)
    const many = (inputs, r) => pattern('ae2:crafting_pattern', r, inputs, [pile('example:result', 1)])
    const variants = n => entree(choix.slice(0,n), 1, 1)
    cle('private:capability').dropSecondary = () => cle('private:separate')
    cle('private:tag').hasTag = () => true
    lot.push(c16, many([variants(256)], 'example:ok'),
      many([variants(257)], 'example:too_many'),
      many([variants(256), variants(256), variants(1)], 'example:budget'),
      many([entree(['private:capability'],1,1)], 'invalid recipe'),
      many([entree(['private:tag'],1,1)], 'example:tagged'))
  }
  if (scenario === 'identites-demande-grand') {
    lot.splice(0)
    const many = Array.from({length: 256}, (_,i) => 'example:input_' + 'x'.repeat(65) + i)
    for (let i=0; i<29; i++) {
      const row = pattern('ae2:crafting_pattern', 'example:result_' + i, [entree(many,1,1)], [pile('example:result_' + i, 1)])
      lot.push(row, row)
    }
    buffer.getAvailablePatterns = () => collection(lot)
  }
  visible.getLogic = () => ({ getAvailablePatterns: () => collection(lot) })
  visible.getTerminalGroup = () => groupe('gtceu:ev_assembler', scenario === 'identites-demande-trop-grand' ? 'x'.repeat(600001) : 'EV Assembler')
  if (scenario !== 'identites-demande-grand') buffer.getAvailablePatterns = () => collection([c4])
  stock.set('ae2:cell_component_4k', 1)
  stock.set('minecraft:glass', 2)
  stock.set('ae2:engineering_processor', 1)
  stock.set('gtceu:micro_processor_assembly', 1)
  stock.set('gtceu:polyethylene', 144)
  petit.getStorageService = () => ({ getCachedInventory: () => ({
    keySet: () => collection([cle('ae2:cell_component_1k')]), get: () => 99
  }) })
  petit.getCraftingService = () => ({ getCpus: () => ({ ...collection([]), size: () => 0 }) })
}
if (scenario === 'deux-grilles') {
  const identique = provider(11, [maceration()], 'gtceu:lv_macerator', 'LV Macerator', 1)
  Object.assign(petit,grille(3,new Map([[blocProvider,[identique]]])))
  petit.getStorageService = () => ({ getCachedInventory: () => ({...compteur,get: () => 3}) })
}
if (scenario === 'tache-nbt') cle('minecraft:stick').hasTag = () => true
function cpu(min, max, visible) {
  return {
    getLevel: () => level, isDestroyed: () => false,
    getBoundsMin: () => new BlockPos(min, 64, 2), getBoundsMax: () => new BlockPos(max, 64, 2),
    isBusy: () => true, isActive: () => true, getAvailableStorage: () => 4096,
    getCoProcessors: () => 2,
    getName: () => { throw Error('Aucun nom personnel') },
    getJobStatus: () => {
      if (!visible) throw Error('Lecture interdite')
      return {
        crafting: () => demande ? pile('ae2:cell_component_16k', 1) : pile('minecraft:stick', 4), totalItems: () => 32, progress: () => 10,
        elapsedTimeNanos: () => 1350000000
      }
    }
  }
}
const cpus = [cpu(4, 5, false), cpu(6, 8, true), cpu(9, 90, false), cpu(64, 64, false)]
let tache = {}, lecturesPrivees = 0, cpuLu = false
if (v17) {
  const patternAttendu = pattern('ae2:processing_pattern', null, [], [pile('ae2:cell_component_4k', 2), pile('private:tag',1)])
  tache.getTasks = () => ({ size: () => 1, entrySet: () => collection([{getKey: () => patternAttendu}]) })
}
if (scenario.startsWith('identites')) {
  for (const c of cpus) {
    const privee = c !== cpus[1]
    const lireStatut = c.getJobStatus
    c.getJobStatus = () => { cpuLu = true; return lireStatut() }
    c.getGrid = () => principal
    c.craftingLogic = {
      ...(v17 ? {
        getWaitingFor(k) {
          if (privee || String(k.getId()).startsWith('private:')) lecturesPrivees++
          return String(k.getId()) === 'ae2:cell_component_4k' ? 2 : 0
        },
        isJobSuspended() { return false }
      } : {}),
      getJob: () => {
        if (privee) lecturesPrivees++
        return tache
      },
      getLastLink: () => { throw Error('Aucune lecture des liens') }
    }
  }
}
if (scenario === 'identites-demande-final') {
  const c = cpus[1]
  c.craftingLogic.isJobSuspended = () => true
  c.craftingLogic.getWaitingFor = () => 1
  tache.getTasks = () => { throw Error('Plan partiellement lisible') }
}
if (scenario === 'identites-demande-sans-tache' || scenario === 'identites-demande-restes') {
  const c = cpus[1]
  c.getJobStatus = () => null
  c.isBusy = () => scenario !== 'identites-demande-restes'
  c.craftingLogic.isCantStoreItems = () => true
}
if (scenario === 'identites-demande-plafond') {
  const entries = Array.from({length: 9}, (_, i) => ({
    getKey() {
      if (i>=8) lecturesPrivees++
      return pattern('ae2:processing_pattern', null, [], [pile('example:water_' + i, 1, true),pile('example:unused',1),pile('private:extra',1)])
    }
  }))
  tache.getTasks = () => ({ size: () => 9, entrySet: () => collection(entries) })
  cpus[1].craftingLogic.getWaitingFor = k => {
    if (String(k.getId()).startsWith('private:')) lecturesPrivees++
    return String(k.getId()).startsWith('example:water') ? 144 : 0
  }
}
let appelsAttente = 0, appelsPlan = 0
if (v19) {
  const c = cpus[1]
  const id = k => {
    if (String(k.getId()).startsWith('private:')) lecturesPrivees++
    return String(k.getId())
  }
  const keys = [cle('gtceu:radon',true), cle('ae2:cell_component_4k')]
  const charges = new Map([['gtceu:radon',1250], ['ae2:cell_component_4k',2]])
  const stocks = new Map([['minecraft:glass',2], ['gtceu:radon',500], ['example:reserve',1]])
  const plan = pattern('ae2:processing_pattern',null,
    [entree(['minecraft:glass'],2,1),entree(['ae2:cell_component_4k'],2,1)],
    [pile('ae2:cell_component_16k',1)])
  const taches = [{getKey: () => plan}]
  tache.getTasks = () => ({ size: () => taches.length, entrySet: () => collection(taches) })
  Object.assign(c.craftingLogic, {
    getAllWaitingFor(out) { for(const key of keys) {appelsAttente++;out.add(key)} },
    getInventory: () => ({list: collection([...stocks.keys()].map(k => ({getKey: () => cle(k)})))}),
    getStored: k => stocks.get(id(k)) ?? 0,
    getWaitingFor: k => charges.get(id(k)) ?? 0,
    getPendingOutputs(k) {
      appelsPlan++
      if (scenario.includes('-budget') && appelsPlan === 1) horloge += 20
      return id(k) === 'ae2:cell_component_16k' ? 1 : 0
    },
    isJobSuspended: () => false
  })
  if (scenario.endsWith('-nbt')) {
    const tag = cle('private:tag'), cap = cle('private:capability')
    tag.hasTag = () => true
    tag.getTag = () => { lecturesPrivees++; throw Error('Aucun NBT') }
    cap.dropSecondary = () => cle('private:secondary')
    keys.push(tag,cap,cle('private:wrong\nkey'))
    plan.getInputs = () => [entree(['private:tag'],1,1)]
  }
  if (scenario.endsWith('-valeurs')) {
    c.craftingLogic.getStored = k => {
      if (id(k) === 'minecraft:glass') throw Error('Message privé')
      return id(k) === 'gtceu:radon' ? '1' : null
    }
    c.craftingLogic.getPendingOutputs = () => 2 ** 53
    c.craftingLogic.getWaitingFor = k => id(k) === 'gtceu:radon' ? 100 : -1
    c.craftingLogic.isJobSuspended = () => { throw Error('Message privé') }
  }
  if (scenario.endsWith('-long') || scenario.endsWith('-taille') || scenario.endsWith('-budget')) {
    for (let n=0; n<250; n++) {
      const nom = 'example:' + 'x'.repeat(160) + n
      keys.push(cle(nom))
      charges.set(nom,1)
    }
    if (scenario.endsWith('-taille')) {
      visible.getTerminalGroup = () => groupe('gtceu:ev_assembler','x'.repeat(595000))
    }
  }
  if (scenario.endsWith('-budget-doublons')) {
    plan.getOutputs = () => Array(8).fill(pile('ae2:cell_component_16k',1))
    for (let n=1; n<32; n++) taches.push({getKey: () => plan})
    // Sans contrôle pendant les doublons, les 256 sorties sont parcourues puis les entrées sont lues.
    plan.getInputs = () => { lecturesPrivees++; return [] }
  }
  if (scenario.endsWith('-plan')) {
    for (let n=1; n<500; n++) taches.push({getKey() {
      if (n>=8) lecturesPrivees++
      return plan
    }})
  }
  if (scenario.endsWith('-sorties')) plan.getOutputs = () => Array(9).fill(pile('test:sortie',1))
  if (scenario.endsWith('-variantes')) {
    const choix = Array(2000).fill(pile('test:variante',1))
    plan.getInputs = () => [{ getPossibleInputs: () => new Proxy(choix, {
      get(a,k) { if (k !== 'length') lecturesPrivees++;return a[k] }
    }) }]
  }
  if (scenario.endsWith('-attentes')) delete c.craftingLogic.getAllWaitingFor
  if (scenario.endsWith('-sans-actif')) delete c.craftingLogic.getWaitingFor
  if (scenario.endsWith('-reserve')) delete c.craftingLogic.getInventory
  if (scenario.endsWith('-sans-plan')) tache.getTasks = () => { throw Error('Plan inaccessible') }
}
principal.getCraftingService = () => ({
  getCpus: () => demande ? { ...collection([cpus[1]]), size: () => 1 } : { ...collection(cpus), size: () => cpus.length }
})
let accesRefuses = 0
const noeud = (g, x = 1) => ({
  ...entiteBloc(x, 64, 2),
  getGridNode(face) {
    if (g === refuse) accesRefuses++
    if (scenario.startsWith('faces-')) {
      if (face == null || face < 4) return null
      if (face === 5 && (scenario === 'faces-ambigues' || (scenario === 'faces-retrait' && stockLu))) {
        return { getGrid: () => refuse }
      }
    }
    return { getGrid: () => g }
  }
})
const refuse = grille(120,new Map())
const prive = { ...noeud(refuse,9), getMetaMachine: () => ({ prive:true }) }
const inexistant = noeud(refuse,64)
const chunks = scenario === 'vide' ? {} : {
  '0,0': { getBlockEntities: () => ({ values: () => collection([{ coffre: true }, noeud(refuse,5), prive, inexistant, noeud(principal), noeud(principal)]) }) },
  '1,0': { getBlockEntities: () => ({ values: () => collection([noeud(petit,16)]) }) }
}
if (scenario === 'identites-demande-cinq-grilles') {
  const autres = [9, 7, 5].map((taille, i) => {
    const g = grille(taille, new Map())
    g.getCraftingService = petit.getCraftingService
    return noeud(g, 11+i)
  })
  chunks['0,0'].getBlockEntities = () => ({ values: () => collection([noeud(principal), ...autres]) })
}
const player = { level, getName: () => ({ getString: () => 'Ben' }), getX: () => 8.5, getY: () => 64, getZ: () => 8.5, sendData: (c, d) => sent.push([c, d]) }
const Java = { loadClass: name => ({
  ...(scenario.startsWith('identites') ? require('./identites_serveur') : {}),
  'com.glodblock.github.extendedae.common.tileentities.matrix.TileAssemblerMatrixPattern': PatternCore,
  'java.util.ArrayList': ArrayList, 'net.minecraft.core.BlockPos': BlockPos,
  'java.util.LinkedHashSet': class extends Set { iterator() { return new ArrayList(this).iterator() } },
  'com.google.common.collect.Sets': { filter(set,accept) {
    return {add(k) { if (!accept(k)) throw Error('Limite'); set.add(k); return true }}
  } },
  'net.minecraft.core.Direction': { values: () => tableauJava([0,1,2,3,4,5], 'Direction') },
  'com.gregtechceu.gtceu.common.machine.owner.MachineOwner': { canOpenOwnerMachine: (j,m) => !m.prive }
})[name] || (() => { throw new Error('classe inconnue ' + name) })() }
// Horloge simulée : chaque lecture avance d'une milliseconde, le budget par tick se fait sentir.
let horloge = 1790000000000
const ctx = { Java, console, Platform: { isLoaded: id => id === 'expatternprovider' ? matrice : scenario === 'ftb-indisponible' }, Date: { now: () => ++horloge },
  NetworkEvents: { dataReceived: (c, f) => { handlers[c] = f } }, ServerEvents: { tick: f => ticks.push(f) } }
vm.createContext(ctx)
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx)
const dimension = scenario === 'autre-dimension' ? 'minecraft:the_nether' : 'minecraft:overworld'
const data = { getInt: k => ({ n: 3 })[k], contains: k => k === 'n' || k === 'dimension', getString: k => k === 'dimension' ? dimension : '' }
handlers['assistant_ia_patterns']({ data, player })
let tours = 0
const autorise = level.mayInteract
if (matrice) level.mayInteract = (p,pos) => autorise(p,pos) && !(pos.x === 10 &&
  (scenario.endsWith('-interdit') || stockLu && scenario.endsWith('-retrait')))
if (scenario === 'identites-retrait-cpu' || scenario === 'identites-demande-v19-retrait') level.mayInteract =
  (p, pos) => !(cpuLu && pos.x === 7) && autorise(p, pos)
if (scenario === 'identites-retrait-provider' || scenario === 'identites-demande-retrait') level.mayInteract =
  (p, pos) => !(stockLu && pos.x === 3) && autorise(p, pos)
if (scenario === 'identites-retrait-grille') level.mayInteract =
  (p, pos) => !(stockLu && pos.x === 1) && autorise(p, pos)
let stockLu = false
if (matrice || scenario === 'faces-retrait' || scenario === 'identites-retrait-provider' || scenario === 'identites-retrait-grille' || scenario === 'identites-demande-retrait') {
  const cles = compteur.keySet
  compteur.keySet = () => { stockLu = true; return cles() }
}
for (; tours < 400 && sent.length === 0; tours++) {
  if (scenario === 'retrait' && tours > 5) level.mayInteract = () => false
  let connecte = scenario === 'reconnexion' && tours > 5 ? {...player} : player
  ticks.forEach(f => f({ server: { players: [connecte] } }))
}
const sortie = { tours, envois: sent.length, accesRefuses }
function lireSeries() {
  return sent.map(([,d]) => JSON.parse(Array.from({length: d.n},(_,i) => d['p'+i]).join('')).reseaux)
}
if (scenario === 'identites') {
  for (let n = 2; n <= 8; n++) {
    if (n === 3) tache = {}
    if (n === 4) cpus[1] = { ...cpus[1] }
    level.mayInteract = (p, pos) => !(n === 5 && pos.x === 7) && n !== 7 && autorise(p, pos)
    handlers['assistant_ia_patterns']({ data, player })
    for (let i = 0; i < 625; i++) ticks.forEach(f => f({server:{players:[player]}}))
  }
  sortie.series = lireSeries()
}
if (scenario === 'identites-ordre') {
  petit.size = () => 40
  for (const courant of [player, {...player}]) {
    handlers['assistant_ia_patterns']({ data, player: courant })
    for (let n = 0; n < 625; n++) ticks.forEach(f => f({server:{players:[courant]}}))
  }
  sortie.series = lireSeries()
}
if (scenario === 'identites-borne') {
  const ouvrir = i => ctx.suiviJoueur({}, 'Test-' + i, dimension) != null
  sortie.nombre = Array.from({length: 12}, (_,i) => ouvrir(i)).filter(Boolean).length
  for (let n = 0; n < 7500; n++) ticks.forEach(f => f({server:{players:[]}}))
  sortie.libere = ouvrir(13)
}
if (scenario === 'identites-rechargement') {
  // Le serveur recharge les scripts en conservant le joueur, le CPU et la tâche réels.
  const recharge = { Java, console, Platform: ctx.Platform, Date: ctx.Date,
    NetworkEvents: ctx.NetworkEvents, ServerEvents: ctx.ServerEvents }
  ticks.length = 0
  vm.createContext(recharge)
  vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), recharge)
  handlers['assistant_ia_patterns']({ data, player })
  for (let n = 0; n < 400 && sent.length < 2; n++) ticks.forEach(f => f({server:{players:[player]}}))
  sortie.series = lireSeries()
}
sortie.lecturesPrivees = lecturesPrivees
if (v19) Object.assign(sortie, {appelsAttente,appelsPlan})
if (sent.length > 0) {
  const [canal, d] = sent[0]
  let json = ''
  for (let i = 0; i < d.n; i++) json += d['p' + i]
  Object.assign(sortie, { canal, parties: d.n, trame: JSON.parse(json) })
}
fs.writeFileSync(process.argv[3], JSON.stringify(sortie))
