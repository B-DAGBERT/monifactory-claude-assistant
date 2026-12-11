// Assistant Monifactory, côté serveur : regarde autour de chaque joueur qui a l'assistant (coffres, machines
// GregTech, boilers, multiblocs) et répartit les relevés sur les ticks du serveur.
// LECTURE SEULE : ce script ne modifie rien dans le monde.
// À déposer dans kubejs/server_scripts/ sur le serveur, puis /reload (ou redémarrer le serveur).
//
// Pièges de ce Rhino (KubeJS 6), comme dans le script client :
// - les listes internes de Java refusent les appels : liste() les copie dans une ArrayList ;
// - pas de let/const dans un bloc à l'intérieur d'une fonction fléchée : utiliser des fonctions normales.

const VERSION_SERVEUR = 11
const RAYON_CHUNKS = 2            // 5 x 5 chunks autour du joueur (80 blocs de côté)
const INTERVALLE = 60             // intervalle minimal par joueur, en ticks
const PRESENCE_MAX = 600         // ticks sans signe de vie du client
const TAILLE_PARTIE = 20000       // 3 octets max par unité UTF-16 dans une chaîne NBT
const TAILLE_MAX = 600000         // plafond en octets pour le contenu UTF modifié du relevé
const CASES_MAX = 200             // cases lues au plus par inventaire
const IGNORES = /pipe|cable|wire(?!mill(?:_|$))|conduit|(?:^|[:_])frame(?:_|$)|_sign|banner|bed$|skull|head$/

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

// Observations supplémentaires uniquement pour les clients ayant activé ces repères.
let classesVisuelles = null
function typesVisuels() {
  if (classesVisuelles == null)
    classesVisuelles = {
      chest: Java.loadClass('net.p3pp3rf1y.sophisticatedstorage.block.ChestBlockEntity'),
      barrel: Java.loadClass('net.p3pp3rf1y.sophisticatedstorage.block.BarrelBlockEntity'),
      cable: Java.loadClass('appeng.parts.networking.CablePart'),
      bus: Java.loadClass('appeng.blockentity.networking.CableBusBlockEntity'),
      fil: Java.loadClass('com.gregtechceu.gtceu.common.blockentity.CableBlockEntity'),
      hatch: Java.loadClass('com.gregtechceu.gtceu.common.machine.multiblock.part.EnergyHatchPartMachine'),
      capacites: Java.loadClass('com.gregtechceu.gtceu.api.machine.multiblock.PartAbility'),
      generateur: Java.loadClass('com.gregtechceu.gtceu.api.machine.SimpleGeneratorMachine'),
      eu: Java.loadClass('com.gregtechceu.gtceu.api.capability.recipe.EURecipeCapability'),
      gt: Java.loadClass('com.gregtechceu.gtceu.api.GTValues'),
      directions: ['DOWN', 'UP', 'NORTH', 'SOUTH', 'WEST', 'EAST'].map(n => Java.loadClass('net.minecraft.core.Direction').valueOf(n))
    }
  return classesVisuelles
}

// Garder au plus 180 candidats pendant le scan, même si les chunks arrivent à rebours.
function retenirRepere(lignes, distance, champs) {
  function comparer(autre) {
    return distance - autre.distance || champs[0] - autre.champs[0] ||
      champs[1] - autre.champs[1] || champs[2] - autre.champs[2] ||
      (champs[4] < autre.champs[4] ? -1 : champs[4] > autre.champs[4] ? 1 : 0) ||
      (champs[5] < autre.champs[5] ? -1 : champs[5] > autre.champs[5] ? 1 : 0)
  }
  let debut = 0, fin = lignes.length
  while (debut < fin) {
    let milieu = (debut + fin) >> 1
    if (comparer(lignes[milieu]) < 0) fin = milieu
    else debut = milieu + 1
  }
  if (debut >= 180) return
  if (lignes.length === 180) lignes.pop()
  lignes.splice(debut, 0, { distance: distance, champs: champs })
}

function paquetReperes(lignes) {
  let parties = [], longueur = 2
  for (let candidat of lignes) {
    let ligne = JSON.stringify(candidat.champs)
    let taille = ligne.length + (parties.length ? 1 : 0)
    if (longueur + taille > TAILLE_PARTIE) continue
    parties.push(ligne)
    longueur += taille
  }
  return '[' + parties.join(',') + ']'
}

// ---------- Câbles GregTech : un repère par bloc ----------
// GregTech compte, bloc par bloc, les ampères de chaque transfert qui traverse le bloc et en fait la
// moyenne sur les 20 derniers ticks, comme le Portable Scanner : chaque bloc affiche sa propre charge,
// et une jonction tout ce qui la traverse. Même règle que IndicateursReseaux.gt du mod.
// Les directions suivent l'ordre de Direction : bas, haut, nord, sud, ouest, est (opposée = i ^ 1).

// Axe du câble dans le bloc : une connexion traversante d'abord, sinon la première, sinon le haut.
function axeCable(masque) {
  let choisi = -1
  for (let i = 0; i < 6; i++) {
    if ((masque & (1 << i)) === 0) continue
    if (choisi < 0 || ((masque & (1 << (i ^ 1))) !== 0 && (masque & (1 << (choisi ^ 1))) === 0)) choisi = i
  }
  return choisi < 0 ? 1 : choisi
}

function visuelsBloc(trame, bloc, info, mm, autorise, joueur) {
  if (trame == null || bloc.entity == null) return
  const p = info.p,
    be = bloc.entity,
    t = typesVisuels(),
    choix = trame.choix
  const distance = Math.pow(p[0] - Math.floor(joueur.x), 2) + Math.pow(p[1] - Math.floor(joueur.y), 2) + Math.pow(p[2] - Math.floor(joueur.z), 2)
  if (distance > 1024) return
  function ligne(option, face, texte) {
    if (choix.indexOf(option) >= 0 && texte.length <= 180)
      retenirRepere(trame.lignes, distance, [p[0], p[1], p[2], info.b, option, str(face).toLowerCase(), texte])
  }
  function tier(v) {
    for (let i = 0; i < t.gt.V.length; i++) if (Number(t.gt.V[i]) === Number(v)) return str(t.gt.VN[i])
    return '?'
  }
  if (choix.indexOf('COFFRES') >= 0 && (be instanceof t.chest || be instanceof t.barrel)) {
    // stockageLisible a déjà contrôlé les deux moitiés, leur chunk et leurs droits.
    let stockage = be
    if (be instanceof t.chest) {
      let main = be.getMainPos()
      if (info.jumeau && info.jumeau.length) {
        let autre = bloc.level.getBlock(info.jumeau[0], p[1], info.jumeau[1]).entity
        if (!(autre instanceof t.chest) || !main.equals(autre.getMainPos())) return
        if (main.equals(autre.blockPos)) stockage = autre
      }
      if (!main.equals(stockage.blockPos)) return
    }
    let wrapper = stockage.getStorageWrapper()
    let h = wrapper.getInventoryHandler(),
      n = Number(h.getSlots()),
      cases = 0
    for (let i = 0; i < n; i++) {
      if (!h.isSlotAccessible(i)) continue
      cases++
      let pile = h.getStackInSlot(i),
        limite = Number(h.getStackLimit(i, pile))
      if (h.isInfinite(i) || pile.isEmpty() || !(limite > 0 && Number(pile.count) >= limite)) return
    }
    if (cases) ligne('COFFRES', be.blockState.block.getFacing(be.blockState), '')
  } else if (mm != null && typeof mm.getRecipeLogic == 'function') {
    let face = mm.getFrontFacing(),
      multi = typeof mm.isFormed == 'function'
    if (multi && !mm.isFormed()) return
    if (
      choix.indexOf('PRODUCTION') >= 0 &&
      (mm instanceof t.generateur || (multi && mm.getRecipeType().getMaxOutputs(t.eu.CAP) > 0))
    )
      ligne('PRODUCTION', face, 'Production · Indisponible')
    if (choix.indexOf('BATTERIE') >= 0 || choix.indexOf('SORTIE') >= 0) {
      let logique = mm.getRecipeLogic(),
        raisons = logique.isWaiting()
          ? [logique.getWaitingReason()]
          : logique.isIdle()
            ? liste(logique.getFailureReasonMap().values())
            : []
      let batterie = false, sortie = false
      for (let raison of raisons)
        if (raison != null && typeof raison.contents.getKey == 'function') {
          let origine = str(raison.contents.getKey())
          for (let composant of liste(raison.siblings))
            if (typeof composant.contents.getKey == 'function') {
              let cap = str(composant.contents.getKey())
              if (origine === 'gtceu.recipe_logic.insufficient_in' && cap === 'recipe.capability.eu.name') {
                batterie = true
              }
              if (
                origine === 'gtceu.recipe_logic.insufficient_out' &&
                /^recipe\.capability\.(item|fluid)\.name$/.test(cap)
              ) {
                sortie = true
              }
            }
        }
      if (batterie) ligne('BATTERIE', face, '')
      if (sortie) ligne('SORTIE', face, '')
    }
    if (multi && choix.indexOf('ENTREE') >= 0) {
      let sommes = {}
      for (let part of liste(mm.getParts()))
        if (part instanceof t.hatch) {
          if (autorise(part.getPos()) !== true || droitMachine(joueur, part) !== true) {
            // Le type enregistré d'une dynamo pure ne contribue pas au total d'entrée.
            let typeBloc = part.getDefinition().getBlock()
            if (t.capacites.OUTPUT_ENERGY.isApplicable(typeBloc) &&
                !t.capacites.INPUT_ENERGY.isApplicable(typeBloc)) continue
            return
          }
          let e = part.energyContainer,
            v = Number(e.getInputVoltage()),
            a = Number(e.getInputAmperage())
          if (v > 0 && a > 0) sommes[v] = (sommes[v] || 0) + a
        }
      let valeurs = Object.keys(sommes)
        .sort((a, b) => a - b)
        .map(v => sommes[v] + ' A ' + tier(v))
      if (valeurs.length) ligne('ENTREE', face, 'Entrée max · ' + valeurs.join('\n'))
    }
  } else if (choix.indexOf('AE2') >= 0 && be instanceof t.bus) {
    let cable = be.getPart(null)
    if (!(cable instanceof t.cable)) return
    let node = cable.getGridNode()
    if (node == null || !node.hasGridBooted()) return
    let liens = node.getInWorldConnections()
    liste(liens.keySet()).forEach(face => {
      if (autorise(bloc.pos.relative(face)) !== true) return
      let lien = liens.get(face),
        autre = lien.getOtherSide(node),
        max = Number(node.getMaxChannels())
      if (autre.getOwner() instanceof t.cable) max = Math.min(max, Number(autre.getMaxChannels()))
      if (max > 0)
        ligne('AE2', face, Number(lien.getUsedChannels()) + '/' + (max === 2147483647 ? '∞' : max))
    })
  } else if (choix.indexOf('CABLES') >= 0 && be instanceof t.fil) {
    // Le dernier champ marque les faces connectées, où le mod ne pose pas le texte.
    let masque = Number(be.getConnections()), a = Number(be.getAverageAmperage())
    let mesure = a > 0 && a < 0.01 ? '<0,01' : str(Math.round(a * 100) / 100).replace('.', ',')
    retenirRepere(trame.lignes, distance, [p[0], p[1], p[2], info.b, 'CABLES',
      str(t.directions[axeCable(masque)]).toLowerCase(),
      mesure + '/' + Number(be.getMaxAmperage()) + ' A ' + tier(be.getMaxVoltage()), masque & 63])
  }
}

function decrireBloc(level, pos, couverture, autorise, joueur, visuels) {
  const droit = autorise(pos)
  if (droit !== true) {
    masquerBloc(pos, couverture, droit)
    return null
  }
  const bloc = level.getBlock(pos)
  const id = str(bloc.id)
  const info = { p: [Number(bloc.x), Number(bloc.y), Number(bloc.z)], b: id }
  if (IGNORES.test(id)) {
    if (visuels != null) try { visuelsBloc(visuels, bloc, info, null, autorise, joueur) }
    catch (e) { noterErreurServeur('indicateurs réseau', e) }
    return null
  }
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
  if (visuels != null) try { visuelsBloc(visuels, bloc, info, mm, autorise, joueur) }
  catch (e) { noterErreurServeur('indicateurs ' + id, e) }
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
  const ticket = presents[nom] && presents[nom].visuels
  let dim = str(level.dimension)
  let visuels = ticket ? { choix: ticket.split(':')[1].split(','), lignes: [] } : null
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
          let info = decrireBloc(level, positions[i], couverture, autorise, p, visuels)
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
  if (visuels != null) {
    data.visuels = ticket
    data.visuels_dimension = dim
    data.visuels_lignes = paquetReperes(visuels.lignes)
  }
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
    let d = event.data
    let ticket = d == null ? '' : str(typeof d.getString == 'function' ? d.getString('visuels') : d.m_128461_('visuels'))
    presence.visuels = /^[a-f0-9-]{36}:[A-Z0-9,]{2,80}$/.test(ticket) ? ticket : ''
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

// ---------- Patterns AE2 des réseaux ME proches (demandés par le mod) ----------
// Le joueur ouvre le menu de l'assistant (au plus toutes les 20 s) ou joue depuis 5 min : on relit
// les Pattern Providers (AE2, ExtendedAE) et les ME Pattern Buffers des réseaux ME dont un bloc est
// à moins de 4 chunks du joueur, leurs patterns encodés et le stock utile du réseau. Lecture seule,
// mêmes droits que les autres relevés, quelques millisecondes de serveur par tick.

const PATTERNS_RAYON_CHUNKS = 4
const PATTERNS_RESEAUX_VUS = 16    // réseaux repérés au plus ; les plus grands sont lus
const PATTERNS_RESEAUX_MAX = 4
const PATTERNS_PROVIDERS_MAX = 400
const PATTERNS_MAX = 2000
const PATTERNS_VARIANTES = 6       // objets acceptés gardés par entrée
const PATTERNS_ENTREES = 32
const PATTERNS_SORTIES = 8
const PATTERNS_CLES_MAX = 30000    // objets du stock relus au plus par réseau
const PATTERNS_STOCK_MAX = 3000
const PATTERNS_STOCK_UTILE = 64
const PATTERNS_BUDGET_MS = 4
const PATTERNS_ECART = 400         // ticks entre deux relevés d'un même joueur
const PATTERNS_PAS = 64            // blocs ou objets du stock lus entre deux contrôles du budget
const demandesPatterns = Object.create(null)  // nom du joueur -> dernière demande
const derniersPatterns = Object.create(null)  // nom du joueur -> tick du dernier relevé
let travailPatterns = null                    // un relevé à la fois

function joueurNomme(serveur, nom) {
  return liste(serveur.players).find(p => str(p.getName().getString()) === nom)
}

function texteNbt(d, cle) {
  return str(premiere('NBT', [() => d.getString(cle), () => d.m_128461_(cle)]))
}

// Pattern Provider (bloc ou part, AE2 et ExtendedAE) ou ME Pattern Buffer de GregTech.
function estConteneurPatterns(machine) {
  return machine != null && typeof machine.getTerminalPatternInventory == 'function'
    && typeof machine.getTerminalGroup == 'function'
}

function estFluide(cle) {
  return typeof cle.getFluid == 'function'
}

function entitesDuChunk(source, cx, cz) {
  let chunk = null
  if (typeof source.getChunkNow == 'function') chunk = source.getChunkNow(cx, cz)
  else if (typeof source.m_7131_ == 'function') chunk = source.m_7131_(cx, cz)
  if (chunk == null) return null
  const entites = premiere('blocs du chunk', [
    () => chunk.getBlockEntities().values(),
    () => chunk.m_62954_().values()
  ])
  return entites == null ? null : liste(entites)
}

function grilleDe(entite) {
  if (entite == null || typeof entite.getGridNode != 'function') return null
  try {
    let noeud = entite.getGridNode(null)
    return noeud == null ? null : noeud.getGrid()
  } catch (e) {
    return null
  }
}

// Deux enveloppes Rhino d'un même réseau ne sont pas forcément identiques : equals() de Java.
function indexGrille(travail, grille) {
  for (let i = 0; i < travail.grilles.length; i++) {
    if (travail.grilles[i].g.equals(grille)) return i
  }
  return -1
}

function commencerPatterns(joueur, demande, nom) {
  const level = joueur.level
  const ftb = autorisationScan(joueur, level)
  if (ftb == null) return null
  const autorise = function (pos) {
    let monde = droitMonde(joueur, level, pos)
    return monde === true ? ftb(pos) : monde
  }
  const source = premiere('source de chunks', [() => level.getChunkSource(), () => level.m_7726_()])
  if (source == null) return null
  const centre = [Math.floor(joueur.getX()), Math.floor(joueur.getY()), Math.floor(joueur.getZ())]
  const cx = Math.floor(centre[0] / 16), cz = Math.floor(centre[2] / 16)
  // Les chunks du plus proche au plus loin : les réseaux proches sont repérés d'abord.
  const chunks = []
  for (let r = 0; r <= PATTERNS_RAYON_CHUNKS; r++) {
    for (let dx = -r; dx <= r; dx++) {
      for (let dz = -r; dz <= r; dz++) {
        if (Math.max(Math.abs(dx), Math.abs(dz)) === r) chunks.push([cx + dx, cz + dz])
      }
    }
  }
  return {
    nom: nom, n: demande.n, joueur: joueur, dimension: str(level.dimension), autorise: autorise,
    source: source, centre: centre, etape: 'chunks', chunks: chunks, chunk: 0, entites: null,
    entite: 0, grilles: [], grille: 0, classes: null, classe: 0, candidats: [], candidat: 0,
    providers: [], patterns: [], signatures: Object.create(null), utilises: Object.create(null),
    fluides: Object.create(null), masques: 0, tronque: false, stockPartiel: false
  }
}

function etapeChunks(travail) {
  if (travail.entites == null) {
    if (travail.chunk >= travail.chunks.length || travail.grilles.length >= PATTERNS_RESEAUX_VUS) {
      travail.grilles.sort(function (a, b) { return b.taille - a.taille })
      travail.grilles = travail.grilles.slice(0, PATTERNS_RESEAUX_MAX)
      travail.etape = 'classes'
      return
    }
    let c = travail.chunks[travail.chunk++]
    travail.entites = entitesDuChunk(travail.source, c[0], c[1]) || []
    travail.entite = 0
    return
  }
  let fin = Math.min(travail.entites.length, travail.entite + PATTERNS_PAS)
  while (travail.entite < fin && travail.grilles.length < PATTERNS_RESEAUX_VUS) {
    let grille = grilleDe(travail.entites[travail.entite++])
    if (grille != null && indexGrille(travail, grille) < 0) {
      travail.grilles.push({ g: grille, taille: Number(grille.size()), providers: 0, compteur: null })
    }
  }
  if (travail.entite >= travail.entites.length || travail.grilles.length >= PATTERNS_RESEAUX_VUS) {
    travail.entites = null
  }
}

function etapeClasses(travail) {
  if (travail.grille >= travail.grilles.length) {
    travail.etape = 'providers'
    return
  }
  let grille = travail.grilles[travail.grille]
  if (travail.classes == null) {
    travail.classes = liste(grille.g.getMachineClasses())
    travail.classe = 0
    let service = grille.g.getStorageService()
    grille.compteur = service == null ? null : service.getCachedInventory()
    return
  }
  if (travail.classe >= travail.classes.length) {
    travail.classes = null
    travail.grille++
    return
  }
  let machines = liste(grille.g.getMachines(travail.classes[travail.classe++]))
  if (machines.length === 0 || !estConteneurPatterns(machines[0])) return
  for (let i = 0; i < machines.length; i++) {
    if (travail.candidats.length >= PATTERNS_PROVIDERS_MAX) {
      travail.tronque = true
      return
    }
    travail.candidats.push([machines[i], travail.grille])
  }
}

function positionEntite(entite) {
  return premiere('position du provider', [() => entite.getBlockPos(), () => entite.m_58899_()])
}

function niveauEntite(entite) {
  return premiere('monde du provider', [() => entite.getLevel(), () => entite.m_58904_()])
}

function lieuProvider(provider) {
  let pos = null, level = null, gt = false
  if (typeof provider.getLogic == 'function' && typeof provider.getBlockEntity == 'function') {
    let entite = provider.getBlockEntity()
    if (entite != null) {
      pos = positionEntite(entite)
      level = niveauEntite(entite)
    }
  } else if (typeof provider.getPos == 'function' && typeof provider.getLevel == 'function') {
    pos = provider.getPos()
    level = provider.getLevel()
    gt = true
  }
  if (pos == null || level == null) return null
  return { pos: pos, p: coordonnees(pos), dimension: str(level.dimension), level: level, gt: gt }
}

function patternsDuProvider(provider) {
  if (typeof provider.getAvailablePatterns == 'function') return liste(provider.getAvailablePatterns())
  if (typeof provider.getLogic == 'function') {
    let logique = provider.getLogic()
    if (logique != null) return liste(logique.getAvailablePatterns())
  }
  return []
}

function decrireProviderServeur(provider, lieu, g, nombre) {
  const e = { p: lieu.p, g: g, n: nombre }
  if (typeof provider.getTerminalIcon == 'function') {
    let icone = provider.getTerminalIcon()
    if (icone != null) e.b = str(icone.getId())
    e.prio = Number(provider.getPriority())
  }
  if (e.b == null) e.b = str(lieu.level.getBlock(lieu.pos).id)
  let groupe = provider.getTerminalGroup()
  if (groupe != null) {
    let symbole = groupe.icon()
    if (symbole != null) e.m = str(symbole.getId())
    let nom = groupe.name()
    if (nom != null) e.nom = str(nom.getString())
  }
  return e
}

// Une entrée : objets acceptés (6 au plus), quantité par craft (mB pour un fluide), stock ME
// de tous les objets acceptés.
function entreePattern(travail, grille, entree) {
  const possibles = entree.getPossibleInputs()
  if (possibles == null || possibles.length === 0 || possibles[0] == null) return null
  const variantes = []
  const vues = Object.create(null)
  let enStock = 0
  for (let v = 0; v < possibles.length; v++) {
    let cle = possibles[v] == null ? null : possibles[v].what()
    if (cle == null) continue
    let id = str(cle.getId())
    if (vues[id]) continue
    vues[id] = true
    if (grille.compteur != null) enStock += Number(grille.compteur.get(cle))
    if (variantes.length >= PATTERNS_VARIANTES) continue
    variantes.push(id)
    travail.utilises[id] = true
    if (estFluide(cle)) travail.fluides[id] = true
  }
  if (variantes.length === 0) return null
  return [variantes, Number(possibles[0].amount()) * Number(entree.getMultiplier()), enStock]
}

// Un pattern identique dans plusieurs providers n'est gardé qu'une fois, avec ses providers.
function ajouterPattern(travail, details, g, index) {
  const grille = travail.grilles[g]
  const p = {}
  const definition = details.getDefinition()
  const type = definition == null ? '' : str(definition.getId())
  if (type !== '') p.d = type
  if (definition != null) {
    let tag = definition.getTag()
    if (tag != null && contientCle(tag, 'recipe')) p.r = texteNbt(tag, 'recipe')
  }
  const entrees = details.getInputs()
  const lignes = []
  let signature = type + '|' + (p.r || '') + '|'
  for (let k = 0; k < entrees.length && lignes.length < PATTERNS_ENTREES; k++) {
    let ligne = entreePattern(travail, grille, entrees[k])
    if (ligne == null) continue
    lignes.push(ligne)
    signature += ligne[0].join(',') + 'x' + ligne[1] + ';'
  }
  const sorties = details.getOutputs()
  const produits = []
  for (let k = 0; k < sorties.length && produits.length < PATTERNS_SORTIES; k++) {
    let cle = sorties[k] == null ? null : sorties[k].what()
    if (cle == null) continue
    let id = str(cle.getId())
    produits.push([id, Number(sorties[k].amount())])
    travail.utilises[id] = true
    if (estFluide(cle)) travail.fluides[id] = true
  }
  if (produits.length === 0) return
  p.i = lignes
  p.o = produits
  signature += '=>' + JSON.stringify(produits)
  let deja = travail.signatures[signature]
  if (deja == null) {
    if (travail.patterns.length >= PATTERNS_MAX) {
      travail.tronque = true
      return
    }
    deja = travail.patterns.length
    travail.signatures[signature] = deja
    p.pv = []
    travail.patterns.push(p)
  }
  const pv = travail.patterns[deja].pv
  if (pv.length < 16 && pv.indexOf(index) < 0) pv.push(index)
}

function ajouterPatterns(travail, details, g, index) {
  for (let i = 0; i < details.length; i++) {
    try {
      if (details[i] != null) ajouterPattern(travail, details[i], g, index)
    } catch (e) {
      noterErreurServeur('pattern', e)
    }
  }
}

// Un provider par pas : un provider d'une autre dimension ou sans droit reste masqué.
function etapeProvider(travail) {
  if (travail.candidat >= travail.candidats.length) {
    travail.etape = 'stock'
    travail.grille = 0
    return
  }
  let candidat = travail.candidats[travail.candidat++]
  let provider = candidat[0], g = candidat[1]
  try {
    let lieu = lieuProvider(provider)
    if (lieu == null || lieu.dimension !== travail.dimension || travail.autorise(lieu.pos) !== true
        || lieu.gt && droitMachine(travail.joueur, provider) !== true) {
      travail.masques++
      return
    }
    let details = patternsDuProvider(provider)
    let index = travail.providers.length
    travail.providers.push(decrireProviderServeur(provider, lieu, g, details.length))
    travail.grilles[g].providers++
    ajouterPatterns(travail, details, g, index)
  } catch (e) {
    noterErreurServeur('provider', e)
  }
}

// Stock du réseau par identifiant, toutes données NBT confondues : la liste des objets est copiée
// en une fois, leurs quantités sont lues par paquets.
function etapeStock(travail) {
  if (travail.grille >= travail.grilles.length) {
    travail.etape = 'fin'
    return
  }
  let grille = travail.grilles[travail.grille]
  if (grille.total == null) {
    grille.total = Object.create(null)
    grille.cles = grille.compteur == null ? null : new ArrayList(grille.compteur.keySet())
    grille.nbCles = grille.cles == null ? 0 : Number(grille.cles.size())
    if (grille.nbCles > PATTERNS_CLES_MAX) {
      grille.nbCles = PATTERNS_CLES_MAX
      travail.stockPartiel = true
    }
    grille.cle = 0
    return
  }
  let fin = Math.min(grille.nbCles, grille.cle + PATTERNS_PAS)
  while (grille.cle < fin) {
    let cle = grille.cles.get(grille.cle++)
    let n = Number(grille.compteur.get(cle))
    if (!(n > 0)) continue
    let id = str(cle.getId())
    grille.total[id] = (grille.total[id] || 0) + n
  }
  if (grille.cle >= grille.nbCles) {
    grille.cles = null
    travail.grille++
  }
}

// Les objets des patterns d'abord, puis les plus gros stocks (64 et plus).
function stockUtileServeur(grille, utilises, grosStocks) {
  const resultat = {}
  const total = grille.total || {}
  const ids = Object.keys(utilises)
  let nombre = 0
  for (let i = 0; i < ids.length && nombre < PATTERNS_STOCK_MAX; i++) {
    let n = total[ids[i]]
    if (n > 0) {
      resultat[ids[i]] = n
      nombre++
    }
  }
  if (!grosStocks) return resultat
  const gros = []
  const tous = Object.keys(total)
  for (let i = 0; i < tous.length; i++) {
    if (total[tous[i]] >= PATTERNS_STOCK_UTILE && !utilises[tous[i]]) gros.push(tous[i])
  }
  gros.sort(function (a, b) { return total[b] - total[a] })
  for (let i = 0; i < gros.length && nombre < PATTERNS_STOCK_MAX; i++) {
    resultat[gros[i]] = total[gros[i]]
    nombre++
  }
  return resultat
}

function reseauxPatterns(travail, grosStocks) {
  const reseaux = []
  for (let i = 0; i < travail.grilles.length; i++) {
    let grille = travail.grilles[i]
    reseaux.push({
      noeuds: grille.taille, providers: grille.providers,
      stock: stockUtileServeur(grille, travail.utilises, grosStocks)
    })
  }
  return reseaux
}

function envoyerPatterns(joueur, travail) {
  let patterns = travail.patterns
  let grosStocks = true
  let json = ''
  for (let essai = 0; essai < 8; essai++) {
    json = JSON.stringify({
      v: 1, n: travail.n, t: Date.now(), dimension: travail.dimension, joueur: travail.centre,
      reseaux: reseauxPatterns(travail, grosStocks), providers: travail.providers,
      patterns: patterns, fluides: Object.keys(travail.fluides), masques: travail.masques,
      tronque: travail.tronque, stock_partiel: travail.stockPartiel, erreurs: erreursServeur
    })
    if (dansLimite(json)) break
    if (grosStocks) {
      grosStocks = false
    } else {
      patterns = patterns.slice(0, Math.floor(patterns.length / 2))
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
  joueur.sendData('assistant_ia_patterns', data)
}

NetworkEvents.dataReceived('assistant_ia_patterns', function (event) {
  essayerServeur('demande de patterns', function () {
    const d = event.data
    const nom = str(event.player.getName().getString())
    demandesPatterns[nom] = { n: entierDe(d, 'n'), dimension: texteNbt(d, 'dimension') }
  })
})

function avancerPatterns(travail) {
  if (travail.etape === 'chunks') etapeChunks(travail)
  else if (travail.etape === 'classes') etapeClasses(travail)
  else if (travail.etape === 'providers') etapeProvider(travail)
  else if (travail.etape === 'stock') etapeStock(travail)
}

function tickPatterns(serveur) {
  if (travailPatterns == null) {
    let noms = Object.keys(demandesPatterns)
    let nom = null
    for (let i = 0; i < noms.length; i++) {
      if (ticksServeur - (derniersPatterns[noms[i]] || -PATTERNS_ECART) >= PATTERNS_ECART) {
        nom = noms[i]
        break
      }
    }
    if (nom == null) return
    let demande = demandesPatterns[nom]
    delete demandesPatterns[nom]
    derniersPatterns[nom] = ticksServeur
    let joueur = joueurNomme(serveur, nom)
    if (joueur == null || str(joueur.level.dimension) !== demande.dimension) return
    travailPatterns = commencerPatterns(joueur, demande, nom)
    if (travailPatterns == null) return
  }
  const travail = travailPatterns
  const joueur = joueurNomme(serveur, travail.nom)
  if (joueur == null || str(joueur.level.dimension) !== travail.dimension) {
    travailPatterns = null
    return
  }
  const debut = Date.now()
  while (travail.etape !== 'fin') {
    if (Date.now() - debut >= PATTERNS_BUDGET_MS) return
    try {
      avancerPatterns(travail)
    } catch (e) {
      noterErreurServeur('patterns', e)
      travailPatterns = null
      return
    }
  }
  travailPatterns = null
  // Sans réseau ME autour du joueur, rien n'est envoyé : l'assistant garde le relevé précédent.
  if (travail.grilles.length > 0) envoyerPatterns(joueur, travail)
}

ServerEvents.tick(function (event) {
  essayerServeur('patterns', function () { tickPatterns(event.server) })
})
