// Assistant Monifactory, côté serveur : regarde autour de chaque joueur qui a l'assistant (coffres, machines
// GregTech, boilers, multiblocs) et répartit les relevés sur les ticks du serveur.
// LECTURE SEULE : ce script ne modifie rien dans le monde.
// À déposer dans kubejs/server_scripts/ sur le serveur, puis /reload (ou redémarrer le serveur).
//
// Pièges de ce Rhino (KubeJS 6), comme dans le script client :
// - les listes internes de Java refusent les appels : liste() les copie dans une ArrayList ;
// - pas de let/const dans un bloc à l'intérieur d'une fonction fléchée : utiliser des fonctions normales.

const VERSION_SERVEUR = 6
const RAYON_CHUNKS = 2            // 5 x 5 chunks autour du joueur (80 blocs de côté)
const INTERVALLE = 60             // intervalle minimal par joueur, en ticks
const PRESENCE_MAX = 600         // ticks sans signe de vie du client
const TAILLE_PARTIE = 20000       // 3 octets max par unité UTF-16 dans une chaîne NBT
const TAILLE_MAX = 600000         // plafond en octets pour le contenu UTF modifié du relevé
const CASES_MAX = 200             // cases lues au plus par inventaire
const IGNORES = /pipe|cable|wire|conduit|(?:^|[:_])frame(?:_|$)|_sign|banner|bed$|skull|head$/

// Ces capacités exposent un stock personnel ou le stock d'autres blocs à distance.
const STOCKS_LIES = /^(?:lootr:|enderchests:|minecraft:ender_chest$|sophisticatedstorage:(?:controller$|.*storage_connector$)|functionalstorage:(?:framed_)?(?:storage_controller|controller_extension)$)/
const COFFRES_DOUBLES = /^(?:minecraft:(?:trapped_)?chest|sophisticatedstorage:(?:.*_)?chest)$/
const ArrayList = Java.loadClass('java.util.ArrayList')
let ticksServeur = 0
let prochainEnvoi = 0
const presents = Object.create(null) // nom du joueur -> dernier signal et échéance de scan
const erreursServeur = []
let ftbChunks = null
let proprietaireGregTech = null

function noterErreurServeur(ou, e) {
  const msg = (ou + ' : ' + e).slice(0, 256)
  if (erreursServeur.indexOf(msg) < 0) {
    erreursServeur.push(msg)
    if (erreursServeur.length > 8) erreursServeur.shift()
    console.error('Assistant IA serveur, ' + msg)
  }
}

function essayerServeur(nom, tache) {
  try { tache() } catch (e) { noterErreurServeur(nom, e) }
}

function liste(x) {
  if (x == null) return []
  const out = []
  // Un tableau Java lève une erreur sur un membre inconnu (iterator) au lieu de rendre undefined.
  let collection = false
  try { collection = typeof x.iterator == 'function' } catch (e) { collection = false }
  if (collection) {
    let it = new ArrayList(x).iterator()
    while (it.hasNext()) out.push(it.next())
  } else {
    for (let i = 0; i < x.length; i++) out.push(x[i])
  }
  return out
}

function str(x) { return x == null ? '' : String(x) }
function longueur(s) { return typeof s.length == 'function' ? s.length() : s.length }

function dansLimite(texte) {
  const n = longueur(texte)
  if (n > TAILLE_MAX) return false
  if (3 * n <= TAILLE_MAX) return true
  let octets = 0
  for (let i = 0; i < n; i++) {
    let code = texte.charCodeAt(i)
    octets += code >= 1 && code <= 127 ? 1 : code <= 2047 ? 2 : 3
    if (octets > TAILLE_MAX) return false
  }
  return true
}


// Première lecture qui marche parmi plusieurs (les noms des méthodes de Minecraft varient selon KubeJS)
function premiere(ou, lectures) {
  let derniere = null
  for (let i = 0; i < lectures.length; i++) {
    try {
      let v = lectures[i]()
      if (v != null) return v
    } catch (e) { derniere = e }
  }
  if (derniere != null) noterErreurServeur(ou, derniere)
  return null
}

// ---------- Droits de lecture ----------

function autorisationScan(joueur, level) {
  try {
    if (!Platform.isLoaded('ftbchunks')) return () => true
    if (ftbChunks == null) {
      ftbChunks = {
        api: Java.loadClass('dev.ftb.mods.ftbchunks.api.FTBChunksAPI'),
        config: Java.loadClass('dev.ftb.mods.ftbchunks.FTBChunksWorldConfig'),
        interaction: Java.loadClass('dev.ftb.mods.ftbchunks.api.Protection').INTERACT_BLOCK,
        main: Java.loadClass('net.minecraft.world.InteractionHand').MAIN_HAND,
        ChunkDimPos: Java.loadClass('dev.ftb.mods.ftblibrary.math.ChunkDimPos')
      }
    }
    let api = ftbChunks.api.api()
    if (!api.isManagerLoaded()) return null
    let manager = api.getManager()
    if (ftbChunks.config.DISABLE_PROTECTION.get() == true) return () => true
    let zoneNonRevendiqueeProtegee = ftbChunks.config.noWilderness(joueur)
    return function (pos) {
      try {
        // FTB affiche un message en zone non revendiquée protégée. Le scan y reste silencieux.
        if (zoneNonRevendiqueeProtegee && manager.getChunk(new ftbChunks.ChunkDimPos(level, pos)) == null) {
          return false
        }
        let interdit = manager.shouldPreventInteraction(joueur, ftbChunks.main, pos, ftbChunks.interaction, null)
        return interdit === true ? false : interdit === false ? true : null
      } catch (e) {
        noterErreurServeur('droits FTB Chunks', e)
        return null
      }
    }
  } catch (e) {
    noterErreurServeur('droits FTB Chunks', e)
    return null
  }
}

function droitMonde(joueur, level, pos) {
  try {
    let droit = typeof level.mayInteract == 'function'
      ? level.mayInteract(joueur, pos) : level.m_7966_(joueur, pos)
    return droit === true ? true : droit === false ? false : null
  } catch (e) {
    noterErreurServeur('droits du monde', e)
    return null
  }
}

function droitMachine(joueur, machine) {
  try {
    if (proprietaireGregTech == null) {
      proprietaireGregTech = Java.loadClass('com.gregtechceu.gtceu.common.machine.owner.MachineOwner')
    }
    let droit = proprietaireGregTech.canOpenOwnerMachine(joueur, machine)
    return droit === true ? true : droit === false ? false : null
  } catch (e) {
    noterErreurServeur('droits GregTech', e)
    return null
  }
}

function masquerBloc(pos, couverture, droit) {
  if (droit == null) couverture.complet = false
  if (couverture.masques == null) return
  try {
    let p = [
      Number(typeof pos.getX == 'function' ? pos.getX() : pos.m_123341_()),
      Number(typeof pos.getY == 'function' ? pos.getY() : pos.m_123342_()),
      Number(typeof pos.getZ == 'function' ? pos.getZ() : pos.m_123343_())
    ]
    if (!p.every(Number.isSafeInteger)) throw new Error('Position de lecture invalide')
    couverture.masques.push(p)
  } catch (e) {
    couverture.complet = false
    couverture.droitsIndisponibles = true
    noterErreurServeur('position protégée', e)
  }
}

function verrouilleOuButin(bloc) {
  const nbt = bloc.entityData
  if (nbt == null) return true
  const verrou = typeof nbt.getString == 'function' ? nbt.getString('Lock') : nbt.m_128461_('Lock')
  const butin = typeof nbt.contains == 'function' ? nbt.contains('LootTable') : nbt.m_128441_('LootTable')
  return str(verrou) !== '' || butin == true
}

function stockageLisible(bloc, info, level, couverture, autorise) {
  const id = info.b
  if (STOCKS_LIES.test(id)) return false
  const vanilla = id.startsWith('minecraft:')
  if (vanilla && verrouilleOuButin(bloc)) {
    masquerBloc(bloc.pos, couverture, false)
    return false
  }
  if (!COFFRES_DOUBLES.test(id)) return true

  const proprietes = bloc.properties
  const type = str(proprietes.get('type'))
  if (type === 'single') {
    info.jumeau = []
    return true
  }
  if (type !== 'left' && type !== 'right') return false
  const directions = ['north', 'east', 'south', 'west']
  const facing = directions.indexOf(str(proprietes.get('facing')))
  if (facing < 0) return false
  const autre = bloc[directions[(facing + (type === 'left' ? 1 : 3)) % 4]]
  const pos = autre.pos
  const charge = typeof level.isLoaded == 'function' ? level.isLoaded(pos) : level.m_46749_(pos)
  if (charge != true) {
    couverture.complet = false
    return false
  }
  const droit = autorise(pos)
  if (droit !== true) {
    masquerBloc(bloc.pos, couverture, droit)
    return false
  }
  if (str(autre.id) !== id) return false
  if (vanilla && verrouilleOuButin(autre)) {
    masquerBloc(bloc.pos, couverture, false)
    return false
  }
  if (str(autre.properties.get('facing')) !== directions[facing]
      || str(autre.properties.get('type')) !== (type === 'left' ? 'right' : 'left')) return false
  info.jumeau = [Number(autre.x), Number(autre.z)]
  return true
}

// ---------- Ce qu'il y a dans un chunk ----------

function positionsTechniques(source, cx, cz) {
  let chunk = null
  if (typeof source.getChunkNow == 'function') chunk = source.getChunkNow(cx, cz)
  else if (typeof source.m_7131_ == 'function') chunk = source.m_7131_(cx, cz)
  if (chunk == null) return null
  const positions = premiere('blocs du chunk', [
    () => chunk.getBlockEntitiesPos(),
    () => chunk.m_5928_(),
    () => chunk.getBlockEntities().keySet(),
    () => chunk.m_62954_().keySet()
  ])
  return positions == null ? null : liste(positions)
}

function lireInventaireBloc(bloc, couverture) {
  const inv = bloc.inventory
  if (inv == null) return null
  const cases = Number(inv.getSlots())
  if (!Number.isSafeInteger(cases) || cases < 0 || cases > CASES_MAX) {
    couverture.complet = false
    return null
  }
  if (cases === 0) return null
  const total = Object.create(null)
  for (let i = 0; i < cases; i++) {
    let st = inv.getStackInSlot(i)
    if (st == null || st.isEmpty()) continue
    let id = str(st.id)
    let count = Number(st.getCount())
    if (!id || !Number.isSafeInteger(count) || count <= 0) {
      couverture.complet = false
      return null
    }
    total[id] = (total[id] || 0) + count
  }
  return Object.keys(total).map(k => [k, total[k]])
}

function quantite(reservoir) {
  return [Number(reservoir.getFluidInTank(0).getAmount()), Number(reservoir.getTankCapacity(0))]
}

// État d'une machine GregTech : recette en cours, attente (et pourquoi), boiler, multibloc formé
function etatMachine(mm) {
  const m = {}
  if (typeof mm.getRecipeLogic == 'function') {
    let rl = mm.getRecipeLogic()
    m.s = str(rl.getStatus())
    m.pr = Number(rl.getProgress())
    m.du = Number(rl.getDuration())
    let raison = rl.getWaitingReason()
    if (raison != null) m.r = str(raison.getString()).slice(0, 256)
  }
  if (typeof mm.isFormed == 'function') m.f = mm.isFormed() == true
  if (mm.waterTank != null && typeof mm.getCurrentTemperature == 'function') {
    m.eau = quantite(mm.waterTank)
    m.t = [Number(mm.getCurrentTemperature()), Number(mm.getMaxTemperature())]
    m.se = mm.isHasNoWater() == true
  }
  if (mm.steamTank != null) m.vap = quantite(mm.steamTank)
  return m
}

function decrireBloc(level, pos, couverture, autorise, joueur) {
  const droit = autorise(pos)
  if (droit !== true) {
    masquerBloc(pos, couverture, droit)
    return null
  }
  const bloc = level.getBlock(pos)
  const id = str(bloc.id)
  if (IGNORES.test(id)) return null
  const info = { p: [Number(bloc.x), Number(bloc.y), Number(bloc.z)], b: id }
  if (!stockageLisible(bloc, info, level, couverture, autorise)) return null
  let mm = null
  try {
    let entite = bloc.entity
    if (entite != null) mm = entite.metaMachine
  } catch (e) {
    masquerBloc(pos, couverture, null)
    noterErreurServeur('identité GregTech ' + id, e)
    return null
  }
  if (mm != null) {
    let acces = droitMachine(joueur, mm)
    if (acces !== true) {
      masquerBloc(pos, couverture, acces)
      return null
    }
    try { info.m = etatMachine(mm) } catch (e) {
      couverture.complet = false
      noterErreurServeur('machine ' + id, e)
    }
  }
  try {
    let objets = lireInventaireBloc(bloc, couverture)
    if (objets != null) info.o = objets // Un inventaire vide est une observation positive.
  } catch (e) {
    couverture.complet = false
    noterErreurServeur('inventaire ' + id, e)
  }
  if (info.m == null && info.o == null) return null
  return info
}

// ---------- Envoi au joueur ----------

function scannerPour(p, connectes) {
  const nom = str(p.getName().getString())
  const level = p.level
  const source = premiere('source de chunks', [() => level.getChunkSource(), () => level.m_7726_()])
  if (source == null) return
  const px = p.getX(), pz = p.getZ()
  const cx = Math.floor(px / 16), cz = Math.floor(pz / 16)
  const ftb = autorisationScan(p, level)
  const autorise = function (pos) {
    let monde = droitMonde(p, level, pos)
    return monde === true ? ftb(pos) : monde
  }
  let droitsIndisponibles = ftb == null
  let masques = []
  let blocs = []
  const couverts = {}
  if (ftb != null) for (let dx = -RAYON_CHUNKS; dx <= RAYON_CHUNKS; dx++) {
    for (let dz = -RAYON_CHUNKS; dz <= RAYON_CHUNKS; dz++) {
      let x = cx + dx, z = cz + dz
      let positions
      try { positions = positionsTechniques(source, x, z) } catch (e) {
        noterErreurServeur('chunk', e)
        continue
      }
      if (positions == null) continue
      let couverture = { complet: true, masques: masques }
      for (let i = 0; i < positions.length; i++) {
        try {
          let info = decrireBloc(level, positions[i], couverture, autorise, p)
          if (info == null) continue
          if (!info.p.every(Number.isSafeInteger)
              || Math.floor(info.p[0] / 16) !== x || Math.floor(info.p[2] / 16) !== z) {
            couverture.complet = false
            continue
          }
          blocs.push(info)
        } catch (e) {
          couverture.complet = false
          noterErreurServeur('bloc', e)
        }
      }
      if (couverture.droitsIndisponibles) droitsIndisponibles = true
      if (couverture.complet) couverts[x + ',' + z] = [x, z]
    }
  }
  const joueurs = []
  connectes.forEach(autre => {
    if (str(autre.getName().getString()) != nom) {
      joueurs.push({ nom: str(autre.getName().getString()), dimension: str(autre.level.dimension),
        x: Math.floor(autre.getX()), y: Math.floor(autre.getY()), z: Math.floor(autre.getZ()) })
    }
  })
  blocs.sort((a, b) => (Math.abs(a.p[0] - px) + Math.abs(a.p[2] - pz)) - (Math.abs(b.p[0] - px) + Math.abs(b.p[2] - pz)))
  let json = ''
  for (;;) {
    json = JSON.stringify({
      v: VERSION_SERVEUR, t: Date.now(), dimension: str(level.dimension),
      zone: [cx - RAYON_CHUNKS, cz - RAYON_CHUNKS, cx + RAYON_CHUNKS, cz + RAYON_CHUNKS],
      blocs: blocs, joueurs: joueurs, erreurs: erreursServeur,
      chunks_complets: Object.keys(couverts).map(k => couverts[k]),
      blocs_masques: masques, droits_indisponibles: droitsIndisponibles
    })
    if (dansLimite(json)) break
    if (masques.length > 0) {
      droitsIndisponibles = true
      masques = []
      Object.keys(couverts).forEach(k => delete couverts[k])
      continue
    }
    if (blocs.length === 0) {
      if (joueurs.length === 0) return
      joueurs.length = Math.floor(joueurs.length / 2)
      continue
    }
    let garde = Math.floor(blocs.length / 2)
    for (let i = garde; i < blocs.length; i++) {
      let position = blocs[i].p
      delete couverts[Math.floor(position[0] / 16) + ',' + Math.floor(position[2] / 16)]
    }
    blocs = blocs.slice(0, garde)
  }
  const data = {}
  let n = 0
  for (let i = 0; i < longueur(json); i += TAILLE_PARTIE) {
    data['p' + n] = json.substring(i, Math.min(i + TAILLE_PARTIE, longueur(json)))
    n++
  }
  data.n = n
  p.sendData('assistant_ia_monde', data)
}

// Un nouveau signal prolonge la présence et conserve l'échéance du prochain relevé.
NetworkEvents.dataReceived('assistant_ia_present', function (event) {
  essayerServeur('présence', function () {
    const nom = str(event.player.getName().getString())
    let presence = presents[nom]
    if (presence == null) {
      presence = { prochain: ticksServeur + 1 }
      presents[nom] = presence
    }
    presence.signal = ticksServeur
  })
})

ServerEvents.tick(function (event) {
  ticksServeur++
  if (ticksServeur < prochainEnvoi) return

  let suivant = null
  let echeance = ticksServeur + 1
  let actifs = 0
  const noms = Object.keys(presents)
  for (let i = 0; i < noms.length; i++) {
    let nom = noms[i]
    let presence = presents[nom]
    if (ticksServeur - presence.signal > PRESENCE_MAX) {
      delete presents[nom]
      continue
    }
    actifs++
    if (presence.prochain < echeance) {
      suivant = nom
      echeance = presence.prochain
    }
  }
  if (suivant == null) return

  essayerServeur('scan', function () {
    const joueurs = liste(event.server.players)
    const joueur = joueurs.find(p => str(p.getName().getString()) === suivant)
    if (joueur == null) {
      delete presents[suivant]
      return
    }
    // Servir l'échéance la plus ancienne, avec au plus un scan par tick même en surcharge.
    presents[suivant].prochain = ticksServeur + INTERVALLE
    prochainEnvoi = ticksServeur + Math.max(1, Math.floor(INTERVALLE / actifs))
    scannerPour(joueur, joueurs)
  })
})

// ---------- Réseau autour du bloc visé (demandé par le mod) ----------
// Le joueur ouvre le menu de l'assistant ou regarde un bloc à interface : depuis ce bloc et les
// machines proches, on suit les pipes, câbles et covers GregTech jusqu'aux blocs qu'ils relient.
// Toujours en lecture seule, avec les mêmes droits que le relevé autour du joueur, et réparti sur
// plusieurs ticks (quelques millisecondes par tick) pour ne pas ralentir le serveur.

const RESEAU_NOEUDS_MAX = 600
const RESEAU_DISTANCE_MAX = 48     // blocs autour du joueur
const RESEAU_RAYON_DEPART = 8      // machines et pipes proches du joueur servent aussi de départ
const RESEAU_DEPARTS_MAX = 40
const RESEAU_BUDGET_MS = 4         // temps de serveur par tick
const RESEAU_ECART = 40            // ticks entre deux relevés d'un même joueur
const FACES = ['down', 'up', 'north', 'south', 'west', 'east']
const OPPOSEES = [1, 0, 3, 2, 5, 4]
const DECALAGES = [[0, -1, 0], [0, 1, 0], [0, 0, -1], [0, 0, 1], [-1, 0, 0], [1, 0, 0]]
let directionsJava = null
let PositionServeur = null
let CapacitesForge = null
let registreFluides = null
const demandesReseau = Object.create(null)   // nom du joueur -> dernière demande
const derniersReseaux = Object.create(null)  // nom du joueur -> tick du dernier relevé
let travailReseau = null                     // un relevé à la fois

function directions() {
  if (directionsJava == null) {
    // Ordre de l'énumération : DOWN, UP, NORTH, SOUTH, WEST, EAST, comme FACES. Un tableau Java
    // se lit par indice : Rhino lève une erreur sur tout autre membre (iterator compris).
    let valeurs = Java.loadClass('net.minecraft.core.Direction').values()
    let copie = []
    for (let i = 0; i < valeurs.length; i++) copie.push(valeurs[i])
    directionsJava = copie
  }
  return directionsJava
}

function coordonnees(pos) {
  return [
    Number(typeof pos.getX == 'function' ? pos.getX() : pos.m_123341_()),
    Number(typeof pos.getY == 'function' ? pos.getY() : pos.m_123342_()),
    Number(typeof pos.getZ == 'function' ? pos.getZ() : pos.m_123343_())
  ]
}

function positionJava(p) {
  if (PositionServeur == null) PositionServeur = Java.loadClass('net.minecraft.core.BlockPos')
  return new PositionServeur(p[0], p[1], p[2])
}

function estTuyau(entite) {
  return entite != null && typeof entite.getConnections == 'function'
    && typeof entite.isConnected == 'function' && typeof entite.getNodeData == 'function'
}

// Propriétés du matériau, une fois par id : débit (item : stacks/s ; fluide : mB/t), tension…
function proprietesTuyau(entite) {
  const d = entite.getNodeData()
  if (d == null) return { k: 'x' }
  if (typeof d.getTransferRate == 'function' && typeof d.getPriority == 'function') {
    return { k: 'i', r: Number(d.getTransferRate()), pr: Number(d.getPriority()) }
  }
  if (typeof d.getThroughput == 'function') {
    return {
      k: 'f', d: Number(d.getThroughput()), ch: Number(d.getChannels()),
      tmax: Number(d.getMaxFluidTemperature()), gaz: d.isGasProof() == true,
      acide: d.isAcidProof() == true, cryo: d.isCryoProof() == true, plasma: d.isPlasmaProof() == true
    }
  }
  if (typeof d.getVoltage == 'function') {
    return {
      k: 'e', v: Number(d.getVoltage()), a: Number(d.getAmperage()),
      perte: Number(d.getLossPerBlock()), sc: d.isSuperconductor() == true
    }
  }
  return { k: 'x' }
}

// Covers posées : objet, sens, débit réglé (conveyor : objets/s ; pump : mB/s), modes et filtre
function lireCovers(conteneur, dirs) {
  if (conteneur == null || typeof conteneur.getCoverAtSide != 'function') return null
  const out = []
  for (let i = 0; i < 6; i++) {
    let cover = conteneur.getCoverAtSide(dirs[i])
    if (cover == null) continue
    let c = { f: FACES[i] }
    try {
      let objet = cover.getAttachItem()
      if (objet != null && !objet.isEmpty()) c.i = str(objet.id)
    } catch (e) { /* Cover sans objet d'origine. */ }
    if (typeof cover.getTransferRate == 'function') c.r = Number(cover.getTransferRate())
    if (typeof cover.getIo == 'function') c.io = str(cover.getIo())
    if (typeof cover.getDistributionMode == 'function') c.mode = str(cover.getDistributionMode())
    if (typeof cover.getTransferMode == 'function') c.tm = str(cover.getTransferMode())
    if (typeof cover.getGlobalTransferLimit == 'function') c.lim = Number(cover.getGlobalTransferLimit())
    if (typeof cover.getBucketMode == 'function') c.unite = str(cover.getBucketMode())
    if (typeof cover.getManualIOMode == 'function') c.man = str(cover.getManualIOMode())
    if (typeof cover.isWorkingEnabled == 'function') c.on = cover.isWorkingEnabled() == true
    if (typeof cover.getFilterHandler == 'function') {
      try {
        let filtre = cover.getFilterHandler().getFilterItem()
        if (filtre != null && !filtre.isEmpty()) c.filtre = str(filtre.id)
      } catch (e) { /* Pas de filtre lisible. */ }
    }
    out.push(c)
  }
  return out.length > 0 ? out : null
}

function objetsDe(stockage) {
  if (stockage == null || typeof stockage.getSlots != 'function') return null
  const cases = Number(stockage.getSlots())
  if (!Number.isSafeInteger(cases) || cases < 0 || cases > CASES_MAX) return null
  const total = Object.create(null)
  for (let i = 0; i < cases; i++) {
    let st = stockage.getStackInSlot(i)
    if (st == null || st.isEmpty()) continue
    let id = str(st.id)
    total[id] = (total[id] || 0) + Number(st.getCount())
  }
  return Object.keys(total).map(k => [k, total[k]])
}

function idFluide(fluide) {
  if (registreFluides == null) {
    registreFluides = Java.loadClass('net.minecraftforge.registries.ForgeRegistries').FLUIDS
  }
  return str(registreFluides.getKey(fluide.getFluid()))
}

function fluidesDe(reservoirs) {
  if (reservoirs == null || typeof reservoirs.getTanks != 'function') return null
  const n = Number(reservoirs.getTanks())
  if (!Number.isSafeInteger(n) || n < 0 || n > 64) return null
  const out = []
  for (let i = 0; i < n; i++) {
    let fs = reservoirs.getFluidInTank(i)
    let capacite = typeof reservoirs.getTankCapacity == 'function' ? Number(reservoirs.getTankCapacity(i)) : null
    if (fs == null || fs.isEmpty()) {
      if (capacite != null) out.push(['', 0, capacite])
      continue
    }
    out.push([idFluide(fs), Number(fs.getAmount()), capacite])
  }
  return out
}

function fluidesEntite(entite) {
  if (CapacitesForge == null) CapacitesForge = Java.loadClass('net.minecraftforge.common.capabilities.ForgeCapabilities')
  const gestion = entite.getCapability(CapacitesForge.FLUID_HANDLER).orElse(null)
  return gestion == null ? null : fluidesDe(gestion)
}

function positionMachine(machine) {
  const m = typeof machine.getPos == 'function' ? machine : machine.self()
  return coordonnees(m.getPos())
}

// Ce qu'un joueur expert regarde sur une machine : tier, faces, recette, énergie, tampons, covers
function lireMachineReseau(mm, bloc, entite, noeud, dirs) {
  noeud.k = 'm'
  try { noeud.m = etatMachine(mm) } catch (e) { noterErreurServeur('état de machine', e) }
  try { noeud.tier = Number(mm.getDefinition().getTier()) } catch (e) { /* Sans tier. */ }
  if (typeof mm.getFrontFacing == 'function') noeud.fa = str(mm.getFrontFacing())
  if (typeof mm.hasAutoOutputItem == 'function' && mm.hasAutoOutputItem() == true) {
    let face = mm.getOutputFacingItems()
    noeud.so = [face == null ? null : str(face), mm.isAutoOutputItems() == true]
  }
  if (typeof mm.hasAutoOutputFluid == 'function' && mm.hasAutoOutputFluid() == true) {
    let face = mm.getOutputFacingFluids()
    noeud.sf = [face == null ? null : str(face), mm.isAutoOutputFluids() == true]
  }
  if (typeof mm.getRecipeLogic == 'function') {
    let recette = mm.getRecipeLogic().getLastRecipe()
    if (recette != null) {
      noeud.rc = str(recette.id)
      noeud.par = Number(recette.parallels)
    }
  }
  if (typeof mm.getOverclockTier == 'function') noeud.oc = Number(mm.getOverclockTier())
  let energie = mm.energyContainer
  if (energie == null && typeof mm.getEnergyContainer == 'function') energie = mm.getEnergyContainer()
  if (energie != null && typeof energie.getEnergyCapacity == 'function') {
    noeud.en = [Number(energie.getEnergyStored()), Number(energie.getEnergyCapacity()),
      Number(energie.getInputVoltage()), Number(energie.getInputAmperage()),
      Number(energie.getOutputVoltage()), Number(energie.getOutputAmperage())]
  }
  noeud.ei = objetsDe(mm.importItems)
  noeud.eo = objetsDe(mm.exportItems)
  noeud.fi = fluidesDe(mm.importFluids)
  noeud.fo = fluidesDe(mm.exportFluids)
  if (noeud.ei == null && noeud.eo == null) {
    // Bus, hatch, tank ou machine sans tampons séparés : son inventaire et ses réservoirs.
    try { noeud.o = lireInventaireBloc(bloc, { complet: true }) } catch (e) { /* Rien de lisible. */ }
  }
  if (noeud.fi == null && noeud.fo == null) {
    try { noeud.fl = fluidesEntite(entite) } catch (e) { /* Pas de réservoir. */ }
  }
  if (typeof mm.isFormed == 'function' && typeof mm.getParts == 'function' && mm.isFormed() == true) {
    noeud.parts = liste(mm.getParts()).slice(0, 64).map(positionMachine)
  }
  if (typeof mm.getControllers == 'function') {
    noeud.ctrl = liste(mm.getControllers()).slice(0, 4).map(positionMachine)
  }
  if (typeof mm.getCoverContainer == 'function') noeud.cv = lireCovers(mm.getCoverContainer(), dirs)
}

function ajouterPosition(travail, p) {
  if (p == null || !p.every(Number.isSafeInteger)) return
  const cle = p[0] + ',' + p[1] + ',' + p[2]
  if (travail.vus[cle]) return
  if (Math.max(Math.abs(p[0] - travail.centre[0]), Math.abs(p[1] - travail.centre[1]),
    Math.abs(p[2] - travail.centre[2])) > RESEAU_DISTANCE_MAX) {
    travail.tronque = true
    return
  }
  travail.vus[cle] = true
  travail.file.push(p)
}

function voisin(p, face) {
  return [p[0] + DECALAGES[face][0], p[1] + DECALAGES[face][1], p[2] + DECALAGES[face][2]]
}

function charge(level, pos) {
  return (typeof level.isLoaded == 'function' ? level.isLoaded(pos) : level.m_46749_(pos)) == true
}

// Un bloc qui n'est pas un pipe s'ouvre aux pipes tournés vers lui et aux machines qui y déversent.
function voisinsRelies(travail, p, dirs) {
  for (let i = 0; i < 6; i++) {
    let q = voisin(p, i)
    if (travail.vus[q[0] + ',' + q[1] + ',' + q[2]]) continue
    let pos = positionJava(q)
    if (!charge(travail.level, pos) || travail.autorise(pos) !== true) continue
    let entite = travail.level.getBlock(pos).entity
    if (entite == null) continue
    if (estTuyau(entite)) {
      if (entite.isConnected(dirs[OPPOSEES[i]]) == true) ajouterPosition(travail, q)
      continue
    }
    let mm = null
    try { mm = entite.metaMachine } catch (e) { mm = null }
    if (mm == null) continue
    let versMoi = FACES[OPPOSEES[i]]
    if (typeof mm.getOutputFacingItems == 'function' && mm.isAutoOutputItems() == true
        && str(mm.getOutputFacingItems()) === versMoi) ajouterPosition(travail, q)
    else if (typeof mm.getOutputFacingFluids == 'function' && mm.isAutoOutputFluids() == true
        && str(mm.getOutputFacingFluids()) === versMoi) ajouterPosition(travail, q)
  }
}

function visiterReseau(travail, p) {
  const level = travail.level
  const pos = positionJava(p)
  if (!charge(level, pos)) {
    travail.tronque = true
    return
  }
  const droit = travail.autorise(pos)
  if (droit !== true) {
    travail.noeuds.push({ p: p, masque: 1 })
    return
  }
  const bloc = level.getBlock(pos)
  const entite = bloc.entity
  if (entite == null) return
  const id = str(bloc.id)
  const noeud = { p: p, b: id }
  const dirs = directions()
  if (estTuyau(entite)) {
    if (travail.props[id] == null) travail.props[id] = proprietesTuyau(entite)
    noeud.k = travail.props[id].k
    noeud.c = []
    for (let i = 0; i < 6; i++) {
      if (entite.isConnected(dirs[i]) == true) {
        noeud.c.push(FACES[i])
        ajouterPosition(travail, voisin(p, i))
      }
    }
    noeud.cv = lireCovers(entite.getCoverContainer(), dirs)
    travail.noeuds.push(noeud)
    return
  }
  let mm = null
  try { mm = entite.metaMachine } catch (e) { mm = null }
  if (mm != null) {
    let acces = droitMachine(travail.joueur, mm)
    if (acces !== true) {
      travail.noeuds.push({ p: p, masque: 1 })
      return
    }
    lireMachineReseau(mm, bloc, entite, noeud, dirs)
    if (noeud.so != null && noeud.so[1] === true && noeud.so[0] != null) {
      ajouterPosition(travail, voisin(p, FACES.indexOf(noeud.so[0])))
    }
    if (noeud.sf != null && noeud.sf[1] === true && noeud.sf[0] != null) {
      ajouterPosition(travail, voisin(p, FACES.indexOf(noeud.sf[0])))
    }
    ;(noeud.parts || []).concat(noeud.ctrl || []).forEach(q => ajouterPosition(travail, q))
  } else {
    if (STOCKS_LIES.test(id)) return
    noeud.k = 's'
    try { noeud.o = lireInventaireBloc(bloc, { complet: true }) } catch (e) { /* Illisible. */ }
    try { noeud.fl = fluidesEntite(entite) } catch (e) { /* Pas de réservoir. */ }
  }
  voisinsRelies(travail, p, dirs)
  travail.noeuds.push(noeud)
}

function commencerReseau(joueur, demande, nom) {
  const level = joueur.level
  const ftb = autorisationScan(joueur, level)
  if (ftb == null) return null
  const autorise = function (pos) {
    let monde = droitMonde(joueur, level, pos)
    return monde === true ? ftb(pos) : monde
  }
  const centre = [Math.floor(joueur.getX()), Math.floor(joueur.getY()), Math.floor(joueur.getZ())]
  const travail = {
    nom: nom, n: demande.n, level: level, joueur: joueur, autorise: autorise, centre: centre,
    cible: demande.cible, file: [], tete: 0, vus: Object.create(null), noeuds: [],
    props: Object.create(null), tronque: false
  }
  if (demande.cible != null) ajouterPosition(travail, demande.cible)
  // Les machines et pipes proches du joueur, du plus près au plus loin.
  const source = premiere('source de chunks', [() => level.getChunkSource(), () => level.m_7726_()])
  if (source == null) return travail
  const proches = []
  const cx = Math.floor(centre[0] / 16), cz = Math.floor(centre[2] / 16)
  for (let dx = -1; dx <= 1; dx++) {
    for (let dz = -1; dz <= 1; dz++) {
      let positions = positionsTechniques(source, cx + dx, cz + dz) || []
      for (let i = 0; i < positions.length; i++) {
        let q = coordonnees(positions[i])
        let distance = Math.max(Math.abs(q[0] - centre[0]), Math.abs(q[1] - centre[1]), Math.abs(q[2] - centre[2]))
        if (distance <= RESEAU_RAYON_DEPART) proches.push([distance, q])
      }
    }
  }
  proches.sort((a, b) => a[0] - b[0])
  proches.slice(0, RESEAU_DEPARTS_MAX).forEach(e => ajouterPosition(travail, e[1]))
  return travail
}

function allegerNoeud(noeud) {
  const copie = {}
  Object.keys(noeud).forEach(k => {
    if (k !== 'o' && k !== 'ei' && k !== 'eo' && k !== 'fi' && k !== 'fo' && k !== 'fl') copie[k] = noeud[k]
  })
  return copie
}

function envoyerReseau(joueur, travail) {
  let noeuds = travail.noeuds
  let json = ''
  for (let essai = 0; essai < 6; essai++) {
    json = JSON.stringify({
      v: 1, n: travail.n, t: Date.now(), dimension: str(travail.level.dimension),
      cible: travail.cible, joueur: travail.centre, noeuds: noeuds, props: travail.props,
      tronque: travail.tronque, erreurs: erreursServeur
    })
    if (dansLimite(json)) break
    if (essai === 0) {
      noeuds = noeuds.map(allegerNoeud)
    } else {
      noeuds = noeuds.slice(0, Math.floor(noeuds.length / 2))
      travail.tronque = true
    }
  }
  if (!dansLimite(json)) return
  const data = {}
  let parties = 0
  for (let i = 0; i < longueur(json); i += TAILLE_PARTIE) {
    data['p' + parties] = json.substring(i, Math.min(i + TAILLE_PARTIE, longueur(json)))
    parties++
  }
  data.n = parties
  joueur.sendData('assistant_ia_reseau', data)
}

function entierDe(d, cle) {
  return Number(premiere('demande de réseau', [() => d.getInt(cle), () => d.m_128451_(cle)]))
}

function contientCle(d, cle) {
  return (typeof d.contains == 'function' ? d.contains(cle) : d.m_128441_(cle)) == true
}

NetworkEvents.dataReceived('assistant_ia_reseau', function (event) {
  essayerServeur('demande de réseau', function () {
    const d = event.data
    const nom = str(event.player.getName().getString())
    let cible = null
    if (contientCle(d, 'x')) cible = [entierDe(d, 'x'), entierDe(d, 'y'), entierDe(d, 'z')]
    demandesReseau[nom] = {
      n: entierDe(d, 'n'), cible: cible,
      dimension: str(premiere('demande de réseau', [() => d.getString('dimension'), () => d.m_128461_('dimension')]))
    }
  })
})

function tickReseau(serveur) {
  if (travailReseau == null) {
    let noms = Object.keys(demandesReseau)
    let nom = null
    for (let i = 0; i < noms.length; i++) {
      if (ticksServeur - (derniersReseaux[noms[i]] || -RESEAU_ECART) >= RESEAU_ECART) {
        nom = noms[i]
        break
      }
    }
    if (nom == null) return
    let demande = demandesReseau[nom]
    delete demandesReseau[nom]
    derniersReseaux[nom] = ticksServeur
    let joueur = liste(serveur.players).find(p => str(p.getName().getString()) === nom)
    if (joueur == null || str(joueur.level.dimension) !== demande.dimension) return
    travailReseau = commencerReseau(joueur, demande, nom)
    if (travailReseau == null) return
  }
  const travail = travailReseau
  const joueur = liste(serveur.players).find(p => str(p.getName().getString()) === travail.nom)
  // Deux enveloppes Rhino d'un même monde ne sont pas forcément identiques : comparer les noms.
  if (joueur == null || str(joueur.level.dimension) !== str(travail.level.dimension)) {
    travailReseau = null
    return
  }
  const debut = Date.now()
  while (travail.tete < travail.file.length && travail.noeuds.length < RESEAU_NOEUDS_MAX) {
    if (Date.now() - debut >= RESEAU_BUDGET_MS) return
    let p = travail.file[travail.tete++]
    try { visiterReseau(travail, p) } catch (e) { noterErreurServeur('réseau', e) }
  }
  if (travail.tete < travail.file.length) travail.tronque = true
  travailReseau = null
  envoyerReseau(joueur, travail)
}

ServerEvents.tick(function (event) {
  essayerServeur('réseau', function () { tickReseau(event.server) })
})
