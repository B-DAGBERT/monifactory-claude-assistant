// Fixture sans serveur. Exécute les fonctions du script distribué dans un contexte KubeJS simulé.
const fs = require('node:fs')
const vm = require('node:vm')
const script = fs.readFileSync(process.argv[2], 'utf8')
const faces = ['down', 'up', 'north', 'south', 'west', 'east']
const settings = { LOCK_CRAFTING_MODE: 'NONE', ACCESS: 'READ', FILTER_ON_EXTRACT: 'YES',
  STORAGE_FILTER: 'EXTRACTABLE_ONLY', REDSTONE_CONTROLLED: 'LOW_SIGNAL', FUZZY_MODE: 'IGNORE_ALL' }
const named = name => ({ name: () => name })
const constants = new Proxy({}, { get: (_, k) => k })
const ctx = {
  Java: { loadClass(name) {
    if (name.endsWith('.Direction')) return { values: () => faces }
    if (name.endsWith('.ForgeRegistries')) return { ITEMS: { getKey: x => x } }
    if (name.endsWith('.MachineOwner')) return { canOpenOwnerMachine: (_, m) => m.allowed }
    if (name.endsWith('.IActionSource')) return { ofMachine: x => x }
    if (name.endsWith('.PatternProviderTarget')) return {
      get(level, pos, entity, side, source) { return entity.adapter(level, pos, side, source) }
    }
    return constants
  } },
  ServerEvents: { tick() {} }, NetworkEvents: { dataReceived() {} }, Date: { now: () => 100 }
}
vm.runInNewContext(script, ctx)
const same = { equals(other) { return this === other } }
function key(id, fluid = false, tagged = false) {
  let k = { ...same, hasTag: () => tagged, dropSecondary() { return this },
    getId: () => id, toStack: n => ({ getAmount: () => n }) }
  if (fluid) k.getFluid = () => ({})
  else k.getItem = () => ({})
  return k
}
const iron = key('test:iron'), gas = key('test:gas', true), foreign = key('test:other')
const stack = (k, n = 0) => ({ what: () => k, amount: () => n })
const inventory = a => ({ size: () => a.length, getStack: i => a[i] })
function read(id, opts = {}) {
  const calls = []
  const grid = { ...same }, node = { getGrid: () => grid }
  const pos = n => ({ getX: () => 1, getY: () => n, getZ: () => 3,
    relative(f) { if (f !== 'down') throw Error('face'); return pos(n-1) } })
  let machine = { ...same, allowed: !opts.denied }
  const handler = {}
  const target = { ...same, getMetaMachine: () => machine,
    adapter(world, p, side, source) {
      calls.push(['adapter', world === level, p.getY(), side, source === part])
      if (opts.noAdapter) return null
      return { insert(what, amount, action) {
        calls.push([what.getId(), amount, action])
        return what === iron ? 1 : 0
      } }
    },
    getCapability(cap, face) {
      calls.push([cap, face])
      if (opts.broken) throw Error('API manquante')
      return { orElse: () => cap === 'FLUID_HANDLER' && !opts.fluid ? null : handler }
    } }
  const logic = {
    getConfigManager: () => ({ getSetting: name => named(settings[name]) }),
    getReturnInv: () => inventory([stack(iron, 1)]),
    isBusy: () => true, isBlocking: () => true, getBlockingMode: () => named('SMART'),
    getCraftingLockedReason: () => named('NONE'),
    getConfig: () => inventory(opts.filters || []),
    getStorage: () => inventory([stack(gas, 1000)])
  }
  const part = { ...same, ...logic, getLogic: () => logic, getInterfaceLogic: () => logic,
    getGridNode: () => opts.wrongGrid ? { getGrid: () => ({}) } : node,
    getPartItem: () => id, isActive: () => true, getPriority: () => 3,
    getInstalledUpgrades: name => name === 'CAPACITY_CARD' ? (opts.cards || 0) : 1 }
  const host = { ...same, getBlockPos: () => pos(2), getLevel: () => level, getGridNode: () => node,
    getPart: face => face === 'down' ? part : null }
  const level = { dimension: 'test:dim', getBlock(p) {
    if (p.getY() === 2) return { entity: host }
    calls.push(['target'])
    return { entity: target, id: opts.linked ? 'gtceu:me_input_bus' : opts.fluid ? 'gtceu:ev_input_hatch_9x' : 'gtceu:lv_input_bus' }
  } }
  const provider = { p: [1,2,3], b: id, face: 'down' }
  const g = { g: grid, clesCpu: [
    { id: 'test:iron', unite: 'item', cle: iron }, { id: 'test:gas', unite: 'mB', cle: gas },
    { id: 'test:other', unite: 'item', cle: foreign }], sortiesCpu: { 'test:product': 'item' } }
  const w = { joueur: { level }, dimension: level.dimension, grilles: [g], ports: [], controles: [],
    source: { getChunkNow: () => ({}) }, autorise: p => !opts.hidden || p.getY() !== 1,
    portsPartiels: false, octetsPorts: 0, providers: [provider], fluides: { 'test:gas': true } }
  ctx.indexerInsertionsMe(w, g, 0, [[['test:iron']], [['test:gas']]], [['test:product', 1]])
  ctx.indexerInsertionsMe(w, g, 0, [[['test:other']]], [['test:unused', 1]])
  ctx.collecterPortsMe(w, host, 0)
  const verify = () => w.controles.length && ctx.verifierPortMe(w, w.controles[0].port)
  const before = verify()
  machine.allowed = false
  const revoked = verify()
  machine.allowed = true
  host.getPart = () => ({ ...part })
  const replaced = verify()
  return { calls, before, revoked, replaced, ports: w.ports, partial: w.portsPartiels }
}
const provider = 'expatternprovider:ex_pattern_provider_part'
process.stdout.write(JSON.stringify({
  provider: read(provider), fluid: read(provider, { fluid: true }), broken: read(provider, { broken: true }),
  denied: read(provider, { denied: true }), hidden: read(provider, { hidden: true }),
  linked: read(provider, { linked: true }), noAdapter: read(provider, { noAdapter: true }),
  wrong: read(provider, { wrongGrid: true }),
  storage: read('ae2:storage_bus', { filters: [stack(gas), ...Array(17).fill(null), stack(iron)] }),
  tagged: read('expatternprovider:ex_import_bus_part', { filters: [stack(gas), stack(key('test:private', false, true))] }),
  limit: read('ae2:export_bus', { filters: Array(40).fill(stack(iron)), cards: 3 }),
  iface: read('expatternprovider:ex_interface_part', { filters: [stack(iron, 12)] })
}))
