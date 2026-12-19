// Banc d'essai hors jeu du relevé complet de la base (script serveur), avec des simulations de KubeJS,
// de FTB Chunks, de GregTech et d'AE2. Le joueur est en (8, 64, 8). La base :
// - coffre -> 2 Small Tin Item Pipes (LV Conveyor sur la première) -> LV Electric Furnace (sortie auto
//   vers l'est) -> coffre ; LV Steam Turbine ;
// - Electric Blast Furnace formé (bobines cupronickel) avec bus, hatchs d'énergie et de fluides ;
// - câble d'étain, pipe à fluide d'acier avec une pompe ;
// - câble AE2 avec un Pattern Provider en part, câble AE2 seul, Pattern Provider en bloc ;
// - drawer, panneau, coffre Lootr, coffre protégé par un claim, machine d'un autre joueur ;
// - LV Macerator en pause dans un chunk revendiqué hors des 5 x 5 chunks du joueur ;
// - un chunk revendiqué non chargé et un claim dans une autre dimension.
// Usage : node serveur_base.js <script serveur> <fichier de sortie JSON> [scénario]
// Scénarios : normal, pages, degrade, octets, limites, duree, cadence, rotation, sans-ftb, autre-dimension.
const fs = require('fs'), vm = require('vm')
const scenario = process.argv[4] || 'normal'
const OW = 'minecraft:overworld'
const FACES = ['down', 'up', 'north', 'south', 'west', 'east']
const DIRS = FACES.map(name => ({ name, toString() { return name } }))
const DIR = name => DIRS[FACES.indexOf(name)]

// Une ArrayList Java : copie d'une collection, lue par indice ou par itérateur.
class ArrayList {
  constructor(x = []) { this.items = Array.from(x.items || x) }
  add(x) { this.items.push(x) }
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

// ---------- Objets, fluides, énergie, covers ----------
const pile = (id, n, extra) => Object.assign({ id, getCount: () => n, isEmpty: () => n <= 0 }, extra || {})
const inventaire = piles => ({ getSlots: () => piles.length, getStackInSlot: i => piles[i] })
const fluide = (id, n) => ({ getFluid: () => ({ id }), getAmount: () => n, isEmpty: () => n <= 0 })
const reservoirs = cuves => ({ getTanks: () => cuves.length, getFluidInTank: i => cuves[i][0], getTankCapacity: i => cuves[i][1] })
const energie = (stocke, capacite, vEntree, aEntree, vSortie, aSortie) => ({
  getEnergyStored: () => stocke, getEnergyCapacity: () => capacite, getInputVoltage: () => vEntree,
  getInputAmperage: () => aEntree, getOutputVoltage: () => vSortie, getOutputAmperage: () => aSortie
})
const covers = faces => ({ hasAnyCover: () => Object.keys(faces).length > 0, getCoverAtSide: d => faces[d.name] || null })
const convoyeur = {
  getAttachItem: () => pile('gtceu:lv_conveyor_module', 1), getTransferRate: () => 8, getIo: () => 'IN',
  getDistributionMode: () => 'INSERT_FIRST', getManualIOMode: () => 'DISABLED', isWorkingEnabled: () => true,
  getFilterHandler: () => ({ getFilterItem: () => pile('gtceu:item_filter', 1) })
}
const pompe = {
  getAttachItem: () => pile('gtceu:lv_electric_pump', 1), getTransferRate: () => 1280, getIo: () => 'OUT',
  getManualIOMode: () => 'DISABLED', getBucketMode: () => 'MILLI_BUCKET', isWorkingEnabled: () => false
}

// ---------- Recettes GregTech ----------
const piles = (id, n) => tableauJava([pile(id, n)], 'net.minecraft.world.item.ItemStack')
// SizedIngredient : une quantité et l'ingrédient intérieur.
const objet = (id, n) => ({ getAmount: () => n, getInner: () => ({ getItems: () => piles(id, 1) }) })
// IntProviderIngredient : getItems() tirerait une quantité au hasard, le script lit la moyenne.
const objetAleatoire = (id, min, max) => ({
  getMidRoll: () => (min + max) / 2, getInner: () => ({ getItems: () => piles(id, 1) }),
  getItems: () => { throw new Error('tirage interdit') }, getAmount: () => { throw new Error('tirage interdit') }
})
// IntCircuitIngredient : un Ingredient simple.
const circuit = n => ({ getFirst: () => pile('gtceu:programmed_circuit', 1, { config: n }) })
const liquide = (id, n) => ({ getAmount: () => n, getStacks: () => tableauJava([fluide(id, n)], 'net.minecraftforge.fluids.FluidStack') })
const contenu = (ingredient, chance) => ({ content: ingredient, chance: chance == null ? 10000 : chance, maxChance: 10000, tierChanceBoost: 0 })
function recette(id, duree, o) {
  const listes = { item: [o.ii || [], o.oi || []], fluid: [o.fi || [], o.fo || []] }
  return {
    id: { toString: () => id }, duration: duree, parallels: o.par || 1, batchParallels: o.bp || 1,
    subtickParallels: o.stp || 1, ocLevel: o.oc || 0, eu: o.eu, gen: !!o.gen,
    getInputContents: cap => collection(listes[cap][0]),
    getOutputContents: cap => collection(listes[cap][1]),
    getTickInputContents: cap => collection(cap === 'fluid' ? o.tfi || [] : []),
    getTickOutputContents: () => collection([])
  }
}
const RecipeHelper = {
  getRealEUtWithIO: r => ({ isEmpty: () => r.eu == null, voltage: () => r.eu[0], amperage: () => r.eu[1], isOutput: () => r.gen })
}
const IntCircuitBehaviour = {
  isIntegratedCircuit: s => s.id === 'gtceu:programmed_circuit', getCircuitConfiguration: s => s.config
}
const logique = (statut, o) => ({
  getStatus: () => statut, isWorking: () => statut === 'WORKING', getProgress: () => o.progres || 0,
  getDuration: () => o.duree || 0, getWaitingReason: () => o.raison == null ? null : { getString: () => o.raison },
  getLastRecipe: () => o.recette || null
})
const definition = tier => ({ getTier: () => tier })
const typesRecette = (...ids) => () => tableauJava(ids.map(id => ({ registryName: { toString: () => id } })), 'com.gregtechceu.gtceu.api.recipe.GTRecipeType')

// ---------- Machines GregTech ----------
// Raison d'attente avec des caractères hors ASCII (2 et 3 octets en UTF modifié).
const RAISON = 'Entrée insuffisante : énergie « EU » — tension trop basse…'
const four = {
  getPos: () => new BlockPos(3, 64, 0), getDefinition: () => definition(1), getFrontFacing: () => DIR('north'),
  getRecipeLogic: () => logique('WORKING', { progres: 20, duree: 64, recette: recette('gtceu:electric_furnace/smelt_iron_dust', 64, {
    ii: [contenu(objet('gtceu:iron_dust', 1))], oi: [contenu(objet('minecraft:iron_ingot', 1))], eu: [4, 1]
  }) }),
  isWorkingEnabled: () => true, getRecipeTypes: typesRecette('gtceu:electric_furnace'), getActiveRecipeType: () => 0,
  hasAutoOutputItem: () => true, getOutputFacingItems: () => DIR('east'), isAutoOutputItems: () => true,
  hasAutoOutputFluid: () => false, getCoverContainer: () => covers({}),
  getCircuitInventory: () => inventaire([pile('gtceu:programmed_circuit', 1, { config: 2 })]), isCircuitSlotEnabled: () => true,
  energyContainer: energie(1200, 16000, 32, 2, 0, 0),
  importItems: inventaire([pile('gtceu:iron_dust', 3)]), exportItems: inventaire([pile('minecraft:iron_ingot', 0)]),
  importFluids: reservoirs([]), exportFluids: reservoirs([])
}
const turbine = {
  getPos: () => new BlockPos(3, 64, 4), getDefinition: () => definition(1), getFrontFacing: () => DIR('south'),
  getRecipeLogic: () => logique('WORKING', { progres: 5, duree: 10, recette: recette('gtceu:steam_turbine/steam', 10, {
    fi: [contenu(liquide('gtceu:steam', 640))], fo: [contenu(liquide('gtceu:distilled_water', 4))], eu: [32, 1], gen: true
  }) }),
  isWorkingEnabled: () => true, getRecipeTypes: typesRecette('gtceu:steam_turbine'), getActiveRecipeType: () => 0,
  hasAutoOutputItem: () => false, hasAutoOutputFluid: () => true, getOutputFacingFluids: () => DIR('up'),
  isAutoOutputFluids: () => true, getCoverContainer: () => covers({}),
  energyContainer: energie(500, 1024, 0, 0, 32, 1),
  importItems: inventaire([]), exportItems: inventaire([]),
  importFluids: reservoirs([[fluide('gtceu:steam', 3200), 16000]]), exportFluids: reservoirs([[fluide('', 0), 16000]])
}
const acier = recette('gtceu:electric_blast_furnace/steel_ingot', 250, {
  par: 2, oc: 1, eu: [120, 1],
  ii: [contenu(objet('minecraft:iron_ingot', 2)), contenu(circuit(2), 0)],
  fi: [contenu(liquide('gtceu:oxygen', 2000))],
  oi: [contenu(objet('gtceu:steel_ingot', 2)), contenu(objet('gtceu:tiny_ash_dust', 1), 1000)],
  fo: [contenu(liquide('gtceu:carbon_monoxide', 400), 5000)]
})
const pieces = []
const haut = {
  getPos: () => new BlockPos(8, 64, 12), getDefinition: () => definition(1), getFrontFacing: () => DIR('north'),
  getRecipeLogic: () => logique('WORKING', { progres: 100, duree: 250, recette: acier }),
  isWorkingEnabled: () => true, getRecipeTypes: typesRecette('gtceu:electric_blast_furnace'), getActiveRecipeType: () => 0,
  getParts: () => collection(pieces), isFormed: () => true, getMaxVoltage: () => 128, getOverclockTier: () => 2,
  getCoilType: () => ({ getName: () => 'cupronickel', getCoilTemperature: () => 1800, getTier: () => 0 }), getCoilTier: () => 0,
  getEnergyContainer: () => energie(4000, 8192, 128, 2, 0, 0), getCoverContainer: () => covers({})
}
function piece(p, extra) {
  const mm = Object.assign({
    getPos: () => new BlockPos(...p), getDefinition: () => definition(1), getFrontFacing: () => DIR('south'),
    getControllers: () => collection([haut]), getCoverContainer: () => covers({})
  }, extra)
  pieces.push(mm)
  return mm
}
const busEntree = piece([7, 64, 12], {
  getInventory: () => inventaire([pile('minecraft:iron_ingot', 32)]), isDistinct: () => false, isWorkingEnabled: () => true,
  getCircuitInventory: () => inventaire([pile('minecraft:air', 0)]), isCircuitSlotEnabled: () => true
})
const busSortie = piece([9, 64, 12], {
  getInventory: () => inventaire([pile('gtceu:steel_ingot', 5), pile('gtceu:tiny_ash_dust', 1)]),
  isDistinct: () => true, isWorkingEnabled: () => false
})
const hatchEnergie = piece([8, 65, 12], { energyContainer: energie(4000, 8192, 128, 2, 0, 0) })
const hatchEntree = piece([7, 65, 12], { tank: reservoirs([[fluide('gtceu:oxygen', 8000), 16000]]) })
const hatchSortie = piece([9, 65, 12], { _fluides: reservoirs([[fluide('', 0), 16000]]) })
const broyeur = {
  getPos: () => new BlockPos(85, 64, 5), getDefinition: () => definition(1), getFrontFacing: () => DIR('west'),
  getRecipeLogic: () => logique('WAITING', { raison: RAISON, recette: recette('gtceu:macerator/crushed_iron_ore', 400, {
    ii: [contenu(objet('minecraft:iron_ore', 1))],
    oi: [contenu(objetAleatoire('gtceu:crushed_iron_ore', 1, 3)), contenu(objet('gtceu:stone_dust', 1), 1400)], eu: [2, 1],
    tfi: [contenu(liquide('gtceu:lubricant', 1))]
  }) }),
  isWorkingEnabled: () => false, getRecipeTypes: typesRecette('gtceu:macerator', 'gtceu:ore_washer'), getActiveRecipeType: () => 1,
  hasAutoOutputItem: () => true, getOutputFacingItems: () => DIR('down'), isAutoOutputItems: () => false,
  hasAutoOutputFluid: () => false, getCoverContainer: () => covers({ south: convoyeur }),
  importItems: inventaire([]), exportItems: inventaire([pile('gtceu:crushed_iron_ore', 12)])
}
const etranger = { getPos: () => new BlockPos(2, 64, 6), getDefinition: () => definition(2), getFrontFacing: () => DIR('north') }
const machine = mm => ({ metaMachine: mm, getCapability: () => ({ orElse: () => mm._fluides || null }) })

// ---------- Pipes et câbles GregTech ----------
function tuyau(faces, materiau, coversFaces) {
  let masque = 64 // Un bit hors des six faces ne compte pas.
  faces.forEach(f => { masque |= 1 << FACES.indexOf(f) })
  return {
    getConnections: () => masque, isConnected: d => faces.includes(d.name), getNodeData: () => materiau,
    getCoverContainer: () => covers(coversFaces || {})
  }
}
const etain = { getTransferRate: () => 0.25, getPriority: () => 4096 }
const conduite = {
  getThroughput: () => 60, getChannels: () => 1, getMaxFluidTemperature: () => 2557, isGasProof: () => true,
  isAcidProof: () => false, isCryoProof: () => false, isPlasmaProof: () => false
}
const fil = { getVoltage: () => 32, getAmperage: () => 1, getLossPerBlock: () => 1, isSuperconductor: () => false }
class Compteur {
  constructor() { Object.assign(this, energie(32, 65536, 2048, 2, 2048, 2)) }
  inputsEnergy(dir) { return dir.name !== 'east' }
  outputsEnergy(dir) { return dir.name === 'east' }
  getInputPerSec() { return 4096 }
  getOutputPerSec() { return 2048 }
}

// ---------- AE2 ----------
class CablePart { getPartItem() { return { id: 'ae2:fluix_glass_cable' } } }
class CableBus {
  constructor(parts) { this.parts = parts }
  getPart(d) { return d == null ? new CablePart() : this.parts[d.name] || null }
  getCableConnectionType() { return null }
}
const providerPart = { getPartItem: () => ({ id: 'ae2:cable_pattern_provider' }) }

// ---------- Monde ----------
const monde = new Map()
const cle = (x, y, z) => x + ',' + y + ',' + z
function poser(p, id, entite, inventaireBloc) {
  monde.set(cle(...p), { id, entity: entite, inventory: inventaireBloc || null, x: p[0], y: p[1], z: p[2] })
}
const coffre = () => ({ getCapability: () => ({ orElse: () => null }) })
poser([0, 64, 0], 'minecraft:chest', coffre(), inventaire([pile('gtceu:iron_dust', 120)]))
poser([1, 64, 0], 'gtceu:tin_small_item_pipe', tuyau(['west', 'east'], etain, { west: convoyeur }))
poser([2, 64, 0], 'gtceu:tin_small_item_pipe', tuyau(['west', 'east'], etain))
poser([3, 64, 0], 'gtceu:lv_electric_furnace', machine(four))
poser([4, 64, 0], 'minecraft:chest', coffre(), inventaire([pile('minecraft:iron_ingot', 40)]))
poser([3, 64, 4], 'gtceu:lv_steam_turbine', machine(turbine))
poser([8, 64, 12], 'gtceu:electric_blast_furnace', machine(haut))
poser([7, 64, 12], 'gtceu:lv_input_bus', machine(busEntree))
poser([9, 64, 12], 'gtceu:lv_output_bus', machine(busSortie))
poser([8, 65, 12], 'gtceu:lv_energy_input_hatch', machine(hatchEnergie))
poser([7, 65, 12], 'gtceu:lv_input_hatch', machine(hatchEntree))
poser([9, 65, 12], 'gtceu:lv_output_hatch', machine(hatchSortie))
poser([8, 64, 14], 'gtceu:tin_single_cable', tuyau(['north', 'south'], fil))
poser([10, 64, 12], 'gtceu:steel_small_fluid_pipe', tuyau(['west'], conduite, { east: pompe }))
poser([12, 64, 2], 'ae2:cable_bus', new CableBus({ north: providerPart }))
poser([12, 64, 3], 'ae2:cable_bus', new CableBus({ south: new CablePart() }))
poser([13, 64, 2], 'ae2:pattern_provider', { getCapability: () => ({ orElse: () => null }) })
poser([5, 64, 5], 'functionalstorage:oak_1', coffre())
poser([6, 64, 5], 'minecraft:oak_sign', {})
poser([6, 64, 6], 'lootr:lootr_chest', coffre())
poser([14, 64, 14], 'minecraft:chest', coffre(), inventaire([pile('minecraft:diamond', 64)]))
poser([2, 64, 6], 'gtceu:mv_macerator', machine(etranger))
poser([85, 64, 5], 'gtceu:lv_macerator', machine(broyeur))
if (scenario === 'diagnostics') {
  // Le motif natif de RecipeHelper est suivi d'un séparateur littéral puis d'une capacité.
  const composant = key => ({ getContents: () => ({ getKey: () => key }) })
  const raison = {
    getString: () => 'Übersetzung',
    m_214077_: () => ({ m_237508_: () => 'gtceu.recipe_logic.insufficient_out' }),
    m_7532_: () => collection([{}, composant('recipe.capability.eu.name')])
  }
  const recetteTest = recette('gtceu:test', 40, {
    ii: [
      contenu({getItems() { throw Error('méthode masquée') }, first: pile('minecraft:iron_ore', 4)}),
      contenu({m_43908_: () => piles('minecraft:gold_ore', 2)})
    ],
    oi: [contenu({})],
    tfi: [contenu(liquide('minecraft:water', 3))]
  })
  recetteTest.conditions = collection([{
    getTranslationKey: () => 'gtceu.recipe.condition.cleanroom',
    isReverse: () => false, isOr: () => true
  }])
  recetteTest.data = { getInt: key => key === 'ebf_temp' ? 1700 : 0 }
  turbine.getRecipeLogic = () => ({
    ...logique('WAITING', {recette: recetteTest}), getWaitingReason: () => raison
  })
  const sorties = Array.from({length: 33}, () => contenu(objet('test:dust', 1)))
  four.getRecipeLogic = () => ({
    ...logique('IDLE', {recette: recette('test:surcharge', 10, {oi: sorties})}),
    getFailureReasons: () => collection([
      { getContents: () => ({ getKey: () => 'gtceu.recipe_logic.insufficient_in' }),
        getSiblings: () => collection([{}, composant('recipe.capability.fluid.name')]) },
      composant('texte arbitraire à ne pas envoyer'),
      { getString: () => 'texte libre' }
    ])
  })
  for (const [i, id] of ['functionalstorage:ender_drawer', 'sophisticatedstorage:storage_io',
    'sophisticatedstorage:storage_input', 'sophisticatedstorage:storage_output',
    'sophisticatedstorage:storage_link'].entries()) poser([i, 65, 5], id, coffre())
}
if (scenario === 'erreurs') {
  let premier = true
  four.getFrontFacing = () => {
    if (premier) {
      premier = false
      throw Error('contenu sensible')
    }
    return DIR('north')
  }
}
if (scenario === 'energie') {
  poser([4, 64, 1], 'gtceu:ev_diode', machine({
    getPos: () => new BlockPos(4, 64, 1), getDefinition: () => definition(4), getAmps: () => 2,
    getFrontFacing: () => DIR('east'), getLevel: () => level
  }))
  poser([4, 64, 2], 'gtceu:ev_diode', machine({
    getPos: () => new BlockPos(4, 64, 2), getDefinition: () => definition(4),
    getFrontFacing: () => DIR('west'), getLevel: () => level
  }))
  poser([4, 64, 3], 'gtceu:cleanroom', machine({
    getPos: () => new BlockPos(4, 64, 3), getDefinition: () => definition(1), getTier: () => 3,
    getParts: () => collection([hatchEnergie]), isFormed: () => true, isClean: () => false,
    getCleanroomReceivers: () => collection([four]),
    addDisplayText(lignes) {
      lignes.add({ getContents: () => ({}) })
      lignes.add({ getContents: () => ({ getKey: () => 'gtceu.multiblock.cleanroom.clean_amount', getArgs: () => [94] }) })
    },
    getRecipeLogic: () => ({ ...logique('IDLE', { progres: 20 }), getMaxProgress: () => 80 })
  }))
  poser([4, 64, 4], 'gtceu:maintenance_hatch', machine({
    getDefinition: () => definition(1), getNumMaintenanceProblems: () => 3
  }))
  Object.assign(monde.get('8,64,14').entity, {
    getBlockedConnections: () => 72, getPaintingColor: () => 256,
    getAverageAmperage: () => 1.25, getAverageVoltage: () => 31.5
  })
  // Le propriétaire du Controller peut être différent de celui d'un hatch.
  pieces.push(etranger)
  let filtre = pile('gtceu:item_filter', 1)
  filtre.copy = () => ({ copie: true })
  convoyeur.getFilterHandler = () => ({ getFilterItem: () => filtre })
  pompe.getFilterMode = () => 'FILTER_INSERT'
  pompe.getAttachItem = () => pile('gtceu:fluid_filter', 1, {copy: () => ({ copie: true })})
  pompe.getAllowFlow = () => 'DISABLED'
}
if (scenario === 'degrade') {
  // Une longue ligne de pipes (une pompe sur le plus loin) : le relevé dépasse les pages permises.
  for (let x = 16; x < 46; x++) {
    poser([x, 70, 1], 'gtceu:tin_small_item_pipe', tuyau(['west', 'east'], etain, x === 45 ? { up: pompe } : {}))
  }
  for (let x = 16; x < 26; x++) poser([x, 71, 1], 'minecraft:barrel', coffre())
}
// Chunks chargés : les 5 x 5 autour du joueur et le claim (5, 0). Le claim (6, 0) ne l'est pas.
const charges = new Set(['5,0'])
for (let x = -2; x <= 2; x++) for (let z = -2; z <= 2; z++) charges.add(x + ',' + z)
// Une entité retirée depuis la copie des positions du chunk est passée.
const fantome = new BlockPos(1, 70, 1)
function positionsDuChunk(cx, cz) {
  const positions = [...monde.values()]
    .filter(b => Math.floor(b.x / 16) === cx && Math.floor(b.z / 16) === cz)
    .map(b => new BlockPos(b.x, b.y, b.z))
  if (cx === 0 && cz === 0) positions.push(fantome)
  return positions
}
const level = {
  dimension: OW,
  isLoaded: () => true, mayInteract: () => true,
  getBlock: pos => {
    // Scénario rotation : le premier relevé épuise ses 60 s en finissant le chunk du joueur.
    if (sautHorloge && pos.x === 1 && pos.y === 70 && pos.z === 1) {
      sautHorloge = false
      horloge += 60000
    }
    const b = monde.get(cle(pos.x, pos.y, pos.z))
    return b ? Object.assign({ pos }, b) : { pos, id: 'minecraft:air', entity: null, inventory: null, x: pos.x, y: pos.y, z: pos.z }
  },
  getChunkSource: () => ({
    getChunkNow: (cx, cz) => charges.has(cx + ',' + cz) ? { getBlockEntitiesPos: () => collection(positionsDuChunk(cx, cz)) } : null
  })
}

// ---------- FTB Chunks ----------
const cleDimension = id => ({ location: () => ({ toString: () => id }) })
// Sans location() lisible, l'identifiant se lit dans le texte de la ResourceKey.
const cleTexte = id => ({ toString: () => 'ResourceKey[minecraft:dimension / ' + id + ']' })
const claim = (x, z, cleDim) => ({ getPos: () => ({ x: () => x, z: () => z, dimension: () => cleDim }) })
const claims = [
  claim(0, 0, cleDimension(OW)), claim(5, 0, cleTexte(OW)), claim(6, 0, cleDimension(OW)),
  claim(9, 9, cleDimension('minecraft:the_nether'))
]
const gestionnaire = {
  getOrCreateData: () => ({ getClaimedChunks: () => collection(claims) }),
  getChunk: () => ({}),
  // Le coffre en (14, 64, 14) est dans un claim d'une autre équipe.
  shouldPreventInteraction: (joueur, main, pos) => pos.x === 14 && pos.y === 64 && pos.z === 14
}
class ChunkDimPos { constructor(level, pos) { this.pos = pos } }

// ---------- KubeJS ----------
const envois = []
let tick = 0
const joueur = {
  level, getName: () => ({ getString: () => 'Ben' }), getX: () => 8.5, getY: () => 64, getZ: () => 8.5,
  sendData: (canal, data) => envois.push({ canal, tick, data: JSON.parse(JSON.stringify(data)) })
}
const classes = {
  'java.util.ArrayList': ArrayList, 'net.minecraft.core.BlockPos': BlockPos,
  'net.minecraft.core.Direction': { values: () => tableauJava(DIRS, 'net.minecraft.core.Direction') },
  'net.minecraft.world.InteractionHand': { MAIN_HAND: 'main' },
  'net.minecraftforge.registries.ForgeRegistries': { FLUIDS: { getKey: f => f.id }, ITEMS: { getKey: o => o.id } },
  'net.minecraftforge.common.capabilities.ForgeCapabilities': { FLUID_HANDLER: 'fh' },
  'com.gregtechceu.gtceu.common.machine.owner.MachineOwner': { canOpenOwnerMachine: (p, mm) => mm !== etranger },
  'com.gregtechceu.gtceu.api.recipe.RecipeHelper': RecipeHelper,
  'com.gregtechceu.gtceu.api.capability.GTCapabilityHelper': {
    getEnergyContainer: (_, pos) => pos.z === 1 ? new Compteur() : null
  },
  'com.gregtechceu.gtceu.api.machine.trait.NotifiableEnergyContainer': Compteur,
  'com.gregtechceu.gtceu.api.cover.filter.ItemFilter': {
    loadFilter: f => f.copie ? {
      getMatches: () => tableauJava([pile('minecraft:diamond', 1), pile('minecraft:air', 0)], 'ItemStack'),
      isBlackList: () => false, isIgnoreNbt: () => true
    } : null
  },
  'com.gregtechceu.gtceu.api.cover.filter.FluidFilter': {
    loadFilter: f => f.copie ? {
      getMatches: () => tableauJava([fluide('minecraft:water', 1000)], 'FluidStack'),
      isBlackList: () => true, isIgnoreNbt: () => false
    } : null
  },
  'com.gregtechceu.gtceu.api.capability.recipe.ItemRecipeCapability': { CAP: 'item' },
  'com.gregtechceu.gtceu.api.capability.recipe.FluidRecipeCapability': { CAP: 'fluid' },
  'com.gregtechceu.gtceu.common.item.IntCircuitBehaviour': IntCircuitBehaviour,
  'appeng.blockentity.networking.CableBusBlockEntity': CableBus,
  'appeng.parts.networking.CablePart': CablePart,
  'dev.ftb.mods.ftbchunks.api.FTBChunksAPI': { api: () => ({ isManagerLoaded: () => true, getManager: () => gestionnaire }) },
  'dev.ftb.mods.ftbchunks.FTBChunksWorldConfig': { DISABLE_PROTECTION: { get: () => false }, noWilderness: () => false },
  'dev.ftb.mods.ftbchunks.api.Protection': { INTERACT_BLOCK: 'interaction' },
  'dev.ftb.mods.ftblibrary.math.ChunkDimPos': ChunkDimPos
}
const Java = { loadClass: name => classes[name] || (() => { throw new Error('classe inconnue ' + name) })() }
if (scenario.startsWith('identites')) {
  Object.assign(classes, require('./identites_serveur'))
  const origine = four.getRecipeLogic
  four.getRecipeLogic = () => ({ ...origine(), getTotalContinuousRunningTime: () => 171 })
  const or = turbine.getRecipeLogic
  turbine.getRecipeLogic = () => ({ ...or(), getTotalContinuousRunningTime: () => 2 ** 53 })
}

// Les plafonds réduits d'un scénario remplacent les constantes du script.
let source = fs.readFileSync(process.argv[2], 'utf8')
function plafond(nom, valeur) {
  const motif = new RegExp('const ' + nom + ' = \\d+')
  if (!motif.test(source)) throw new Error('constante introuvable : ' + nom)
  source = source.replace(motif, 'const ' + nom + ' = ' + valeur)
}
if (scenario === 'identites-limite') {
  plafond('SUIVI_MACHINES_MAX', 2)
} else if (scenario === 'pages') {
  plafond('TAILLE_PARTIE', 400)
  plafond('BASE_PARTIES_PAGE', 3)
} else if (scenario === 'degrade') {
  // Place pour les deux covers proches, état des tuyaux et leurs dates comprises.
  plafond('TAILLE_PARTIE', 175)
  plafond('BASE_PARTIES_PAGE', 3)
} else if (scenario === 'octets') {
  // Texte hors ASCII laissé tel quel : les pages se coupent alors à TAILLE_MAX octets, pas au nombre
  // de morceaux.
  const ascii = "if (!/[^\\x00-\\x7f]/.test(texte)) return texte"
  if (!source.includes(ascii)) throw new Error('jsonAscii introuvable')
  source = source.replace(ascii, 'return texte')
  plafond('TAILLE_PARTIE', 100)
  plafond('TAILLE_MAX', 300)
  plafond('BASE_PAGES_MAX', 99)
} else if (scenario === 'limites') {
  plafond('BASE_MACHINES_MAX', 3)
  plafond('BASE_TUYAUX_MAX', 2)
  plafond('BASE_ME_MAX', 1)
  plafond('BASE_AUTRES_MAX', 1)
}
// Horloge simulée : chaque lecture avance d'une milliseconde (de 2 s pour le scénario duree).
let horloge = 1790000000000
let sautHorloge = scenario === 'rotation'
const pas = scenario === 'duree' ? 2000 : 1
const handlers = {}, ticks = [], console_ = []
const ctx = {
  Java, Date: { now: () => (horloge += pas) },
  console: { error: m => console_.push(String(m)), log: () => {}, warn: () => {} },
  Platform: { isLoaded: m => scenario !== 'sans-ftb' && m === 'ftbchunks' },
  NetworkEvents: { dataReceived: (c, f) => { handlers[c] = f } }, ServerEvents: { tick: f => ticks.push(f) }
}
vm.createContext(ctx)
vm.runInContext(source, ctx)

function demander(n, dimension) {
  const data = {
    getInt: k => k === 'n' ? n : 0, getString: k => k === 'dimension' ? dimension : '',
    contains: k => k === 'n' || k === 'dimension'
  }
  handlers['assistant_ia_base']({ data, player: joueur })
}
const termines = () => envois.filter(e => e.canal === 'assistant_ia_base' && e.data.page === e.data.pages - 1).length
function tourner(max, arret) {
  for (let i = 0; i < max && !arret(); i++) {
    tick++
    let connecte = scenario === 'reconnexion' && tick > 5 ? {...joueur} : joueur
    ticks.forEach(f => f({ server: { players: collection([connecte]) } }))
  }
}
if (scenario === 'identites') {
  for (let n = 1; n <= 5; n++) {
    if (n === 3) monde.get('3,64,0').entity = machine({...four})
    level.mayInteract = (_, pos) => !(n === 4 && pos.x === 3 && pos.z === 0)
    demander(n, OW)
    tourner(3000, () => termines() >= n)
  }
} else if (scenario === 'autre-dimension') {
  // Une demande d'une autre dimension est ignorée, sans remplacer la demande valable en attente.
  demander(7, 'minecraft:the_nether')
  tourner(300, () => false)
  demander(8, OW)
  demander(9, 'minecraft:the_nether')
  tourner(3000, () => termines() >= 1)
} else if (scenario === 'rotation') {
  // Le premier relevé manque de temps après le chunk du joueur : le suivant lit d'abord les autres.
  demander(7, OW)
  tourner(3000, () => termines() >= 1)
  tourner(5, () => false)
  demander(8, OW)
  tourner(3000, () => termines() >= 2)
} else if (scenario === 'cadence' || scenario === 'erreurs') {
  // Une demande pendant le relevé, une autre pendant le délai : la dernière seule est servie, 600 ticks
  // après le début du premier relevé.
  demander(7, OW)
  tourner(5, () => false)
  demander(8, OW)
  tourner(3000, () => termines() >= 1)
  tourner(5, () => false)
  demander(9, OW)
  tourner(3000, () => termines() >= 2)
  tourner(700, () => false)
} else {
  demander(7, OW)
  tourner(5000, () => termines() >= 1)
}

// Les pages de chaque relevé, recollées dans l'ordre.
const releves = {}
for (const e of envois) {
  const d = e.data
  const r = releves[d.releve] || (releves[d.releve] = { demande: d.demande, pages: d.pages, recues: [], ticks: [] })
  r.recues[d.page] = d
  r.ticks.push(e.tick)
}
for (const r of Object.values(releves)) {
  r.morceaux = r.recues.map(d => Array.from({ length: d.n }, (_, i) => d['p' + i].length))
  r.textes = r.recues.map(d => Array.from({ length: d.n }, (_, i) => d['p' + i]).join(''))
  r.json = r.textes.join('')
  r.trame = JSON.parse(r.json)
  delete r.recues
}
fs.writeFileSync(process.argv[3], JSON.stringify({
  scenario, canaux: Object.keys(handlers), tours: tick, console: console_,
  envois: envois.map(e => ({ canal: e.canal, tick: e.tick, cles: Object.keys(e.data).sort(),
    releve: e.data.releve, demande: e.data.demande, page: e.data.page, pages: e.data.pages, n: e.data.n })),
  releves
}))
