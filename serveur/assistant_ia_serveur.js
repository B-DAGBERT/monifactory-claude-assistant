// Assistant Monifactory, côté serveur : trois relevés pour les joueurs qui ont l'assistant, répartis sur
// les ticks du serveur.
// - Autour de chaque joueur (canal assistant_ia_monde) : coffres, machines GregTech, boilers, multiblocs
//   et repères visuels.
// - Base complète, à la demande du mod (canal assistant_ia_base) : chunks revendiqués par l'équipe FTB
//   du joueur, chaque machine GregTech (recette, tier, hatchs, bobines, sorties, covers), pipes,
//   câbles, blocs AE2 et autres blocs.
// - Patterns AE2 des réseaux ME proches, à la demande du mod (canal assistant_ia_patterns).
// LECTURE SEULE : ce script ne modifie rien dans le monde.
// Fichier unique dans kubejs/server_scripts/assistant_ia/ sur le serveur.
//
// Pièges de ce Rhino (KubeJS 6), comme dans le script client :
// - les listes internes de Java refusent les appels : liste() les copie dans une ArrayList ;
// - un tableau Java n'a ni iterator ni autre membre : le lire par indice ;
// - pas de let/const dans un bloc à l'intérieur d'une fonction fléchée : utiliser des fonctions normales ;
// - pas de const dans un bloc d'une fonction qui contient une fermeture ou un try/catch : let ;
// - les méthodes d'une chaîne Java masquent celles de JavaScript : str() la convertit.

const VERSION_SERVEUR = 21
const RAYON_CHUNKS = 2            // 5 x 5 chunks autour du joueur (80 blocs de côté)
const INTERVALLE = 60             // intervalle minimal par joueur, en ticks
const PRESENCE_MAX = 600         // ticks sans signe de vie du client
const TAILLE_PARTIE = 20000       // 3 octets max par unité UTF-16 dans une chaîne NBT
const TAILLE_MAX = 600000         // plafond en octets pour le contenu UTF modifié du relevé
const CASES_MAX = 200             // cases lues au plus par inventaire
const IGNORES = /pipe|cable|wire(?!mill(?:_|$))|conduit|(?:^|[:_])frame(?:_|$)|_sign|banner|bed$|skull|head$/

// Ces capacités exposent un stock personnel ou le stock d'autres blocs à distance.
const STOCKS_LIES = /^(?:lootr:|enderchests:|minecraft:ender_chest$|sophisticatedstorage:(?:controller|.*storage_connector|storage_(?:io|input|output|link))$|functionalstorage:(?:framed_)?(?:storage_controller|controller_extension|ender_drawer)$)/
const COFFRES_DOUBLES = /^(?:minecraft:(?:trapped_)?chest|sophisticatedstorage:(?:.*_)?chest)$/
const ArrayList = Java.loadClass('java.util.ArrayList')
let ticksServeur = 0
let prochainEnvoi = 0
const presents = Object.create(null) // nom du joueur -> dernier signal et échéance de scan
let erreursServeur = []
const erreursJournal = []
let ftbChunks = null
let proprietaireGregTech = null

// Continuité locale, limitée à une connexion et à une dimension. Aucun identifiant de compte,
// de stockage ou de lien AE2. Une seule clé faible par preuve, jamais de référence au monde.
// Deux enveloppes Rhino peuvent désigner le même objet. Une égalité de valeur ne suffit pas.
const SUIVI_JOUEURS_MAX = 8
const SUIVI_MACHINES_MAX = 4096
const suivis = Object.create(null)
let typesSuivi = null
let numeroSuivi = Math.floor(Math.random() * 8000000000000000)

function memeObjet(preuve, objet) {
  if (preuve == null || objet == null) return false
  let cles = new ArrayList(preuve.reference.keySet())
  if (cles.size() != 1) return false
  let identite = new typesSuivi.Identite(typesSuivi.Collections.singletonMap(objet, true))
  return identite.containsKey(cles.get(0)) == true
}

function preuveObjet(objet) {
  if (objet == null || !Number.isSafeInteger(numeroSuivi + 1)) return null
  let reference = new typesSuivi.Faible(typesSuivi.Collections.singletonMap(objet, true))
  return { reference: reference, numero: ++numeroSuivi }
}

function suiviJoueur(joueur, nom, dimension) {
  try {
    if (typesSuivi == null) {
      typesSuivi = false
      typesSuivi = { Collections: Java.loadClass('java.util.Collections'),
        Faible: Java.loadClass('java.util.WeakHashMap'),
        Identite: Java.loadClass('java.util.IdentityHashMap') }
    }
    if (!typesSuivi) return null
    let suivi = suivis[nom]
    if (suivi == null || suivi.dimension !== dimension || !memeObjet(suivi.joueur, joueur)) {
      delete suivis[nom]
      if (Object.keys(suivis).length >= SUIVI_JOUEURS_MAX) return null
      suivi = { joueur: preuveObjet(joueur), dimension: dimension, grilles: [],
        machines: Object.create(null), nombre: 0 }
      if (suivi.joueur == null) return null
      suivis[nom] = suivi
    }
    suivi.tick = ticksServeur
    return suivi
  } catch (e) {
    if (typesSuivi) noterErreurServeur('continuité de connexion', e)
    delete suivis[nom]
    return null
  }
}

function suivreMachine(suivi, p, mm, ligne) {
  if (suivi == null) return
  let cle = p.join(',')
  let preuve = suivi.machines[cle]
  try {
    if (mm == null) {
      if (preuve != null) {
        delete suivi.machines[cle]
        suivi.nombre--
      }
      return
    }
    if (!memeObjet(preuve, mm)) {
      if (preuve == null && suivi.nombre >= SUIVI_MACHINES_MAX) return
      let nouvelle = preuveObjet(mm)
      if (nouvelle == null) return
      if (preuve == null) suivi.nombre++
      preuve = nouvelle
      suivi.machines[cle] = preuve
    }
    ligne.machine_epoch = preuve.numero
  } catch (e) {
    noterErreurServeur('continuité de machine', e)
    if (preuve != null) suivreMachine(suivi, p, null, null)
  }
}

// GTCEu remet cette durée à zéro en sortant de WORKING. Ce n'est pas un compteur de produits.
function dureeContinue(logique, m) {
  try {
    if (typeof logique.getTotalContinuousRunningTime != 'function') return
    let n = logique.getTotalContinuousRunningTime()
    if (n != null && Number.isSafeInteger(Number(n)) && Number(n) >= 0) m.active_ticks = Number(n)
  } catch (e) { /* API facultative */ }
}

function noterErreurServeur(etape, e, detail) {
  // Les exceptions Java restent dans le journal de l'administrateur. Une trame ne publie
  // que l'étape en cause, jamais l'exception, l'objet, sa position ou l'erreur d'un autre joueur.
  if (erreursServeur.indexOf(etape) < 0) {
    erreursServeur.push(etape)
    if (erreursServeur.length > 8) erreursServeur.shift()
  }
  if (erreursJournal.indexOf(etape) < 0) {
    erreursJournal.push(etape)
    if (erreursJournal.length > 32) erreursJournal.shift()
    console.error('Assistant IA serveur, ' + (etape + (detail ? ' ' + detail : '') + ' : ' + e).slice(0, 256))
  }
}

// Le scan, la base et ME s'entrelacent sur le fil serveur. Chaque tâche garde sa propre liste.
function releveServeur(travail, nom, tache) {
  const precedentes = erreursServeur
  erreursServeur = travail == null ? [] : travail.erreurs
  try { essayerServeur(nom, tache) } finally { erreursServeur = precedentes }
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
    let code = texte.codePointAt(i) // charCodeAt rend un Character Java dans ce Rhino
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

// Les raisons translatables GT portent la capacité dans un composant frère. Le texte localisé
// seul ne permet pas de trancher entre manque d'alimentation et attente d'une sortie libre.
function cleTraduction(composant) {
  if (composant == null) return ''
  let contenu = typeof composant.getContents == 'function' ? composant.getContents()
    : typeof composant.m_214077_ == 'function' ? composant.m_214077_() : composant.contents
  if (contenu == null) return ''
  return str(typeof contenu.getKey == 'function' ? contenu.getKey()
    : typeof contenu.m_237508_ == 'function' ? contenu.m_237508_() : null)
}

function motifNatif(raison, m) {
  try {
    let cle = cleTraduction(raison)
    if (!/^gtceu\.[a-z0-9._-]{1,112}$/.test(cle)) return
    m.reason_key = cle
    let freres = typeof raison.getSiblings == 'function' ? raison.getSiblings()
      : typeof raison.m_7532_ == 'function' ? raison.m_7532_() : raison.siblings
    if (freres == null || typeof freres.size == 'function' && Number(freres.size()) > 8) return
    let elements = liste(freres)
    for (let i = 0; i < elements.length; i++) {
      let cap = cleTraduction(elements[i])
      if (!/^recipe\.capability\.[a-z0-9_]{1,48}\.name$/.test(cap)) continue
      if (m.reason_capability != null && m.reason_capability !== cap) {
        delete m.reason_capability
        return
      }
      m.reason_capability = cap
    }
  } catch (e) { /* API facultative, la chaîne native reste disponible. */ }
}

function motifsMachine(logique, m, limite) {
  const raison = logique.getWaitingReason()
  if (raison != null) {
    let texte = str(raison.getString()).slice(0, limite)
    if (texte !== '') m.r = texte
    if (m.s === 'WAITING') motifNatif(raison, m)
  }
  if (m.s !== 'IDLE' || typeof logique.getFailureReasons != 'function') return
  let echecs = logique.getFailureReasons()
  if (echecs == null) return
  // Les échecs de recettes candidates ne sont ni une demande de travail ni une recette active.
  if (typeof echecs.size == 'function' && Number(echecs.size()) > 64) {
    m.idle_partial = true
    return
  }
  let lignes = liste(echecs)
  let motifs = []
  for (let i = 0; i < lignes.length; i++) {
    if (motifs.length >= 6) {
      m.idle_partial = true
      break
    }
    let raisonCourte = {}
    motifNatif(lignes[i], raisonCourte)
    if (raisonCourte.reason_key) motifs.push(raisonCourte)
    else m.idle_partial = true
  }
  if (motifs.length) m.idle_reasons = motifs
}

// État d'une machine GregTech : recette en cours, attente (et pourquoi), boiler, multibloc formé
function etatMachine(mm) {
  const m = {}
  if (typeof mm.getRecipeLogic == 'function') {
    let rl = mm.getRecipeLogic()
    m.s = str(rl.getStatus())
    m.pr = Number(rl.getProgress())
    m.du = Number(rl.getDuration())
    dureeContinue(rl, m)
    essayerServeur('motifs de machine', function () { motifsMachine(rl, m, 256) })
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
      controleur: Java.loadClass('appeng.blockentity.networking.ControllerBlockEntity'),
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

// Même calcul que IndicateursReseaux.libresAe. Le cache ne vit que le temps de ce relevé.
// La marge commune à plusieurs branches est le minimum sur le trajet choisi par AE2.
function canauxLibres(trame, node, pos, autorise, t) {
  let service = node.getGrid().getPathingService()
  let etat = str(service.getControllerState().name())
  if (etat === 'NO_CONTROLLER') {
    if (service.getAdHocNetworkError() != null) return 0
    let plafond = Math.min(Number(node.getMaxChannels()), Number(service.getChannelMode().getAdHocNetworkChannels()))
    return Math.max(0, plafond - Number(node.getUsedChannels()))
  }
  if (etat !== 'CONTROLLER_ONLINE') return -1
  if (Number(node.getMaxChannels()) === 2147483647) return 2147483647
  if (trame.canaux == null) trame.canaux = Object.create(null)
  let chemin = [], libres = -1
  while (chemin.length < 512) {
    let cle = coordonnees(pos).join(',')
    if (trame.canaux[cle] != null) {
      libres = trame.canaux[cle]
      break
    }
    trame.canaux[cle] = -1
    chemin.push({cle: cle, node: node})
    let lien = node.getControllerRoute()
    if (lien == null) break
    let direction = lien.getDirection(node)
    if (direction == null) break
    pos = pos.relative(direction)
    if (autorise(pos) !== true) break
    let amont = lien.getControllerRoute()
    if (amont == null || amont.equals(node)) break
    if (amont.getOwner() instanceof t.controleur) {
      libres = 2147483647
      break
    }
    node = amont
  }
  for (let i = chemin.length - 1; i >= 0 && libres >= 0; i--) {
    let segment = chemin[i].node
    libres = Math.min(libres, Math.max(0, Number(segment.getMaxChannels()) - Number(segment.getUsedChannels())))
    trame.canaux[chemin[i].cle] = libres
  }
  return libres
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
    if (liens.size() === 0) return
    let local = Number(node.getMaxChannels())
    let libres = canauxLibres(trame, node, bloc.pos, autorise, t)
    liste(liens.keySet()).forEach(function (face) {
      if (autorise(bloc.pos.relative(face)) !== true) return
      let autre = liens.get(face).getOtherSide(node), max = local, reste = libres
      if (autre.getOwner() instanceof t.cable) {
        max = Math.min(local, Number(autre.getMaxChannels()))
        if (max < local) reste = Math.min(reste, Math.max(0, max - Number(autre.getUsedChannels())))
      }
      if (max > 0) ligne('AE2', face, reste < 0 ? '?' : max === 2147483647 ? '+∞' : '+' + reste + '/' + max)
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

function decrireBloc(level, pos, couverture, autorise, joueur, visuels, suivi) {
  const droit = autorise(pos)
  if (droit !== true) {
    if (suivi != null) suivreMachine(suivi, coordonnees(pos), null, null)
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
    noterErreurServeur('identité GregTech', e, id)
    return null
  }
  if (mm != null) {
    let acces = droitMachine(joueur, mm)
    if (acces !== true) {
      suivreMachine(suivi, info.p, null, null)
      masquerBloc(pos, couverture, acces)
      return null
    }
    try {
      info.m = etatMachine(mm)
      suivreMachine(suivi, info.p, mm, info.m)
    } catch (e) {
      couverture.complet = false
      noterErreurServeur('machine', e, id)
    }
  }
  if (visuels != null) try { visuelsBloc(visuels, bloc, info, mm, autorise, joueur) }
  catch (e) { noterErreurServeur('indicateurs', e, id) }
  try {
    let objets = lireInventaireBloc(bloc, couverture)
    if (objets != null) info.o = objets // Un inventaire vide est une observation positive.
  } catch (e) {
    couverture.complet = false
    noterErreurServeur('inventaire', e, id)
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
  let suivi = suiviJoueur(p, nom, dim)
  if (ftb == null) delete suivis[nom]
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
          let info = decrireBloc(level, positions[i], couverture, autorise, p, visuels, suivi)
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
  if (ticksServeur % 200 === 0) {
    Object.keys(suivis).forEach(function (nom) {
      if (ticksServeur - suivis[nom].tick > 7200) delete suivis[nom]
    })
  }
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

  releveServeur(null, 'scan', function () {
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

// ---------- Relevé complet de la base (demandé par le mod) ----------
// Le mod demande ce relevé à l'ouverture du menu de l'assistant et régulièrement en jeu. La base : les
// chunks revendiqués par l'équipe FTB du joueur dans sa dimension, plus les 5 x 5 chunks autour de lui
// (13 x 13 sans FTB Chunks lisible), 1024 au plus, les plus proches d'abord. Chaque entité de bloc
// lisible y est décrite : machine GregTech (dernière recette, tier, hatchs, bobines, sorties, covers,
// énergie, tampons), pipe ou câble (matériau et faces reliées), bloc AE2, autre bloc. Lecture seule,
// mêmes droits que le relevé autour du joueur. Un relevé à la fois, 4 ms de serveur par tick, puis une
// page de 30 morceaux envoyée par tick.

const BASE_ECART = 600             // ticks entre deux relevés d'un même joueur
const BASE_BUDGET_MS = 4           // temps de serveur par tick
const BASE_DUREE_MAX = 60000       // temps réel pour tout le relevé, en ms
const BASE_CHUNKS_MAX = 1024
const BASE_RAYON_CLAIMS = 2        // 5 x 5 chunks autour du joueur, en plus des claims
const BASE_RAYON_SEUL = 6          // 13 x 13 chunks sans FTB Chunks
const BASE_MACHINES_MAX = 4000
const BASE_TUYAUX_MAX = 30000
const BASE_ME_MAX = 3000
const BASE_AUTRES_MAX = 5000
const BASE_PARTIES_PAGE = 30       // morceaux de TAILLE_PARTIE caractères par paquet
const BASE_PAGES_MAX = 8
const BASE_RANGS = 4096            // distances rangées une à une ; au-delà, ensemble
const BASE_PIECES_MAX = 64
const BASE_CONTROLEURS_MAX = 4
const BASE_OBJETS_MAX = 9
const BASE_CONTENUS_MAX = 32       // entrées ou sorties d'une recette gardées par sorte
const BASE_RAISON_MAX = 160
const BASE_LOT = 64                // éléments ajoutés d'un coup au texte du relevé
const FACES = ['down', 'up', 'north', 'south', 'west', 'east']
// Blocs d'AE2 et de ses addons. Un câble AE2 sans part n'est pas envoyé.
const ESPACES_AE2 = /^(?:ae2[a-z0-9_]*|expatternprovider|megacells|merequester|mae2|fulleng|appflux|advanced_ae):/
// Clés d'état d'une machine, retirées d'abord quand le relevé dépasse les pages permises.
const CLES_ETAT = ['ei', 'eo', 'fi', 'fo', 'o', 'fl', 'en', 'pr', 'du', 'r',
  'reason_key', 'reason_capability', 'idle_reasons', 'idle_partial',
  'in_per_sec', 'out_per_sec', 'bank', 'clean', 'maintenance', 'active_ticks']
let directionsJava = null
let CapacitesForge = null
let registreFluides = null
let registreObjets = null
let classesBase = null
const demandesBase = Object.create(null)   // nom du joueur -> dernière demande
const derniersBase = Object.create(null)   // nom du joueur -> tick du dernier relevé commencé
let travailBase = null                     // un relevé à la fois
let relevesBase = 0                        // numéro du dernier relevé commencé
// Chunks qu'un relevé a dû laisser faute de temps, par joueur : le suivant les lit d'abord, pour qu'une
// très grande base soit relue en entier au fil des relevés (le mod garde l'ancien état entre-temps).
const retardsBase = Object.create(null)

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

// Lire une copie du filtre. getFilter() sur la cover elle-même peut déclencher son chargement
// et ses callbacks. Ne jamais rendre le NBT ou interpréter une expression de filtre.
function regleSimple(c, pile) {
  if (pile == null || pile.isEmpty() || typeof pile.copy != 'function') return
  const id = str(pile.id)
  let filtre, fluide = id === 'gtceu:fluid_filter'
  if (fluide) filtre = classesDeBase().filtreFluide.loadFilter(pile.copy())
  else if (id === 'gtceu:item_filter') filtre = classesDeBase().filtreObjet.loadFilter(pile.copy())
  else return
  if (filtre == null || typeof filtre.getMatches != 'function') return
  const exemples = filtre.getMatches()
  if (exemples == null || exemples.length > 64) return
  const ids = []
  for (let i = 0; i < exemples.length; i++) {
    let objet = exemples[i]
    if (objet == null || objet.isEmpty()) continue
    ids.push(fluide ? idFluide(objet) : str(objet.id))
  }
  c.rule = { kind: fluide ? 'fluid' : 'item', ids: ids,
    blacklist: filtre.isBlackList() == true, ignore_nbt: filtre.isIgnoreNbt() == true }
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
    if (typeof cover.getFilterMode == 'function') {
      c.filter_mode = str(cover.getFilterMode())
      if (typeof cover.getAllowFlow == 'function') c.allow_flow = str(cover.getAllowFlow())
      c.filtre = c.i || '?'
      try { regleSimple(c, cover.getAttachItem()) } catch (e) { /* Règle inconnue. */ }
    } else if (typeof cover.getFilterHandler == 'function') {
      try {
        let filtre = cover.getFilterHandler().getFilterItem()
        if (filtre != null && !filtre.isEmpty()) {
          c.filtre = str(filtre.id)
          regleSimple(c, filtre)
        }
      } catch (e) { if (!c.filtre) c.filtre = '?' }
    }
    out.push(c)
  }
  return out.length > 0 ? out : null
}

// Un conteneur de covers sans cover est passé sans lire ses six faces.
function aDesCovers(conteneur) {
  if (conteneur == null) return false
  return typeof conteneur.hasAnyCover == 'function' ? conteneur.hasAnyCover() == true : true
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

// Id d'un objet (Item, ou ItemLike comme l'objet d'une part AE2).
function idObjet(objet) {
  if (registreObjets == null) {
    registreObjets = Java.loadClass('net.minecraftforge.registries.ForgeRegistries').ITEMS
  }
  let item = objet
  if (typeof objet.asItem == 'function') item = objet.asItem()
  else if (typeof objet.m_5456_ == 'function') item = objet.m_5456_()
  return str(registreObjets.getKey(item))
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

// Une référence depuis un Controller ne donne aucun droit sur sa pièce, ni l'inverse.
// En cas de doute, omettre l'ensemble et les mesures agrégées qui en dépendent.
function positionsMachines(travail, machines, max) {
  if (machines.length > max) return null
  const out = []
  for (let i = 0; i < machines.length; i++) {
    try {
      let part = machines[i]
      if (typeof part.getPos != 'function') part = part.self()
      let pos = part.getPos()
      let p = coordonnees(pos)
      if (!chunkCharge(travail.source, [Math.floor(p[0] / 16), Math.floor(p[2] / 16)])
        || travail.autorise(pos) !== true || droitMachine(travail.joueur, part) !== true) return null
      out.push(p)
    } catch (e) {
      noterErreurServeur('position de pièce', e)
      return null
    }
  }
  return out
}

function entierDe(d, cle) {
  return Number(premiere('demande', [() => d.getInt(cle), () => d.m_128451_(cle)]))
}

function contientCle(d, cle) {
  return (typeof d.contains == 'function' ? d.contains(cle) : d.m_128441_(cle)) == true
}

// Classes de GregTech et d'AE2, chargées une fois ; une classe absente reste null.
function classesDeBase() {
  if (classesBase == null) {
    let noms = {
      aide: 'com.gregtechceu.gtceu.api.recipe.RecipeHelper',
      objets: 'com.gregtechceu.gtceu.api.capability.recipe.ItemRecipeCapability',
      fluides: 'com.gregtechceu.gtceu.api.capability.recipe.FluidRecipeCapability',
      circuit: 'com.gregtechceu.gtceu.common.item.IntCircuitBehaviour',
      energie: 'com.gregtechceu.gtceu.api.capability.GTCapabilityHelper',
      compteur: 'com.gregtechceu.gtceu.api.machine.trait.NotifiableEnergyContainer',
      filtreObjet: 'com.gregtechceu.gtceu.api.cover.filter.ItemFilter',
      filtreFluide: 'com.gregtechceu.gtceu.api.cover.filter.FluidFilter',
      bus: 'appeng.blockentity.networking.CableBusBlockEntity',
      cable: 'appeng.parts.networking.CablePart'
    }
    let classes = {}
    Object.keys(noms).forEach(function (cle) {
      try {
        classes[cle] = Java.loadClass(noms[cle])
      } catch (e) {
        classes[cle] = null
        noterErreurServeur('classe', e, noms[cle])
      }
    })
    classesBase = classes
  }
  return classesBase
}

// Identifiant d'une dimension (ResourceKey) : minecraft:overworld.
function idDimension(cle) {
  let lieu = null
  try {
    lieu = typeof cle.location == 'function' ? cle.location() : cle.m_135782_()
  } catch (e) {
    lieu = null
  }
  if (lieu != null) return str(lieu)
  // ResourceKey[minecraft:dimension / minecraft:overworld]
  const texte = str(cle)
  const trouve = /\/\s*([^\s\]]+)\]$/.exec(texte)
  return trouve == null ? texte : trouve[1]
}

// JSON du relevé, en ASCII. Le JSON.stringify de ce Rhino écrit les nombres comme Java (7.0, 1.6E7) :
// ils passent ici par String(), comme en JavaScript (7, 16000000). JSON.stringify ne sert qu'aux
// chaînes, puis texteAscii écrit chaque caractère hors ASCII en \uXXXX. Un caractère vaut alors un
// octet en UTF modifié, et une page de 30 morceaux de 20 000 caractères tient dans TAILLE_MAX octets.
function jsonAscii(valeur) {
  if (valeur == null) return 'null'
  const type = typeof valeur
  if (type === 'number') return isFinite(valeur) ? String(valeur) : 'null'
  if (type === 'boolean') return valeur ? 'true' : 'false'
  if (type === 'string') return texteAscii(JSON.stringify(valeur))
  if (Array.isArray(valeur)) return '[' + valeur.map(function (v) { return jsonAscii(v) }).join(',') + ']'
  const morceaux = []
  Object.keys(valeur).forEach(function (cle) {
    let v = valeur[cle]
    if (v !== undefined && typeof v !== 'function') morceaux.push(texteAscii(JSON.stringify(cle)) + ':' + jsonAscii(v))
  })
  return '{' + morceaux.join(',') + '}'
}

// Dans ce Rhino, charCodeAt rend un java.lang.Character qui n'est pas un nombre : codePointAt rend le
// code (pour une moitié de paire UTF-16, isolée par l'expression, le code de cette moitié).
function texteAscii(texte) {
  if (!/[^\x00-\x7f]/.test(texte)) return texte
  return texte.replace(/[^\x00-\x7f]/g, function (c) {
    return '\\u' + ('0000' + c.codePointAt(0).toString(16)).slice(-4)
  })
}

// ----- Listes du relevé, rangées par distance au joueur (en blocs), sans tri -----

function listeRangee() {
  return { seaux: [], nombre: 0, taille: 0 }
}

function ranger(liste, rang, texte) {
  let seau = liste.seaux[rang]
  if (seau == null) {
    seau = []
    liste.seaux[rang] = seau
  }
  seau.push(texte)
  liste.nombre++
  liste.taille += texte.length
}

// Éléments du plus proche au plus loin, et le début de chaque distance : [[rang, index], ...].
function aplatir(liste) {
  const morceaux = []
  const segments = []
  let total = 0
  for (let rang = 0; rang < liste.seaux.length; rang++) {
    let seau = liste.seaux[rang]
    if (seau == null) continue
    segments.push([rang, total])
    morceaux.push(seau)
    total += seau.length
  }
  return { elements: Array.prototype.concat.apply([], morceaux), segments: segments }
}

// Taille d'une liste une fois jointe par des virgules.
function tailleRangee(liste) {
  return liste.taille + Math.max(0, liste.nombre - 1)
}

function tailleJointe(elements) {
  let taille = Math.max(0, elements.length - 1)
  for (let i = 0; i < elements.length; i++) taille += elements[i].length
  return taille
}

// Nombre d'éléments gardés en tête de liste dans « place » caractères, virgules comprises.
function garderDebut(elements, place) {
  let taille = 0
  let garde = 0
  while (garde < elements.length) {
    let ajout = elements[garde].length + (garde > 0 ? 1 : 0)
    if (taille + ajout > place) break
    taille += ajout
    garde++
  }
  return garde
}

// Distance de l'élément « index » d'une liste aplatie et début de cette distance : [rang, début].
function segmentDe(segments, index) {
  let segment = null
  for (let i = 0; i < segments.length && segments[i][1] <= index; i++) segment = segments[i]
  return segment
}

// Nombre d'éléments en tête de liste plus proches que « rang ».
function avantRang(segments, total, rang) {
  for (let i = 0; i < segments.length; i++) {
    if (segments[i][0] >= rang) return segments[i][1]
  }
  return total
}

// Covers gardées quand seuls les « gardes » premiers pipes restent : celles des pipes plus proches que
// le dernier gardé, puis celles des pipes gardés à sa distance (même ordre que les pipes).
function couverturesGardees(travail, tuyaux, couvertures, gardes) {
  if (gardes <= 0) return 0
  const segment = segmentDe(tuyaux.segments, gardes - 1)
  const dansSeau = gardes - segment[1]
  const places = travail.placesCouvertures[segment[0]] || []
  let n = avantRang(couvertures.segments, couvertures.elements.length, segment[0])
  for (let i = 0; i < places.length && places[i] < dansSeau; i++) n++
  return n
}

// ----- Recette et machine GregTech -----

// Objet d'une entrée ou sortie de recette : [id, quantité]. La quantité d'un objet tiré au hasard à
// chaque cycle (IRangedIngredient) est sa moyenne, lue sans tirage : getItems() tirerait un nombre.
function objetDuContenu(contenu) {
  const ingredient = contenu.content
  if (ingredient == null) return null
  let interieur = ingredient
  let n = null
  if (typeof ingredient.getMidRoll == 'function' && typeof ingredient.getInner == 'function') {
    n = Number(ingredient.getMidRoll())
    interieur = ingredient.getInner()
  } else if (typeof ingredient.getAmount == 'function' && typeof ingredient.getInner == 'function') {
    n = Number(ingredient.getAmount())
    interieur = ingredient.getInner()
  }
  // Rhino expose l'adaptateur IngredientKJS. Sur Forge 47.4.13 getItems et son nom SRG
  // peuvent tous deux être masqués, y compris pour un IntCircuitIngredient.
  const piles = premiere('objets de recette', [
    () => interieur.getItems(), () => interieur.m_43908_(), () => [interieur.getFirst()],
    () => [interieur.first]
  ])
  if (piles == null || piles.length == 0 || piles[0] == null) return null
  const id = str(piles[0].id)
  if (id === '' || id === 'minecraft:air') return null
  return [id, n == null ? Number(piles[0].getCount()) : n]
}

function fluideDuContenu(contenu) {
  const ingredient = contenu.content
  if (ingredient == null) return null
  let interieur = ingredient
  let n = null
  if (typeof ingredient.getMidRoll == 'function' && typeof ingredient.getInner == 'function') {
    n = Number(ingredient.getMidRoll())
    interieur = ingredient.getInner()
  }
  const piles = interieur.getStacks()
  if (piles == null || piles.length == 0 || piles[0] == null) return null
  if (n == null) n = Number(typeof interieur.getAmount == 'function' ? interieur.getAmount() : piles[0].getAmount())
  return [idFluide(piles[0]), n]
}

// Entrées ou sorties d'une recette par cycle. Une entrée non consommée (chance 0 : circuit, moule,
// catalyseur) porte 0 en troisième valeur ; une sortie à chance, sa probabilité entre 0 et 1. Un
// contenu par tick compte pour toute la durée du cycle.
function contenusRecette(recette, cap, entree, fluide, rc) {
  const out = []
  const parCycle = liste(entree ? recette.getInputContents(cap) : recette.getOutputContents(cap))
  let parTick = []
  if (typeof recette.getTickInputContents == 'function') {
    parTick = liste(entree ? recette.getTickInputContents(cap) : recette.getTickOutputContents(cap))
  }
  const contenus = parCycle.concat(parTick)
  const duree = Math.max(1, Number(recette.duration))
  if (contenus.length > BASE_CONTENUS_MAX) rc.partial = true
  for (let i = 0; i < contenus.length && i < BASE_CONTENUS_MAX; i++) {
    let contenu = contenus[i]
    let ligne = null
    try {
      ligne = fluide ? fluideDuContenu(contenu) : objetDuContenu(contenu)
    } catch (e) {
      noterErreurServeur('contenu de recette', e)
    }
    if (ligne == null || !ligne[0] || !(ligne[1] > 0) || !Number.isFinite(ligne[1])) {
      rc.partial = true
      continue
    }
    if (i >= parCycle.length) ligne[1] = ligne[1] * duree
    let chance = Number(contenu.chance)
    let chanceMax = Number(contenu.maxChance)
    if (entree && chance === 0) ligne.push(0)
    else if (chanceMax > 0 && chance < chanceMax) ligne.push(Math.round(chance / chanceMax * 10000) / 10000)
    out.push(ligne)
  }
  return out
}

// Dernière recette exécutée, déjà modifiée par la machine (overclock, parallèles) : quantités par cycle.
function lireRecetteBase(recette) {
  const classes = classesDeBase()
  const rc = { id: str(recette.id), du: Number(recette.duration) }
  if (classes.objets == null || classes.fluides == null || classes.aide == null) rc.partial = true
  if (classes.aide != null) {
    try {
      let energie = classes.aide.getRealEUtWithIO(recette)
      if (energie != null && energie.isEmpty() != true) {
        rc.eu = Number(energie.voltage()) * Number(energie.amperage())
        if (energie.isOutput() == true) rc.gen = 1
      }
    } catch (e) {
      rc.partial = true
      noterErreurServeur('EU/t de recette', e)
    }
  }
  const paralleles = Number(recette.parallels)
  if (paralleles > 1) rc.par = paralleles
  const lots = Number(recette.batchParallels)
  if (lots > 1) rc.bp = lots
  const sousTick = Number(recette.subtickParallels)
  if (sousTick > 1) rc.stp = sousTick
  const overclocks = Number(recette.ocLevel)
  if (overclocks > 0) rc.oc = overclocks
  if (classes.objets != null) {
    let entrees = contenusRecette(recette, classes.objets.CAP, true, false, rc)
    if (entrees.length > 0) rc.ii = entrees
    let sorties = contenusRecette(recette, classes.objets.CAP, false, false, rc)
    if (sorties.length > 0) rc.oi = sorties
  }
  if (classes.fluides != null) {
    let entrees = contenusRecette(recette, classes.fluides.CAP, true, true, rc)
    if (entrees.length > 0) rc['if'] = entrees
    let sorties = contenusRecette(recette, classes.fluides.CAP, false, true, rc)
    if (sorties.length > 0) rc.of = sorties
  }
  // Ne pas réexécuter la condition ni la recette pour les diagnostiquer.
  try {
    if (recette.data != null) {
      let temp = premiere('température de recette', [
        () => recette.data.getInt('ebf_temp'), () => recette.data.m_128451_('ebf_temp')
      ])
      if (temp > 0) rc.temperature = temp
    }
    let conditions = liste(recette.conditions)
    if (conditions.length > 16) rc.partial = true
    for (let i = 0; i < conditions.length && i < 16; i++) {
      let c = conditions[i]
      let cle = str(c.getTranslationKey())
      if (!/^[a-z0-9._-]{1,120}$/.test(cle)) {
        rc.partial = true
        continue
      }
      if (rc.conditions == null) rc.conditions = []
      rc.conditions.push({ key: cle, reverse: c.isReverse() == true, or: c.isOr() == true })
    }
  } catch (e) { rc.partial = true }
  return rc
}

// Les masques décrivent les faces qui acceptent ou émettent de l'énergie. Une connexion
// effective demande aussi une face correspondante chez le voisin. Pas d'essai d'insertion.
function releverEnergie(mm, m, classes, controleur) {
  let energie = mm.energyContainer
  if (energie == null && typeof mm.getEnergyContainer == 'function') energie = mm.getEnergyContainer()
  if (energie == null && classes.energie != null && /_(diode|hull)$/.test(m.b)) {
    // Le champ des diodes est protected. Interroger la capacité publique sur le bloc déjà chargé.
    energie = classes.energie.getEnergyContainer(mm.getLevel(), mm.getPos(), null)
  }
  if (energie == null || typeof energie.getEnergyCapacity != 'function') return
  const en = [Number(energie.getEnergyStored()), Number(energie.getEnergyCapacity()),
    Number(energie.getInputVoltage()), Number(energie.getInputAmperage()),
    Number(energie.getOutputVoltage()), Number(energie.getOutputAmperage())]
  if ((en[0] > 0 || en[1] > 0) && en.every(Number.isSafeInteger)) m.en = en
  // Un Controller agrège des hatches. Ses faces ne sont pas celles de ses hatches.
  if (controleur) return
  if (classes.compteur != null && energie instanceof classes.compteur) {
    // Dernière fenêtre native de 20 ticks. Deux mouvements de réserve, pas une puissance instantanée.
    m.in_per_sec = Number(energie.getInputPerSec())
    m.out_per_sec = Number(energie.getOutputPerSec())
  }
  if (typeof energie.inputsEnergy != 'function' || typeof energie.outputsEnergy != 'function') return
  const dirs = directions()
  let entree = 0, sortie = 0
  for (let i = 0; i < 6; i++) {
    if (energie.inputsEnergy(dirs[i]) == true) entree |= 1 << i
    if (energie.outputsEnergy(dirs[i]) == true) sortie |= 1 << i
  }
  m.in_faces = entree
  m.out_faces = sortie
}

function releverSalle(travail, mm, m) {
  if (typeof mm.isClean != 'function' || typeof mm.getCleanroomReceivers != 'function') return
  const logique = mm.getRecipeLogic()
  const salle = { ready: mm.isClean() == true, tier: Number(mm.getTier()),
    progress: Number(logique.getProgress()), duration: Number(logique.getMaxProgress()) }
  m.clean = salle
  // Lire le même entier que l'écran natif, sans traduire le texte ni accéder au champ privé.
  if (typeof mm.addDisplayText == 'function') {
    try {
      let lignes = new ArrayList()
      mm.addDisplayText(lignes)
      for (let i = 0; i < Number(lignes.size()); i++) {
        let ligne = lignes.get(i)
        let contenu = typeof ligne.getContents == 'function' ? ligne.getContents() : ligne.m_214077_()
        let cle = typeof contenu.getKey == 'function' ? contenu.getKey()
          : typeof contenu.m_237508_ == 'function' ? contenu.m_237508_() : null
        if (str(cle) !== 'gtceu.multiblock.cleanroom.clean_amount') continue
        let args = typeof contenu.getArgs == 'function' ? contenu.getArgs() : contenu.m_237523_()
        let valeur = Number(args[0])
        if (Number.isInteger(valeur) && valeur >= 0 && valeur <= 100) salle.amount = valeur
        break
      }
    } catch (e) { /* Pourcentage facultatif si l'écran ne l'expose pas. */ }
  }
  const recepteurs = positionsMachines(travail, liste(mm.getCleanroomReceivers()), BASE_PIECES_MAX)
  if (recepteurs != null) salle.receivers = recepteurs
}

// Ce qu'un joueur expert regarde sur une machine GregTech, avec les clés courtes de base.json. Chaque
// lecture est isolée : une machine particulière ne coupe pas le relevé.
function lireMachineBase(travail, mm, bloc, entite, id, p) {
  const m = { p: p, b: id, sample_ms: travail.observation }
  suivreMachine(travail.suivi, p, mm, m)
  const classes = classesDeBase()
  const controleur = typeof mm.getParts == 'function' && typeof mm.isFormed == 'function'
  essayerServeur('tier de machine', function () {
    m.t = Number(mm.getDefinition().getTier())
  })
  essayerServeur('face de machine', function () {
    let face = typeof mm.getFrontFacing == 'function' ? mm.getFrontFacing() : null
    if (face != null) m.fa = str(face).toLowerCase()
  })
  if (typeof mm.getRecipeLogic == 'function') {
    essayerServeur('logique de recette', function () {
      let logique = mm.getRecipeLogic()
      if (logique == null) return
      m.s = str(logique.getStatus())
      dureeContinue(logique, m)
      if (logique.isWorking() == true) {
        m.pr = Number(logique.getProgress())
        m.du = Number(logique.getDuration())
      }
      motifsMachine(logique, m, BASE_RAISON_MAX)
    })
    essayerServeur('dernière recette', function () {
      let logique = mm.getRecipeLogic()
      let recette = logique == null ? null : logique.getLastRecipe()
      if (recette != null) m.rc = lireRecetteBase(recette)
    })
  }
  essayerServeur('marche de machine', function () {
    if (typeof mm.isWorkingEnabled == 'function' && mm.isWorkingEnabled() != true) m.on = 0
  })
  if (controleur) {
    essayerServeur('multibloc formé', function () {
      m.f = mm.isFormed() == true ? 1 : 0
    })
  }
  if (typeof mm.getRecipeTypes == 'function') {
    essayerServeur('types de recette', function () {
      let types = mm.getRecipeTypes()
      let rt = []
      for (let i = 0; types != null && i < types.length; i++) {
        if (types[i] == null) continue
        let nom = types[i].registryName
        rt.push(str(nom == null ? types[i] : nom))
      }
      if (rt.length > 0) m.rt = rt
      if (rt.length > 1 && typeof mm.getActiveRecipeType == 'function') m.ra = Number(mm.getActiveRecipeType())
    })
  }
  if (m.f === 1) {
    m.parts_partial = true
    essayerServeur('pièces de multibloc', function () {
      let pieces = positionsMachines(travail, liste(mm.getParts()), BASE_PIECES_MAX)
      if (pieces == null) return
      if (pieces.length > 0) m.parts = pieces
      delete m.parts_partial
    })
  }
  if (m.f === 1 && !m.parts_partial) {
    essayerServeur('contrôleur électrique', function () {
      if (typeof mm.getMaxVoltage == 'function') m.ev = Number(mm.getMaxVoltage())
      if (typeof mm.getOverclockTier == 'function') m.ot = Number(mm.getOverclockTier())
    })
    essayerServeur('bobines', function () {
      if (typeof mm.getCoilType != 'function') return
      let bobine = mm.getCoilType()
      if (bobine != null) {
        m.coil = [str(bobine.getName()), Number(bobine.getCoilTemperature()), Number(mm.getCoilTier())]
      }
    })
    essayerServeur('salle blanche', function () { releverSalle(travail, mm, m) })
    essayerServeur('réserve électrique', function () {
      if (typeof mm.getEnergyInfo != 'function') return
      let info = mm.getEnergyInfo()
      if (info != null) m.bank = [str(info.stored()), str(info.capacity())]
    })
  }
  if (typeof mm.getControllers == 'function') {
    essayerServeur('contrôleurs de pièce', function () {
      let controleurs = positionsMachines(travail, liste(mm.getControllers()), BASE_CONTROLEURS_MAX)
      if (controleurs == null) m.ctrl_partial = true
      else if (controleurs.length > 0) m.ctrl = controleurs
    })
  }
  essayerServeur('sorties automatiques', function () {
    if (typeof mm.hasAutoOutputItem == 'function' && mm.hasAutoOutputItem() == true) {
      let faceObjets = mm.getOutputFacingItems()
      if (faceObjets != null) m.so = [str(faceObjets).toLowerCase(), mm.isAutoOutputItems() == true ? 1 : 0]
    }
    if (typeof mm.hasAutoOutputFluid == 'function' && mm.hasAutoOutputFluid() == true) {
      let faceFluides = mm.getOutputFacingFluids()
      if (faceFluides != null) m.sf = [str(faceFluides).toLowerCase(), mm.isAutoOutputFluids() == true ? 1 : 0]
    }
  })
  if (typeof mm.getCoverContainer == 'function') {
    essayerServeur('covers de machine', function () {
      let conteneur = mm.getCoverContainer()
      let covers = aDesCovers(conteneur) ? lireCovers(conteneur, directions()) : null
      if (covers != null) m.cv = covers
    })
  }
  if (typeof mm.getCircuitInventory == 'function' && classes.circuit != null) {
    essayerServeur('circuit programmé', function () {
      if (typeof mm.isCircuitSlotEnabled == 'function' && mm.isCircuitSlotEnabled() != true) return
      let inventaire = mm.getCircuitInventory()
      if (inventaire == null || !(Number(inventaire.getSlots()) > 0)) return
      let pile = inventaire.getStackInSlot(0)
      if (pile != null && !pile.isEmpty() && classes.circuit.isIntegratedCircuit(pile) == true) {
        m.ci = Number(classes.circuit.getCircuitConfiguration(pile))
      }
    })
  }
  essayerServeur('bus distinct', function () {
    if (typeof mm.isDistinct == 'function' && mm.isDistinct() == true) m.ds = 1
  })
  essayerServeur('réglage de diode', function () {
    if (typeof mm.getAmps == 'function' && /_diode$/.test(id)) m.amps = Number(mm.getAmps())
  })
  essayerServeur('maintenance', function () {
    if (typeof mm.getNumMaintenanceProblems == 'function') m.maintenance = Number(mm.getNumMaintenanceProblems())
  })
  essayerServeur('énergie de machine', function () {
    if (!controleur || m.f === 1 && !m.parts_partial) releverEnergie(mm, m, classes, controleur)
  })
  essayerServeur('tampons de machine', function () {
    let ei = objetsDe(mm.importItems)
    let eo = objetsDe(mm.exportItems)
    if (ei != null) m.ei = ei.slice(0, BASE_OBJETS_MAX)
    if (eo != null) m.eo = eo.slice(0, BASE_OBJETS_MAX)
    if (ei != null && ei.length > BASE_OBJETS_MAX || eo != null && eo.length > BASE_OBJETS_MAX) m.items_partial = true
    let fi = fluidesDe(mm.importFluids)
    let fo = fluidesDe(mm.exportFluids)
    if (fi != null) m.fi = fi
    if (fo != null) m.fo = fo
    if (ei == null && eo == null) {
      // Bus, hatch, drum ou super chest : son propre inventaire.
      let o = typeof mm.getInventory == 'function'
        ? objetsDe(mm.getInventory()) : lireInventaireBloc(bloc, { complet: true })
      if (o != null && o.length > 0) m.o = o.slice(0, BASE_OBJETS_MAX)
    }
    if (fi == null && fo == null) {
      // Hatch : son réservoir public ; drum, super tank : la capacité fluide du bloc.
      let fl = fluidesDe(mm.tank)
      if (fl == null) fl = fluidesEntite(entite)
      if (fl != null && fl.length > 0) m.fl = fl
    }
  })
  return m
}

// La même machine sans ses clés d'état (tampons, énergie, progression, attente).
function machineLegere(m, complet) {
  let retire = false
  const copie = {}
  Object.keys(m).forEach(function (cle) {
    if (CLES_ETAT.indexOf(cle) >= 0) retire = true
    else copie[cle] = m[cle]
  })
  return retire ? jsonAscii(copie) : complet
}

// ----- Lecture des chunks de la base -----

// Claims FTB de l'équipe du joueur : une copie de la collection, lue ensuite quelques millisecondes par
// tick. null sans FTB Chunks lisible.
function claimsDuJoueur(joueur) {
  if (!Platform.isLoaded('ftbchunks')) return null
  try {
    let api = Java.loadClass('dev.ftb.mods.ftbchunks.api.FTBChunksAPI').api()
    if (api.isManagerLoaded() != true) return null
    return new ArrayList(api.getManager().getOrCreateData(joueur).getClaimedChunks())
  } catch (e) {
    noterErreurServeur('claims FTB', e)
    return null
  }
}

// Ajoute un chunk à la base, rangé par distance au chunk du joueur, une seule fois.
function ajouterChunkBase(travail, x, z) {
  const cle = x + ',' + z
  if (travail.vusZone[cle]) return
  travail.vusZone[cle] = true
  const dx = x - travail.chunkJoueur[0]
  const dz = z - travail.chunkJoueur[1]
  const rang = Math.min(BASE_RANGS, Math.floor(Math.sqrt(dx * dx + dz * dz)))
  if (travail.seauxZone[rang] == null) travail.seauxZone[rang] = []
  travail.seauxZone[rang].push([x, z])
}

// Les chunks autour du joueur : 5 x 5 avec les claims FTB, 13 x 13 sans FTB Chunks lisible.
function entourerBase(travail) {
  const rayon = travail.claims == null ? BASE_RAYON_SEUL : BASE_RAYON_CLAIMS
  travail.vusZone = Object.create(null)
  travail.seauxZone = []
  for (let dx = -rayon; dx <= rayon; dx++) {
    for (let dz = -rayon; dz <= rayon; dz++) {
      ajouterChunkBase(travail, travail.chunkJoueur[0] + dx, travail.chunkJoueur[1] + dz)
    }
  }
}

// Ajoute les claims de la dimension du joueur, au moins un par tick et BASE_BUDGET_MS au plus. Des
// claims illisibles : la base redevient les 13 x 13 chunks autour du joueur.
function lireClaimsBase(travail, debut) {
  let lus = 0
  try {
    while (travail.claims != null && travail.claim < travail.nombreClaims) {
      if (lus > 0 && Date.now() - debut >= BASE_BUDGET_MS) return
      lus++
      let position = travail.claims.get(travail.claim++).getPos()
      if (idDimension(position.dimension()) === travail.dimension) {
        ajouterChunkBase(travail, Number(position.x()), Number(position.z()))
      }
    }
  } catch (e) {
    noterErreurServeur('claims FTB', e)
    travail.claims = null
    entourerBase(travail)
  }
  // Chunks de la base, du plus proche du joueur au plus loin, BASE_CHUNKS_MAX au plus.
  const chunks = aplatir({ seaux: travail.seauxZone }).elements
  travail.zone = travail.claims == null ? 'rayon' : 'claims'
  travail.chunks = devantLesRetards(travail, chunks.slice(0, BASE_CHUNKS_MAX))
  if (chunks.length > BASE_CHUNKS_MAX) travail.tronque = true
  travail.claims = null
  travail.vusZone = null
  travail.seauxZone = null
  travail.etape = 'lecture'
}

// Les chunks laissés faute de temps au relevé précédent du joueur passent devant, dans leur ordre.
function devantLesRetards(travail, chunks) {
  const retard = retardsBase[travail.nom]
  if (retard == null || retard.dimension !== travail.dimension) return chunks
  const devant = []
  const derriere = []
  for (let i = 0; i < chunks.length; i++) {
    if (retard.cles[chunks[i][0] + ',' + chunks[i][1]] === true) devant.push(chunks[i])
    else derriere.push(chunks[i])
  }
  return devant.concat(derriere)
}

function retenirRetardsBase(travail, reste) {
  if (reste.length == 0) {
    delete retardsBase[travail.nom]
    return
  }
  const cles = Object.create(null)
  for (let i = 0; i < reste.length; i++) cles[reste[i][0] + ',' + reste[i][1]] = true
  retardsBase[travail.nom] = { dimension: travail.dimension, cles: cles }
}

function commencerBase(joueur, demande, nom) {
  const level = joueur.level
  const ftb = autorisationScan(joueur, level)
  if (ftb == null) {
    delete suivis[nom]
    return null
  }
  const source = premiere('source de chunks', [() => level.getChunkSource(), () => level.m_7726_()])
  if (source == null) return null
  const autorise = function (pos) {
    let monde = droitMonde(joueur, level, pos)
    return monde === true ? ftb(pos) : monde
  }
  const centre = [Math.floor(joueur.getX()), Math.floor(joueur.getY()), Math.floor(joueur.getZ())]
  const claims = claimsDuJoueur(joueur)
  relevesBase++
  const travail = {
    suivi: suiviJoueur(joueur, nom, str(level.dimension)),
    nom: nom, n: demande.n, releve: relevesBase, joueur: joueur, level: level, dimension: str(level.dimension),
    autorise: autorise, source: source, centre: centre,
    chunkJoueur: [Math.floor(centre[0] / 16), Math.floor(centre[2] / 16)],
    claims: claims, nombreClaims: claims == null ? 0 : Number(claims.size()), claim: 0,
    vusZone: null, seauxZone: null, zone: null, chunks: null, chunk: 0,
    positions: null, position: 0, chunkCourant: null, chunkComplet: true,
    lus: [], nonCharges: [], incomplets: [],
    machines: listeRangee(), machinesLegeres: listeRangee(), tuyaux: listeRangee(),
    couvertures: listeRangee(), placesCouvertures: [], me: listeRangee(), autres: listeRangee(),
    typesTuyaux: [], indexTuyaux: Object.create(null), typesAutres: [], indexAutres: Object.create(null),
    masques: 0, tronque: false, debut: Date.now(), etape: 'zone', erreurs: erreursServeur,
    segments: null, segment: 0, element: 0, tampon: '', parties: null, octets: null, pages: null, page: 0
  }
  entourerBase(travail)
  return travail
}

function rangBase(travail, p) {
  const dx = p[0] - travail.centre[0], dy = p[1] - travail.centre[1], dz = p[2] - travail.centre[2]
  return Math.min(BASE_RANGS, Math.floor(Math.sqrt(dx * dx + dy * dy + dz * dz)))
}

// Un plafond est atteint : le relevé est tronqué et le chunk en cours n'est lu qu'en partie.
function limiteBase(travail) {
  travail.tronque = true
  travail.chunkComplet = false
}

function ajouterTuyauBase(travail, entite, id, p, rang) {
  if (travail.tuyaux.nombre >= BASE_TUYAUX_MAX) {
    limiteBase(travail)
    return
  }
  let type = travail.indexTuyaux[id]
  if (type == null) {
    let proprietes = { b: id }
    let materiau = proprietesTuyau(entite)
    Object.keys(materiau).forEach(function (cle) { proprietes[cle] = materiau[cle] })
    type = travail.typesTuyaux.length
    travail.typesTuyaux.push(proprietes)
    travail.indexTuyaux[id] = type
  }
  // Bit i : face FACES[i] reliée (ordre de Direction, comme PipeBlockEntity.isConnected).
  const masque = Number(entite.getConnections()) & 63
  const ligne = [p[0], p[1], p[2], type, masque, null, null, null, null, travail.observation]
  essayerServeur('état de tuyau', function () {
    if (typeof entite.getBlockedConnections == 'function') ligne[5] = Number(entite.getBlockedConnections()) & 63
    if (typeof entite.getPaintingColor == 'function') ligne[6] = Number(entite.getPaintingColor())
    if (typeof entite.getAverageAmperage == 'function') ligne[7] = Number(entite.getAverageAmperage())
    if (typeof entite.getAverageVoltage == 'function') ligne[8] = Number(entite.getAverageVoltage())
  })
  ranger(travail.tuyaux, rang, jsonAscii(ligne))
  const conteneur = entite.getCoverContainer()
  if (aDesCovers(conteneur)) {
    let covers = lireCovers(conteneur, directions())
    if (covers != null) {
      ranger(travail.couvertures, rang, jsonAscii({ p: p, cv: covers }))
      // Place du pipe parmi ceux de sa distance : ses covers partent avec lui si la liste est coupée.
      let places = travail.placesCouvertures[rang]
      if (places == null) {
        places = []
        travail.placesCouvertures[rang] = places
      }
      places.push(travail.tuyaux.seaux[rang].length - 1)
    }
  }
}

function ajouterMachineBase(travail, mm, bloc, entite, id, p, rang) {
  const acces = droitMachine(travail.joueur, mm)
  if (acces !== true) {
    suivreMachine(travail.suivi, p, null, null)
    travail.masques++
    if (acces == null) travail.chunkComplet = false
    return
  }
  if (travail.machines.nombre >= BASE_MACHINES_MAX) {
    limiteBase(travail)
    return
  }
  const machine = lireMachineBase(travail, mm, bloc, entite, id, p)
  const complet = jsonAscii(machine)
  ranger(travail.machines, rang, complet)
  ranger(travail.machinesLegeres, rang, machineLegere(machine, complet))
}

function estBusAe2(entite) {
  const classes = classesDeBase()
  if (classes.bus != null) return entite instanceof classes.bus
  return typeof entite.getPart == 'function' && typeof entite.getCableConnectionType == 'function'
}

// Câble AE2 : envoyé seulement s'il porte une part qui n'est pas un câble (interface, bus, provider…).
function ajouterBusAe2(travail, entite, id, p, rang) {
  const classes = classesDeBase()
  const dirs = directions()
  const parts = []
  for (let i = 0; i < 6; i++) {
    let part = entite.getPart(dirs[i])
    if (part == null || classes.cable != null && part instanceof classes.cable) continue
    let objet = part.getPartItem()
    let idPart = objet == null ? '' : idObjet(objet)
    if (idPart !== '') parts.push([FACES[i], idPart])
  }
  if (parts.length === 0) return
  if (travail.me.nombre >= BASE_ME_MAX) {
    limiteBase(travail)
    return
  }
  ranger(travail.me, rang, jsonAscii({ p: p, b: id, parts: parts }))
}

function ajouterAutreBase(travail, id, p, rang) {
  if (travail.autres.nombre >= BASE_AUTRES_MAX) {
    limiteBase(travail)
    return
  }
  let type = travail.indexAutres[id]
  if (type == null) {
    type = travail.typesAutres.length
    travail.typesAutres.push(id)
    travail.indexAutres[id] = type
  }
  ranger(travail.autres, rang, '[' + p[0] + ',' + p[1] + ',' + p[2] + ',' + type + ']')
}

// Une entité de bloc : droits d'abord, puis pipe, machine GregTech, AE2 ou autre bloc.
function lireBlocBase(travail, pos) {
  const droit = travail.autorise(pos)
  if (droit !== true) {
    if (travail.suivi != null) suivreMachine(travail.suivi, coordonnees(pos), null, null)
    // Protection du monde ou claim FTB : rien d'autre n'est envoyé sur ce bloc.
    travail.masques++
    if (droit == null) travail.chunkComplet = false
    return
  }
  const bloc = travail.level.getBlock(pos)
  const entite = bloc.entity
  if (entite == null) return
  const id = str(bloc.id)
  const p = coordonnees(pos)
  const rang = rangBase(travail, p)
  if (estTuyau(entite)) {
    ajouterTuyauBase(travail, entite, id, p, rang)
    return
  }
  let mm = null
  try {
    mm = entite.metaMachine
  } catch (e) {
    travail.chunkComplet = false
    noterErreurServeur('identité GregTech', e, id)
    return
  }
  if (mm != null) ajouterMachineBase(travail, mm, bloc, entite, id, p, rang)
  else if (estBusAe2(entite)) ajouterBusAe2(travail, entite, id, p, rang)
  else if (ESPACES_AE2.test(id)) {
    if (travail.me.nombre >= BASE_ME_MAX) limiteBase(travail)
    else ranger(travail.me, rang, jsonAscii({ p: p, b: id }))
  } else if (!IGNORES.test(id) && !STOCKS_LIES.test(id)) ajouterAutreBase(travail, id, p, rang)
}

function chunkCharge(source, c) {
  let chunk = null
  if (typeof source.getChunkNow == 'function') chunk = source.getChunkNow(c[0], c[1])
  else if (typeof source.m_7131_ == 'function') chunk = source.m_7131_(c[0], c[1])
  return chunk != null
}

// Lit les chunks un à un et reprend au même bloc au tick suivant. Au moins un bloc par tick.
function lireChunksBase(travail, debut) {
  // Heure du tick serveur qui lit chaque bloc. Le relevé entier peut prendre plusieurs secondes.
  travail.observation = debut
  let blocs = 0
  if (travail.positions != null && !chunkCharge(travail.source, travail.chunkCourant)) {
    // Déchargé depuis le tick précédent : la fin du chunk n'est pas lue.
    travail.incomplets.push(travail.chunkCourant)
    travail.positions = null
  }
  for (;;) {
    if (Date.now() - travail.debut >= BASE_DUREE_MAX) {
      // Temps du relevé écoulé : le chunk en cours et ceux qui restent sont incomplets (le mod garde
      // alors ce qu'il en savait).
      travail.tronque = true
      let reste = travail.positions != null ? [travail.chunkCourant] : []
      for (let i = travail.chunk; i < travail.chunks.length; i++) reste.push(travail.chunks[i])
      for (let i = 0; i < reste.length; i++) travail.incomplets.push(reste[i])
      retenirRetardsBase(travail, reste)
      travail.chunk = travail.chunks.length
      travail.positions = null
      travail.etape = 'assemblage'
      return
    }
    if (travail.positions == null) {
      if (travail.chunk >= travail.chunks.length) {
        retenirRetardsBase(travail, [])
        travail.etape = 'assemblage'
        return
      }
      let c = travail.chunks[travail.chunk++]
      let positions = null
      try {
        positions = positionsTechniques(travail.source, c[0], c[1])
      } catch (e) {
        noterErreurServeur('chunk de la base', e)
        travail.incomplets.push(c)
        continue
      }
      if (positions == null) {
        travail.nonCharges.push(c)
        continue
      }
      travail.positions = positions
      travail.position = 0
      travail.chunkCourant = c
      travail.chunkComplet = true
    }
    while (travail.position < travail.positions.length) {
      if (blocs > 0 && Date.now() - debut >= BASE_BUDGET_MS) return
      blocs++
      let pos = travail.positions[travail.position++]
      try {
        lireBlocBase(travail, pos)
      } catch (e) {
        travail.chunkComplet = false
        noterErreurServeur('bloc de la base', e)
      }
    }
    if (travail.chunkComplet) travail.lus.push(travail.chunkCourant)
    else travail.incomplets.push(travail.chunkCourant)
    travail.positions = null
    if (Date.now() - debut >= BASE_BUDGET_MS) return
  }
}

// ----- Assemblage et envoi -----

// Liste de chunks [[cx, cz], ...] : écrite à la main, elle peut compter 1024 chunks.
function chunksJson(chunks) {
  return '[' + chunks.map(function (c) { return '[' + c[0] + ',' + c[1] + ']' }).join(',') + ']'
}

// Le relevé en segments : textes fixes et listes d'éléments déjà écrits en JSON.
function segmentsBase(travail, listes, tronque) {
  return [
    '{"v":1,"version_serveur":' + VERSION_SERVEUR + ',"n":' + jsonAscii(travail.n)
      + ',"t":' + jsonAscii(travail.t) + ',"debut":' + jsonAscii(travail.debut)
      + ',"dimension":' + jsonAscii(travail.dimension) + ',"joueur":' + jsonAscii(travail.centre)
      + ',"zone":' + jsonAscii(travail.zone) + ',"chunks":' + chunksJson(travail.lus)
      + ',"non_charges":' + chunksJson(travail.nonCharges) + ',"incomplets":' + chunksJson(travail.incomplets)
      + ',"tronque":' + (tronque ? 'true' : 'false') + ',"masques":' + jsonAscii(travail.masques)
      + ',"machines":[',
    listes.machines,
    '],"tuyaux":[',
    listes.tuyaux,
    '],"types_tuyaux":' + jsonAscii(travail.typesTuyaux) + ',"covers_tuyaux":[',
    listes.couvertures,
    '],"me":[',
    listes.me,
    '],"autres":[',
    listes.autres,
    '],"types_autres":' + jsonAscii(travail.typesAutres) + ',"erreurs":' + jsonAscii(travail.erreurs) + '}'
  ]
}

// Morceaux par page : BASE_PARTIES_PAGE, et pas plus que TAILLE_MAX octets de morceaux pleins.
function partiesParPage() {
  return Math.max(1, Math.min(BASE_PARTIES_PAGE, Math.floor(TAILLE_MAX / TAILLE_PARTIE)))
}

// Ce que le relevé garde, en un tick, d'après les tailles déjà connues. Le JSON est en ASCII
// (jsonAscii) : un caractère vaut un octet. S'il dépasse BASE_PAGES_MAX pages : d'abord sans les clés
// d'état des machines, puis sans les autres blocs les plus loin, puis sans les pipes les plus loin (et
// leurs covers), puis sans les blocs AE2 et enfin les machines les plus loin.
function assemblerBase(travail) {
  travail.t = Date.now()
  const limite = partiesParPage() * TAILLE_PARTIE * BASE_PAGES_MAX
  const vide = { machines: [], tuyaux: [], couvertures: [], me: [], autres: [] }
  let fixe = 0
  segmentsBase(travail, vide, false).forEach(function (s) { if (typeof s === 'string') fixe += s.length })
  const tailles = {
    machines: tailleRangee(travail.machines), tuyaux: tailleRangee(travail.tuyaux),
    couvertures: tailleRangee(travail.couvertures), me: tailleRangee(travail.me),
    autres: tailleRangee(travail.autres)
  }
  let tronque = travail.tronque
  function total() {
    return fixe + tailles.machines + tailles.tuyaux + tailles.couvertures + tailles.me + tailles.autres
  }
  let machines = travail.machines
  if (total() > limite) {
    tronque = true
    machines = travail.machinesLegeres
    tailles.machines = tailleRangee(machines)
  }
  const tuyaux = aplatir(travail.tuyaux)
  const couvertures = aplatir(travail.couvertures)
  const listes = {
    machines: aplatir(machines).elements, tuyaux: tuyaux.elements,
    couvertures: couvertures.elements, me: aplatir(travail.me).elements, autres: aplatir(travail.autres).elements
  }
  function couper(cle) {
    let garde = garderDebut(listes[cle], limite - (total() - tailles[cle]))
    if (garde < listes[cle].length) {
      listes[cle] = listes[cle].slice(0, garde)
      tailles[cle] = tailleJointe(listes[cle])
    }
    return garde
  }
  if (total() > limite) couper('autres')
  if (total() > limite) {
    // Les covers des pipes retirés partent avec eux.
    let couvertes = couverturesGardees(travail, tuyaux, couvertures, couper('tuyaux'))
    if (couvertes < listes.couvertures.length) {
      listes.couvertures = listes.couvertures.slice(0, couvertes)
      tailles.couvertures = tailleJointe(listes.couvertures)
    }
  }
  if (total() > limite) couper('me')
  if (total() > limite) couper('machines')
  if (total() > limite) {
    noterErreurServeur('relevé de base', 'trop gros pour ' + BASE_PAGES_MAX + ' pages')
    travail.etape = 'fin'
    return
  }
  travail.segments = segmentsBase(travail, listes, tronque)
  travail.segment = 0
  travail.element = 0
  travail.tampon = ''
  travail.parties = []
  travail.octets = []
  travail.etape = 'ecriture'
}

// Octets d'un morceau en UTF modifié, même règle que dansLimite : 1 par caractère de 1 à 127, 2 jusqu'à
// 2047, 3 au-delà (une paire UTF-16 : 3 + 3). codePointAt, pas charCodeAt (voir texteAscii).
function octetsUtf(texte) {
  const n = longueur(texte)
  if (!/[^\x01-\x7f]/.test(texte)) return n
  let octets = 0
  for (let i = 0; i < n; i++) {
    let code = texte.codePointAt(i)
    octets += code >= 1 && code <= 127 ? 1 : code <= 2047 ? 2 : 3
  }
  return octets
}

// Ajoute au texte le segment suivant, ou BASE_LOT éléments de la liste en cours, puis en coupe les
// morceaux pleins.
function ajouterLotBase(travail) {
  const segment = travail.segments[travail.segment]
  if (typeof segment === 'string') {
    travail.tampon += segment
    travail.segment++
  } else {
    let fin = Math.min(segment.length, travail.element + BASE_LOT)
    if (fin > travail.element) {
      travail.tampon += (travail.element > 0 ? ',' : '') + segment.slice(travail.element, fin).join(',')
    }
    travail.element = fin
    if (fin >= segment.length) {
      travail.segment++
      travail.element = 0
    }
  }
  let coupe = 0
  while (longueur(travail.tampon) - coupe >= TAILLE_PARTIE) {
    travail.parties.push(travail.tampon.substring(coupe, coupe + TAILLE_PARTIE))
    coupe += TAILLE_PARTIE
  }
  if (coupe > 0) travail.tampon = travail.tampon.substring(coupe)
}

// Range les morceaux en pages : BASE_PARTIES_PAGE morceaux et TAILLE_MAX octets au plus par page, la
// limite des autres relevés.
function paginerBase(travail) {
  const pages = []
  let page = []
  let octets = 0
  for (let i = 0; i < travail.parties.length; i++) {
    if (page.length > 0 && (page.length >= BASE_PARTIES_PAGE || octets + travail.octets[i] > TAILLE_MAX)) {
      pages.push(page)
      page = []
      octets = 0
    }
    page.push(travail.parties[i])
    octets += travail.octets[i]
  }
  pages.push(page)
  if (pages.length > BASE_PAGES_MAX) {
    noterErreurServeur('relevé de base', pages.length + ' pages au lieu de ' + BASE_PAGES_MAX + ' au plus')
    travail.etape = 'fin'
    return
  }
  travail.pages = pages
  travail.page = 0
  travail.etape = 'envoi'
}

// Écrit le JSON en morceaux de TAILLE_PARTIE caractères et mesure chacun, au moins une opération par
// tick et BASE_BUDGET_MS au plus, puis forme les pages.
function ecrireBase(travail, debut) {
  let faits = 0
  for (;;) {
    if (faits > 0 && Date.now() - debut >= BASE_BUDGET_MS) return
    faits++
    if (travail.octets.length < travail.parties.length) {
      travail.octets.push(octetsUtf(travail.parties[travail.octets.length]))
    } else if (travail.segment < travail.segments.length) {
      ajouterLotBase(travail)
    } else if (longueur(travail.tampon) > 0) {
      travail.parties.push(travail.tampon)
      travail.tampon = ''
    } else {
      paginerBase(travail)
      return
    }
  }
}

// Une page par tick : releve, demande, page, pages, n et les morceaux p0… de cette page.
function envoyerPageBase(joueur, travail) {
  const parties = travail.pages[travail.page]
  const data = {
    releve: travail.releve, demande: travail.n, page: travail.page, pages: travail.pages.length,
    n: parties.length
  }
  for (let i = 0; i < parties.length; i++) data['p' + i] = parties[i]
  joueur.sendData('assistant_ia_base', data)
  travail.page++
  if (travail.page >= travail.pages.length) travail.etape = 'fin'
}

// La dernière demande de chaque joueur est gardée jusqu'à ce qu'elle puisse être servie. Une demande
// faite depuis une autre dimension que celle du joueur est ignorée, ici et au moment de la servir.
NetworkEvents.dataReceived('assistant_ia_base', function (event) {
  essayerServeur('demande de relevé de base', function () {
    const d = event.data
    const joueur = event.player
    const dimension = texteNbt(d, 'dimension')
    if (str(joueur.level.dimension) !== dimension) return
    demandesBase[str(joueur.getName().getString())] = { n: entierDe(d, 'n'), dimension: dimension, joueur: joueur }
  })
})

function tickBase(serveur) {
  if (travailBase == null) {
    let noms = Object.keys(demandesBase)
    let nom = null
    for (let i = 0; i < noms.length; i++) {
      let dernier = derniersBase[noms[i]]
      if (dernier == null || ticksServeur - dernier >= BASE_ECART) {
        nom = noms[i]
        break
      }
    }
    if (nom == null) return
    let demande = demandesBase[nom]
    delete demandesBase[nom]
    let demandeur = joueurNomme(serveur, nom)
    if (!memeJoueur(demandeur, demande.joueur) || str(demandeur.level.dimension) !== demande.dimension) return
    derniersBase[nom] = ticksServeur
    travailBase = commencerBase(demandeur, demande, nom)
    if (travailBase == null) return
  }
  const travail = travailBase
  const joueur = joueurNomme(serveur, travail.nom)
  // Deux enveloppes Rhino d'un même monde ne sont pas forcément identiques : comparer les noms.
  if (!memeJoueur(joueur, travail.joueur) || str(joueur.level.dimension) !== travail.dimension) {
    travailBase = null
    return
  }
  const debut = Date.now()
  try {
    if (travail.etape === 'zone') lireClaimsBase(travail, debut)
    else if (travail.etape === 'lecture') lireChunksBase(travail, debut)
    else if (travail.etape === 'assemblage') assemblerBase(travail)
    else if (travail.etape === 'ecriture') ecrireBase(travail, debut)
    else if (travail.etape === 'envoi') envoyerPageBase(joueur, travail)
  } catch (e) {
    noterErreurServeur('relevé de base', e)
    travail.etape = 'fin'
  }
  if (travail.etape === 'fin') travailBase = null
}

ServerEvents.tick(function (event) {
  releveServeur(travailBase, 'base', function () { tickBase(event.server) })
})

// ---------- Patterns AE2 des réseaux ME proches (demandés par le mod) ----------
// Le joueur ouvre le menu de l'assistant (au plus toutes les 20 s) ou joue depuis 5 min : on relit
// les Pattern Providers, Pattern Cores ExtendedAE et ME Pattern Buffers des réseaux ME dont un bloc est
// à moins de 4 chunks du joueur, leurs patterns encodés et le stock utile du réseau. Lecture seule,
// mêmes droits que les autres relevés, quelques millisecondes de serveur par tick.

const PATTERNS_RAYON_CHUNKS = 4
const PATTERNS_RESEAUX_MAX = 64   // dans les chunks déjà chargés, en partant du joueur
const PATTERNS_HOTES_MAX = 2048   // hôtes candidats aux mesures de ports, sans relire les chunks
const PATTERNS_PORTS_MAX = 512
const PATTERNS_PORTS_OCTETS = 160000
const PATTERNS_PROVIDERS_MAX = 400
const PATTERNS_MAX = 2000
const PATTERNS_VARIANTES = 512     // toutes les options d’une entrée ou aucune
const PATTERNS_OPTIONS = 1024      // plafond cumulé par occurrence
const PATTERNS_SPECIFIQUES = 128   // cartes à clés non interchangeables, hors calcul de stock
const PATTERNS_REFS = 1024
const PATTERNS_REJETS = 256        // au plus 32 diagnostics par provider
const PATTERNS_ENTREES = 32
const PATTERNS_SORTIES = 8
const PATTERNS_CLES_MAX = 30000    // objets du stock relus au plus par réseau
const PATTERNS_STOCK_MAX = 3000
const PATTERNS_STOCK_UTILE = 64
const PATTERNS_BUDGET_MS = 4
const PATTERNS_ECART = 400         // ticks entre deux relevés d'un même joueur
const PATTERNS_PAS = 64            // blocs ou objets du stock lus entre deux contrôles du budget
const CPU_CLES_MAX = 32           // Crafting Status, clés simples par CPU
const CPU_TACHES_MAX = 32         // getPendingOutputs reparcourt tout le plan pour chaque clé
const demandesPatterns = Object.create(null)  // nom du joueur -> dernière demande
const derniersPatterns = Object.create(null)  // nom du joueur -> tick du dernier relevé
let travailPatterns = null                    // un relevé à la fois

function joueurNomme(serveur, nom) {
  return liste(serveur.players).find(p => str(p.getName().getString()) === nom)
}

// À la reconnexion, un nom et un UUID identiques ne valident pas un travail de la session précédente.
function memeJoueur(a, b) {
  return a != null && b != null && (a === b || typeof a.equals == 'function' && a.equals(b) == true)
}

function texteNbt(d, cle) {
  return str(premiere('NBT', [() => d.getString(cle), () => d.m_128461_(cle)]))
}

// Pattern Provider, Pattern Core de l'Assembler Matrix ou ME Pattern Buffer de GregTech.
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

function positionChargee(travail, pos) {
  const p = coordonnees(pos)
  return p.every(Number.isSafeInteger) && chunkCharge(travail.source, [Math.floor(p[0] / 16), Math.floor(p[2] / 16)])
}

// Certains blocs AE2 ne publient leur nœud que sur une face (provider, cellule, CPU).
// Ne pas choisir arbitrairement un réseau sur un bloc à plusieurs grilles.
function grilleExposee(entite) {
  let noeud = entite.getGridNode(null)
  if (noeud != null) return noeud.getGrid()
  let faces = directions(), grille = null
  for (let i = 0; i < faces.length; i++) {
    let candidat = entite.getGridNode(faces[i])
    if (candidat == null) continue
    let courante = candidat.getGrid()
    if (courante == null || grille != null && !grille.equals(courante)) return null
    grille = courante
  }
  return grille
}

// Le cache AE2 est celui du réseau. Le point d'accès qui permet de le découvrir
// doit rester dans la dimension, chargé et accessible jusqu'à l'envoi.
function grilleDe(travail, entite) {
  if (entite == null || typeof entite.getGridNode != 'function') return null
  try {
    let pos = positionEntite(entite)
    if (pos == null || str(niveauEntite(entite).dimension) !== travail.dimension
        || !positionChargee(travail, pos)) return null
    if (travail.autorise(pos) !== true) {
      travail.refusAcces = true
      return null
    }
    if (typeof entite.isRemoved == 'function' && entite.isRemoved()) return null
    if (typeof entite.getMetaMachine == 'function') {
      let machine = entite.getMetaMachine()
      if (machine == null || droitMachine(travail.joueur, machine) !== true) {
        travail.refusAcces = true
        return null
      }
    }
    return grilleExposee(entite)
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
  const suivi = suiviJoueur(joueur, nom, str(level.dimension))
  const precedentes = suivi == null ? [] : suivi.grilles
  // Ne garder que les grilles, CPU et tâches autorisés lors de deux envois successifs.
  // Une demande sans grille, refusée ou interrompue rompt donc toute la continuité.
  if (suivi != null) suivi.grilles = []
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
    nom: nom, n: demande.n, joueur: joueur, dimension: str(level.dimension), autorise: autorise, debut: Date.now(),
    suivi: suivi, precedentes: precedentes, controles: [], controle: 0, refusAcces: false,
    source: source, centre: centre, etape: 'chunks', chunks: chunks, chunk: 0, entites: null,
    entite: 0, grilles: [], grille: 0, classes: null, classe: 0, candidats: [], candidat: 0,
    hotes: [], nombreHotes: 0, hote: 0, ports: [], preuvesPorts: [], portsPartiels: false, octetsPorts: 0,
    providers: [], patterns: [], signatures: Object.create(null), utilises: Object.create(null),
    fluides: Object.create(null), masques: 0, tronque: false, stockPartiel: false, omis: 0, rejets: 0, occurrences: [], octetsPatterns: 0, erreurs: erreursServeur
  }
}

function identifierGrille(travail, grille) {
  if (travail.suivi == null) return
  try {
    let ancienne = travail.precedentes.find(p => memeObjet(p.grille, grille.g))
    let preuve = ancienne == null ? preuveObjet(grille.g) : ancienne.grille
    if (preuve != null) {
      grille.ancienne = ancienne
      grille.suivi = { grille: preuve, cpus: Object.create(null), ports: Object.create(null) }
    }
  } catch (e) { /* API facultative */ }
}

function identifierCpu(grille, cpu, ligne) {
  if (grille.suivi == null) return
  try {
    let cle = ligne.p.join(',')
    let ancien = grille.ancienne == null ? null : grille.ancienne.cpus[cle]
    if (ancien != null && !memeObjet(ancien.cpu, cpu)) ancien = null
    let preuve = ancien == null ? preuveObjet(cpu) : ancien.cpu
    if (preuve == null) return
    let memo = { cpu: preuve }
    grille.suivi.cpus[cle] = memo
    ligne.cpu_epoch = preuve.numero
    // getJobStatus() crée un nouveau record à chaque lecture. L'identité appartient à la tâche
    // en cours, accessible sans lien, auteur, contenu des inventaires ou NBT.
    if (!ligne.busy || ligne.job == null || cpu.craftingLogic == null) return
    let tache = cpu.craftingLogic.getJob()
    if (tache == null) return
    memo.tache = ancien != null && memeObjet(ancien.tache, tache) ? ancien.tache : preuveObjet(tache)
    if (memo.tache != null) ligne.job.job_epoch = memo.tache.numero
  } catch (e) { /* L'absence de preuve interdit la comparaison. */ }
}

// Garder les plus grandes grilles sans sacrifier un grand réseau rencontré plus loin.
// Au-delà, seule la taille est nécessaire. Aucun stock, CPU ou provider des grilles évincées.
function retenirGrille(travail, grille, acces) {
  let g = indexGrille(travail, grille)
  if (g >= 0) return travail.grilles[g]
  let taille = Number(grille.size())
  let index = travail.grilles.length
  if (index >= PATTERNS_RESEAUX_MAX) {
    // indexGrille a déjà écarté les doublons. Seule une grille en plus prouve la saturation.
    travail.depassementGrilles = true
    index = 0
    for (let i = 1; i < travail.grilles.length; i++) {
      if (travail.grilles[i].taille <= travail.grilles[index].taille) index = i
    }
    let ancienne = travail.grilles[index]
    if (taille <= ancienne.taille) return null
    travail.nombreHotes -= ancienne.hotes.length
  }
  let retenue = { g: grille, acces: acces, p: coordonnees(positionEntite(acces)), taille: taille,
    hotes: [], providers: 0, compteur: null, clesCpu: [], sortiesCpu: Object.create(null) }
  travail.grilles[index] = retenue
  return retenue
}

function etapeChunks(travail) {
  if (travail.entites == null) {
    if (travail.chunk >= travail.chunks.length) {
      travail.grilles.sort(function (a, b) { return b.taille - a.taille })
      if (travail.depassementGrilles) {
        travail.tronque = true
        travail.grillesPartielles = true
        travail.portsPartiels = true
      }
      for (let i = 0; i < travail.grilles.length; i++) {
        let selection = travail.grilles[i]
        for (let h = 0; h < selection.hotes.length; h++) {
          travail.hotes.push({ entite: selection.hotes[h], g: i })
        }
        selection.hotes = null
      }
      travail.etape = 'classes'
      return
    }
    let c = travail.chunks[travail.chunk++]
    travail.entites = entitesDuChunk(travail.source, c[0], c[1]) || []
    travail.entite = 0
    return
  }
  // Les contrôles d'accès et comparaisons de grilles peuvent franchir la frontière Java.
  // Rendre la main au contrôle du budget toutes les huit entités.
  let fin = Math.min(travail.entites.length, travail.entite + 8)
  while (travail.entite < fin) {
    let acces = travail.entites[travail.entite++]
    let grille = grilleDe(travail, acces)
    if (grille == null) continue
    let retenue = retenirGrille(travail, grille, acces)
    if (retenue != null && (typeof acces.getPart == 'function' || typeof acces.getInterfaceLogic == 'function'
        || typeof acces.getTargets == 'function' && typeof acces.getLogic == 'function')) {
      if (travail.nombreHotes < PATTERNS_HOTES_MAX) {
        retenue.hotes.push(acces)
        travail.nombreHotes++
      } else travail.portsPartiels = true
    }
  }
  if (travail.entite >= travail.entites.length) travail.entites = null
}

// Cluster AE2 seulement. Chaque position de son parallélépipède doit être chargée et autorisée.
// Ni nom de CPU, ni auteur de la tâche, ni NBT, ni appel d'écriture sur la grille.
function accesCpu(travail, grille, cpu) {
  if (typeof cpu.getBoundsMin != 'function' || cpu.isDestroyed() || str(cpu.getLevel().dimension) !== travail.dimension) return null
  const min = coordonnees(cpu.getBoundsMin()), max = coordonnees(cpu.getBoundsMax())
  let volume = 1
  for (let i = 0; i < 3; i++) {
    if (!Number.isSafeInteger(min[i]) || !Number.isSafeInteger(max[i]) || max[i] < min[i]) return null
    volume *= max[i] - min[i] + 1
  }
  if (volume > 64) return null
  const Position = Java.loadClass('net.minecraft.core.BlockPos')
  for (let x = min[0]; x <= max[0]; x++) {
    for (let z = min[2]; z <= max[2]; z++) {
      if (!chunkCharge(travail.source, [Math.floor(x / 16), Math.floor(z / 16)])) return null
      for (let y = min[1]; y <= max[1]; y++) {
        if (travail.autorise(new Position(x, y, z)) !== true) return null
      }
    }
  }
  if (typeof cpu.getGrid == 'function' && !grille.g.equals(cpu.getGrid())) return null
  return min
}

// Les quantités suivent CraftingStatus.create d'AE2. getStored et getWaitingFor
// utilisent SIMULATE. Une valeur indisponible ne prouve pas une quantité nulle.
function compteurCpu(logique, methode, cle) {
  try {
    let n = logique[methode](cle)
    if (typeof n === 'number' && Number.isSafeInteger(n) && n >= 0) return n
  } catch (e) { /* API facultative */ }
  return null
}

// Les tâches déjà lancées peuvent avoir disparu de getTasks(). getAllWaitingFor
// n'accepte qu'un Set de destination et n'offre pas de pagination. Sets.filter
// interrompt l'ajout à la première clé hors limite, sans modifier le compteur AE2.
function clesAttenduesCpu(logique, etat) {
  let attendues = null
  try {
    let Ensemble = Java.loadClass('java.util.LinkedHashSet')
    let Sets = Java.loadClass('com.google.common.collect.Sets')
    attendues = new Ensemble()
    let appels = 0
    let borne = Sets.filter(attendues, function (cle) { return ++appels <= CPU_CLES_MAX })
    logique.getAllWaitingFor(borne)
  } catch (e) { etat.partial = true }
  return attendues == null ? [] : liste(attendues)
}

function statutCpu(logique, job, pile, taches, debut, grille) {
  if (typeof logique.getStored != 'function' && typeof logique.getPendingOutputs != 'function'
      && typeof logique.getAllWaitingFor != 'function') return
  let etat = { entries: [], partial: false }
  let vues = Object.create(null), lectures = 0, fini = false

  // Ne jamais lancer un parcours natif non borné du plan. Même si le plan
  // dépasse la limite, conserver les retours actifs et les réserves lisibles.
  let plan = [], lisible = false
  try {
    let taille = job.tasks_count
    if (Number.isSafeInteger(taille) && taille >= 0 && taille <= CPU_TACHES_MAX) {
      let it = taches.entrySet().iterator()
      while (plan.length < taille && it.hasNext()) {
        let pattern = it.next().getKey()
        let sorties = pattern.getOutputs()
        if (!Number.isSafeInteger(sorties.length) || sorties.length < 1
            || sorties.length > PATTERNS_SORTIES) break
        plan.push({ pattern: pattern, sorties: sorties })
      }
      lisible = plan.length === taille && !it.hasNext()
    }
  } catch (e) { /* Impossible de garantir le coût de getPendingOutputs. */ }
  if (!lisible) etat.partial = true

  // Contrôler le temps dès l'énumération, y compris si plusieurs tâches
  // répètent la même clé. Les retours actifs sont prioritaires.
  function retenir(cle) {
    if (fini) return
    if (etat.entries.length >= CPU_CLES_MAX
        || (lectures > 0 && lectures % 8 === 0 && Date.now() - debut >= PATTERNS_BUDGET_MS)) {
      etat.partial = true
      fini = true
      return
    }
    lectures++
    if (!cleSimple(cle)) { etat.partial = true; return }
    let id = str(cle.getId()), unite = estFluide(cle) ? 'mB' : 'item'
    if (!idPatternValide(id)) { etat.partial = true; return }
    if (vues[unite + id]) return
    vues[unite + id] = true
    let stock = compteurCpu(logique, 'getStored', cle)
    let actif = compteurCpu(logique, 'getWaitingFor', cle)
    let prevu = lisible ? compteurCpu(logique, 'getPendingOutputs', cle) : null
    if (stock == null || actif == null || prevu == null) etat.partial = true
    if (stock == null && actif == null && prevu == null) return
    etat.entries.push([id, unite, stock, actif, prevu])
    // Réserves simples du CPU accessibles aux seules sondes de sa grille, pour cette trame.
    if (grille != null && grille.clesCpu != null && stock > 0 && grille.clesCpu.length < CPU_CLES_MAX
        && !grille.clesCpu.some(function (c) { return c.id === id && c.unite === unite })) {
      grille.clesCpu.push({ id: id, unite: unite, cle: cle })
    }
    if (grille != null && grille.sortiesCpu != null && prevu > 0) grille.sortiesCpu[id] = unite
    if (actif > 0 && job.waiting && job.waiting.length < 8
        && !job.waiting.some(function (r) { return r[0] === id && r[2] === unite })) {
      job.waiting.push([id, actif, unite])
    }
  }

  try {
    let attendues = clesAttenduesCpu(logique, etat)
    for (let i = 0; i < attendues.length && !fini; i++) retenir(attendues[i])
    retenir(pile.what())
    for (let i = 0; i < plan.length && !fini; i++) {
      let sorties = plan[i].sorties
      for (let j = 0; j < sorties.length && !fini; j++) retenir(sorties[j].what())
    }
  } catch (e) { etat.partial = true }
  if (!fini) {
    try {
      let it = logique.getInventory().list.iterator()
      for (let i = 0; i < CPU_CLES_MAX && !fini && it.hasNext(); i++) retenir(it.next().getKey())
      if (it.hasNext()) etat.partial = true
    } catch (e) { etat.partial = true }
  }
  // Inclure aussi les entrées absentes des compteurs positifs. Une des variantes
  // n'est pas nécessairement celle retenue par AE2 lors de l'exécution.
  try {
    let options = 0
    for (let i = 0; i < plan.length && !fini; i++) {
      let entrees = plan[i].pattern.getInputs()
      if (!Number.isSafeInteger(entrees.length) || entrees.length < 0 || entrees.length > PATTERNS_ENTREES) {
        etat.partial = true
        break
      }
      for (let j = 0; j < entrees.length && !fini; j++) {
        let choix = entrees[j].getPossibleInputs()
        if (!Number.isSafeInteger(choix.length) || choix.length < 1) { etat.partial = true; break }
        options += choix.length
        if (options > CPU_CLES_MAX) break
        for (let k = 0; k < choix.length && !fini; k++) retenir(choix[k].what())
      }
      if (options > CPU_CLES_MAX) { etat.partial = true; break }
    }
  } catch (e) { etat.partial = true }
  job.crafting_status = etat
}

// Le relevé court des versions 17 et 18 subsiste même sans le complément de la 19.
function attentesCpu(cpu, resultat, pile, grille) {
  try {
    let logique = cpu.craftingLogic
    if (logique == null) return
    if (!resultat.busy && typeof logique.isCantStoreItems == 'function') {
      resultat.cant_store_items = logique.isCantStoreItems() == true
      return
    }
    let job = resultat.job
    if (job == null || !resultat.busy) return
    try {
      let pause = logique.isJobSuspended()
      if (typeof pause === 'boolean') job.suspended = pause
    } catch (e) { /* Champ facultatif. */ }
    let debut = Date.now()
    let peutLire = typeof logique.getWaitingFor == 'function'
    let lignes = [], vues = Object.create(null)
    // Rhino ne lie pas une déclaration de fonction à l'intérieur de ce try.
    let examiner = function (p) {
      if (p == null || lignes.length >= 8) return
      let cle = p.what()
      if (!cleSimple(cle)) return
      let id = str(cle.getId()), unite = estFluide(cle) ? 'mB' : 'item'
      if (!idPatternValide(id) || vues[unite + id]) return
      vues[unite + id] = true
      let n = compteurCpu(logique, 'getWaitingFor', cle)
      if (n > 0) lignes.push([id, n, unite])
    }
    if (peutLire) {
      examiner(pile)
      job.waiting = lignes
      job.waiting_partial = true
    }
    let taches = null
    try {
      taches = logique.getJob().getTasks()
      let taille = taches.size()
      if (typeof taille === 'number' && Number.isSafeInteger(taille) && taille >= 0) job.tasks_count = taille
      if (peutLire) {
        let it = taches.entrySet().iterator()
        for (let i = 0; i < 8 && lignes.length < 8 && it.hasNext(); i++) {
          let sorties = it.next().getKey().getOutputs()
          for (let j = 0; j < Math.min(2, sorties.length); j++) examiner(sorties[j])
        }
      }
    } catch (e) { /* Le CPU peut encore signaler des retours sans plan lisible. */ }
    statutCpu(logique, job, pile, taches, debut, grille)
  } catch (e) { /* Champ facultatif absent plutôt qu'une attente inventée. */ }
}

function lireCpu(travail, grille, cpu) {
  const min = accesCpu(travail, grille, cpu)
  if (min == null) return null
  const resultat = { p: min, sample_ms: Date.now(), busy: cpu.isBusy() == true, active: cpu.isActive() == true,
    bytes: Number(cpu.getAvailableStorage()), coprocessors: Number(cpu.getCoProcessors()) }
  const tache = cpu.getJobStatus()
  let pile = null
  if (resultat.busy !== (tache != null)) grille.cpusPartial = true
  if (tache != null && resultat.busy) {
    pile = tache.crafting()
    if (pile != null && cleSimple(pile.what()) && idPatternValide(str(pile.what().getId()))
        && Number.isSafeInteger(Number(pile.amount())) && Number(pile.amount()) > 0) {
      resultat.job = { id: str(pile.what().getId()), amount: Number(pile.amount()),
        unit: estFluide(pile.what()) ? 'mB' : 'item',
        total: Number(tache.totalItems()), progress: Number(tache.progress()),
        elapsed_ms: Math.floor(Number(tache.elapsedTimeNanos()) / 1000000) }
    } else grille.cpusPartial = true
  }
  identifierCpu(grille, cpu, resultat)
  attentesCpu(cpu, resultat, pile, grille)
  travail.controles.push({ cpu: cpu, grille: grille })
  return resultat
}

function etapeClasses(travail) {
  if (travail.grille >= travail.grilles.length) {
    travail.etape = 'providers'
    return
  }
  let grille = travail.grilles[travail.grille]
  if (travail.classes == null) {
    identifierGrille(travail, grille)
    travail.classes = liste(grille.g.getMachineClasses())
    travail.classe = 0
    let service = grille.g.getStorageService()
    grille.compteur = service == null ? null : service.getCachedInventory()
    try {
      let cpus = grille.g.getCraftingService().getCpus()
      if (Number(cpus.size()) <= 16) {
        grille.clusters = liste(cpus)
        grille.cpus = []
      } else grille.cpusPartial = true
    } catch (e) { grille.cpusPartial = true }
    return
  }
  if (grille.clusters != null && grille.clusters.length > 0) {
    try {
      let cpu = lireCpu(travail, grille, grille.clusters.pop())
      if (cpu == null) grille.cpusPartial = true
      else grille.cpus.push(cpu)
    } catch (e) { grille.cpusPartial = true }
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
      travail.grillesPartielles = true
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

// Le Pattern Core est lui-même une BlockEntity et un ICraftingProvider, sans getLogic().
// Ne pas traiter un conteneur inconnu comme une machine AE2 ou contourner le propriétaire GT.
let typeCoeurMatrice = null
function estCoeurMatrice(provider) {
  if (typeCoeurMatrice == null) {
    typeCoeurMatrice = false
    if (Platform.isLoaded('expatternprovider')) {
      try {
        typeCoeurMatrice = Java.loadClass('com.glodblock.github.extendedae.common.tileentities.matrix.TileAssemblerMatrixPattern')
      } catch (e) { /* Addon sans ce type de bloc. */ }
    }
  }
  return typeCoeurMatrice !== false && provider instanceof typeCoeurMatrice
}

function lieuProvider(provider) {
  let pos = null, level = null, gt = false, matrice = estCoeurMatrice(provider)
  if (matrice) {
    pos = positionEntite(provider)
    level = niveauEntite(provider)
  } else if (typeof provider.getLogic == 'function' && typeof provider.getBlockEntity == 'function') {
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
  return { pos: pos, p: coordonnees(pos), dimension: str(level.dimension), level: level, gt: gt, matrice: matrice }
}

function rangDirectionMe(cote) {
  if (cote == null) return -1
  let dirs = directions()
  for (let i = 0; i < dirs.length; i++) {
    if (dirs[i] === cote || typeof cote.equals == 'function' && cote.equals(dirs[i])) return i
  }
  return -1
}

function rangCibleMe(provider) {
  if (typeof provider.getTargets !== 'function') return -1
  let cibles = liste(provider.getTargets())
  return cibles.length === 1 ? rangDirectionMe(cibles[0]) : -1
}

// Une part AE2/ExtendedAE cible sa face. Le bloc plein peut en avoir six.
// Dans ce dernier cas, ne déduire aucune destination d'une simple proximité.
function accesFaceProvider(travail, provider, lieu, g) {
  let face = null
  try {
    let rang = -1
    if (typeof provider.getSide == 'function') {
      let cote = provider.getSide()
      let hote = provider.getBlockEntity()
      if (cote == null || hote == null || !hote.equals(lieu.level.getBlock(lieu.pos).entity)
          || !provider.equals(hote.getPart(cote))) return false
      let noeud = provider.getGridNode()
      if (noeud == null || !travail.grilles[g].g.equals(noeud.getGrid())) return false
      rang = rangDirectionMe(cote)
    } else if (typeof provider.getTargets == 'function') {
      if (!provider.equals(lieu.level.getBlock(lieu.pos).entity)
          || !travail.grilles[g].g.equals(provider.getMainNode().getGrid())) return false
      rang = rangCibleMe(provider)
    }
    if (rang >= 0) face = FACES[rang]
  } catch (e) { return false }
  if (lieu.face !== undefined && lieu.face !== face) return false
  // getTerminalGroup d'AE2 peut appeler fromMachine sur chaque cible. Sans
  // voisin unique, chargé et accessible, ne lire ni son icône ni son nom.
  if (typeof provider.getSide == 'function' || typeof provider.getTargets == 'function') {
    if (lieu.face === undefined) {
      lieu.cible = null
      if (face != null) {
        try { lieu.cible = ciblePortMe(travail, lieu.pos.relative(directions()[FACES.indexOf(face)])) }
        catch (e) { /* API de voisinage indisponible : conserver seulement la carte. */ }
      }
    } else if (lieu.cible != null && !memeCiblePortMe(travail, lieu.cible)) return false
  }
  lieu.face = face
  return true
}

function accesProvider(travail, provider, lieu, g) {
  if (lieu == null || lieu.dimension !== travail.dimension || !positionChargee(travail, lieu.pos)
      || travail.autorise(lieu.pos) !== true) return false
  if (lieu.gt) return droitMachine(travail.joueur, provider) === true
  if (!lieu.matrice) return accesFaceProvider(travail, provider, lieu, g)
  // Ne lire que les cartes que ce cœur expose sur cette grille. Ne pas parcourir le cluster.
  try {
    let bloc = lieu.level.getBlock(lieu.pos)
    return str(bloc.id) === 'expatternprovider:assembler_matrix_pattern'
      && provider.equals(bloc.entity) && provider.isVisibleInTerminal() === true
      && travail.grilles[g].g.equals(provider.getGrid())
  } catch (e) { return false }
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
  const e = { p: lieu.p, g: g, n: nombre, omis: 0, doublons: 0, rejets: [] }
  if (lieu.face != null) e.face = lieu.face
  if (typeof provider.getTerminalIcon == 'function') {
    let icone = provider.getTerminalIcon()
    if (icone != null) e.b = str(icone.getId())
    e.prio = Number(provider.getPriority())
  }
  if (e.b == null) e.b = str(lieu.level.getBlock(lieu.pos).id)
  let groupe = lieu.cible === null ? null : provider.getTerminalGroup()
  if (groupe != null) {
    let symbole = groupe.icon()
    if (symbole != null) e.m = str(symbole.getId())
    let nom = groupe.name()
    if (nom != null) e.nom = str(nom.getString())
  }
  return e
}

// Les AEKey à NBT ne sont pas représentables par le seul ID. Ne pas lire leur contenu.
function verifierCle(cle, sens) {
  if (cle == null || typeof cle.hasTag != 'function'
      || (typeof cle.getItem == 'function') === estFluide(cle)) return 'invalid_key'
  if (cle.hasTag() !== false) return sens === 'input' ? 'tagged_input' : 'tagged_output'
  // Les capacités Forge peuvent suffire à distinguer deux clés sans tag.
  if (typeof cle.dropSecondary != 'function' || typeof cle.equals != 'function'
      || !cle.equals(cle.dropSecondary())) return 'secondary_key'
  return null
}

function cleSimple(cle) {
  try { return verifierCle(cle, 'input') == null } catch (e) { return false }
}

function idPatternValide(id) {
  return longueur(id) <= 192 && /^[a-z0-9_.-]+:[a-z0-9_-][a-z0-9_./-]*$/.test(id)
}

function invalidePattern(rejet, code) {
  rejet.code = code
  return null
}

// Référence interne au relevé et à la grille. Les clés natives restent côté serveur.
// Comparer avec AEKey.equals sans lire ni sérialiser le NBT ou les capacités.
function referencePattern(travail, grille, cle, id) {
  if (!grille.references) grille.references = Object.create(null)
  let groupe = grille.references[id]
  if (!groupe) groupe = grille.references[id] = []
  for (let i = 0; i < groupe.length; i++) {
    if (cle.equals(groupe[i].cle)) return groupe[i].ref
  }
  if ((travail.refs || 0) >= PATTERNS_REFS || groupe.length >= 64) return null
  travail.refs = (travail.refs || 0) + 1
  groupe.push({ cle: cle, ref: travail.refs })
  return travail.refs
}

function identifiantPattern(travail, grille, unites, cle, rejet, sens) {
  const refus = verifierCle(cle, sens)
  rejet.ref = null
  if (refus != null && (refus !== 'tagged_' + sens || cle.hasTag() !== true
      || typeof cle.equals != 'function')) return invalidePattern(rejet, refus)
  const id = str(cle.getId())
  const fluide = estFluide(cle)
  if (!idPatternValide(id)) return invalidePattern(rejet, 'invalid_key')
  if (refus != null) {
    rejet.ref = referencePattern(travail, grille, cle, id)
    if (rejet.ref == null) return invalidePattern(rejet, refus)
    rejet.specifique = true
  }
  if (unites[id] != null && unites[id] !== fluide
      || travail.utilises[id] && !!travail.fluides[id] !== fluide) return invalidePattern(rejet, 'mixed_options')
  unites[id] = fluide
  return id
}

// Toute alternative doit être représentable, dans la même unité et à la même quantité.
function entreePattern(travail, grille, entree, unites, rejet) {
  if (entree == null) return null
  const possibles = entree.getPossibleInputs()
  if (possibles == null || possibles.length === 0) return invalidePattern(rejet, 'invalid_key')
  rejet.options += possibles.length
  if (possibles.length > PATTERNS_VARIANTES) {
    rejet.variants = possibles.length
    return invalidePattern(rejet, 'variant_limit')
  }
  if (rejet.options > PATTERNS_OPTIONS) {
    rejet.variants = rejet.options
    return invalidePattern(rejet, 'variant_budget')
  }
  const variantes = []
  const vues = Object.create(null)
  let enStock = grille.compteur == null ? null : 0
  let quantite = null, fluide = null
  for (let v = 0; v < possibles.length; v++) {
    if (possibles[v] == null) return null
    let cle = possibles[v].what()
    let id = identifiantPattern(travail, grille, unites, cle, rejet, 'input')
    let n = Number(possibles[v].amount())
    if (id == null) return null
    if (!Number.isSafeInteger(n) || n <= 0) return invalidePattern(rejet, 'invalid_amount')
    if (quantite != null && (quantite !== n || fluide !== unites[id])) return invalidePattern(rejet, 'mixed_options')
    quantite = n
    fluide = unites[id]
    // Rhino conserve la première valeur d'une const dans cette boucle.
    let option = rejet.ref == null ? id : id + '#' + rejet.ref
    if (vues[option]) continue
    vues[option] = true
    if (!rejet.specifique && enStock != null) {
      let total = grille.compteur.get(cle)
      if (total == null || !Number.isSafeInteger(Number(total)) || Number(total) < 0
          || !Number.isSafeInteger(enStock + Number(total))) enStock = null
      else enStock += Number(total)
    }
    variantes.push(rejet.ref == null ? id : [id, rejet.ref])
  }
  const multiplicateur = Number(entree.getMultiplier())
  if (!Number.isSafeInteger(multiplicateur) || multiplicateur <= 0
      || !Number.isSafeInteger(quantite * multiplicateur)) return invalidePattern(rejet, 'invalid_amount')
  if (enStock == null) travail.stockPartiel = true
  return [variantes, quantite * multiplicateur, enStock]
}

// Dédupliquer seulement sur une même grille. La quantité en cache est propre à celle-ci.
function ajouterPattern(travail, details, g, index, rejet) {
  const grille = travail.grilles[g]
  const p = {}
  const definition = details.getDefinition()
  const type = definition == null ? '' : str(definition.getId())
  if (type !== '') p.d = type
  if (definition != null) {
    let tag = definition.getTag()
    if (tag != null && contientCle(tag, 'recipe')) {
      let r = texteNbt(tag, 'recipe')
      if (idPatternValide(r)) {
        p.r = r
        rejet.r = r
      }
    }
  }
  const entrees = details.getInputs()
  const sorties = details.getOutputs()
  if (entrees == null || entrees.length === 0 || entrees.length > PATTERNS_ENTREES) return invalidePattern(rejet, 'input_count')
  if (sorties == null || sorties.length === 0 || sorties.length > PATTERNS_SORTIES) return invalidePattern(rejet, 'output_count')
  // Ne publier aucune unité ni priorité de stock d'un pattern rejeté en cours de lecture.
  const unites = Object.create(null)
  const lignes = []
  let signature = g + '|' + type + '|' + (p.r || '') + '|'
  for (let k = 0; k < entrees.length; k++) {
    let ligne = entreePattern(travail, grille, entrees[k], unites, rejet)
    if (ligne == null) return false
    lignes.push(ligne)
    signature += ligne[0].join(',') + 'x' + ligne[1] + ';'
  }
  const produits = []
  for (let k = 0; k < sorties.length; k++) {
    if (sorties[k] == null) return false
    let id = identifiantPattern(travail, grille, unites, sorties[k].what(), rejet, 'output')
    let n = Number(sorties[k].amount())
    if (id == null) return false
    if (!Number.isSafeInteger(n) || n <= 0) return invalidePattern(rejet, 'invalid_amount')
    produits.push([rejet.ref == null ? id : [id, rejet.ref], n])
  }
  if (rejet.specifique) {
    // Garder les occurrences entières, sans association par le seul ID ni crédit de stock.
    if (!travail.specifiques) travail.specifiques = []
    if (travail.specifiques.length >= PATTERNS_SPECIFIQUES) return invalidePattern(rejet, 'pattern_limit')
    p.i = lignes.map(l => [l[0], l[1]])
    p.o = produits
    p.provider = index
    p.index = rejet.i
    p.fluides = Object.keys(unites).filter(id => unites[id])
    let taille = longueur(JSON.stringify(p))
    if (travail.octetsPatterns + taille > TAILLE_MAX) return invalidePattern(rejet, 'payload_limit')
    travail.octetsPatterns += taille
    travail.specifiques.push(p)
    return true
  }
  p.i = lignes
  p.o = produits
  signature += '=>' + JSON.stringify(produits)
  let deja = travail.signatures[signature]
  if (deja == null) {
    if (travail.patterns.length >= PATTERNS_MAX) return invalidePattern(rejet, 'pattern_limit')
    // Borne aussi la mémoire intermédiaire si des milliers de recettes ont 512 options.
    if (travail.octetsPatterns + longueur(signature) > TAILLE_MAX) return invalidePattern(rejet, 'payload_limit')
    travail.octetsPatterns += longueur(signature)
    Object.keys(unites).forEach(function (id) {
      travail.utilises[id] = true
      if (unites[id]) travail.fluides[id] = true
    })
    deja = travail.patterns.length
    travail.signatures[signature] = deja
    p.pv = []
    travail.patterns.push(p)
    travail.occurrences.push(Object.create(null))
  }
  const pv = travail.patterns[deja].pv
  if (pv.indexOf(index) < 0) {
    if (pv.length >= 16) return invalidePattern(rejet, 'provider_limit')
    pv.push(index)
    travail.occurrences[deja][index] = { n: 0, indices: [] }
    if (grille.clesCpu != null && grille.clesCpu.length) {
      try { indexerInsertionsMe(travail, grille, index, lignes, produits) }
      catch (e) { travail.portsPartiels = true }
    }
  } else travail.providers[index].doublons++
  let occur = travail.occurrences[deja][index]
  occur.n++
  if (occur.indices.length < 32) occur.indices.push(rejet.i)
  return true
}

// i désigne le rang dans getAvailablePatterns(), jamais un numéro de case physique.
function noterRejetPattern(travail, index, rejet) {
  let provider = travail.providers[index]
  provider.omis += rejet.n || 1
  travail.omis += rejet.n || 1
  travail.tronque = true
  travail.stockPartiel = true
  if (rejet.i != null && provider.rejets.length < 32 && travail.rejets < PATTERNS_REJETS) {
    provider.rejets.push({ i: rejet.i, code: rejet.code, r: rejet.r, variants: rejet.variants })
    travail.rejets++
  }
}

function occurrencePattern(travail) {
  const lot = travail.lot
  const i = lot.i++
  const rejet = { i: i, code: 'invalid_pattern', options: 0 }
  if (lot.i >= lot.details.length) travail.lot = null
  try {
    let details = lot.details[i]
    if (details != null && ajouterPattern(travail, details, lot.g, lot.index, rejet)) return
  } catch (e) {
    rejet.code = 'read_error'
    noterErreurServeur('pattern', e)
  }
  noterRejetPattern(travail, lot.index, rejet)
}

// Recontrôler le budget de tick entre deux occurrences, même sur les grands providers.
function etapeProvider(travail) {
  if (travail.lot != null) return occurrencePattern(travail)
  if (travail.candidat >= travail.candidats.length) {
    travail.etape = 'stock'
    travail.grille = 0
    return
  }
  let candidat = travail.candidats[travail.candidat++]
  let provider = candidat[0], g = candidat[1]
  try {
    let lieu = lieuProvider(provider)
    if (!accesProvider(travail, provider, lieu, g)) {
      travail.masques++
      return
    }
    let details = patternsDuProvider(provider)
    let index = travail.providers.length
    travail.providers.push(decrireProviderServeur(provider, lieu, g, details.length))
    travail.controles.push({ provider: provider, lieu: lieu, g: g })
    travail.grilles[g].providers++
    if (details.length) travail.lot = { i: 0, details: details, g: g, index: index }
  } catch (e) {
    noterErreurServeur('provider', e)
  }
}

// Deux AEKey distinctes peuvent avoir le même identifiant (objet et fluide, ou variantes NBT).
// Ne jamais additionner des unités différentes ou publier le NBT pour tenter de les départager.
function etapeStock(travail) {
  if (travail.grille >= travail.grilles.length) {
    travail.etape = 'ports'
    return
  }
  let grille = travail.grilles[travail.grille]
  if (grille.total == null) {
    grille.total = Object.create(null)
    grille.ambigus = Object.create(null)
    grille.fluides = Object.create(null)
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
    if (!idPatternValide(id)) { travail.stockPartiel = true; continue }
    let fluide = estFluide(cle)
    if (grille.ambigus[id]) continue
    if (grille.total[id] != null || !Number.isSafeInteger(n)
        || !cleSimple(cle)
        || travail.utilises[id] && !!travail.fluides[id] !== fluide) {
      grille.ambigus[id] = true
      delete grille.total[id]
      continue
    }
    if (fluide) grille.fluides[id] = true
    grille.total[id] = n
  }
  if (grille.cle >= grille.nbCles) {
    grille.cles = null
    grille.compteur = null
    // Terminer chaque grille avant de passer à la suivante. Ne pas conserver ni
    // retrier jusqu'à seize inventaires complets à chaque essai d'envoi.
    grille.stock = stockUtileServeur(travail, grille)
    grille.total = null
    grille.ambigus = Object.keys(grille.ambigus)
    travail.grille++
  }
}

// Ports sur câbles et blocs pleins. Les noms personnalisés, tags et clés secondaires restent privés.
const BLOCS_PORT_ME = {
  'ae2:interface': 'interface', 'expatternprovider:ex_interface': 'interface',
  'expatternprovider:oversize_interface': 'interface',
  'ae2:pattern_provider': 'provider', 'expatternprovider:ex_pattern_provider': 'provider'
}

const TYPES_PORT_ME = {
  'ae2:cable_pattern_provider': 'provider', 'expatternprovider:ex_pattern_provider_part': 'provider',
  'ae2:cable_interface': 'interface', 'expatternprovider:ex_interface_part': 'interface',
  'ae2:storage_bus': 'storage', 'ae2:import_bus': 'import', 'ae2:export_bus': 'export',
  'expatternprovider:ex_import_bus_part': 'import', 'expatternprovider:ex_export_bus_part': 'export'
}
let reglagesPortMe = null, cartesPortMe = null

// Conserver uniquement les entrées simples déjà réservées sur la même grille, pour des
// sorties encore prévues. Ce rapprochement ne prouve pas le choix du provider par le CPU.
function indexerInsertionsMe(travail, grille, index, lignes, produits) {
  let pv = travail.providers[index]
  if (!pv.face || (TYPES_PORT_ME[pv.b] || BLOCS_PORT_ME[pv.b]) !== 'provider' || !grille.sortiesCpu) return
  let utile = produits.some(function (s) {
    return grille.sortiesCpu[s[0]] === (travail.fluides[s[0]] ? 'mB' : 'item')
  })
  if (!utile) return
  if (!grille.sondes) grille.sondes = Object.create(null)
  let face = pv.p.join(',') + pv.face
  let sondes = grille.sondes[face] || (grille.sondes[face] = [])
  for (let i = 0; i < grille.clesCpu.length && sondes.length < 8; i++) {
    let c = grille.clesCpu[i]
    if (sondes.indexOf(c) < 0 && c.unite === (travail.fluides[c.id] ? 'mB' : 'item')
        && lignes.some(function (e) { return e[0].indexOf(c.id) >= 0 })) sondes.push(c)
  }
}

function optionPortMe(lire) {
  try { return lire() } catch (e) { return undefined }
}

function reglagePortMe(part, nom) {
  return optionPortMe(function () {
    if (reglagesPortMe == null) reglagesPortMe = Java.loadClass('appeng.api.config.Settings')
    return str(part.getConfigManager().getSetting(reglagesPortMe[nom]).name())
  })
}

function cartesDuPortMe(part, nom) {
  return optionPortMe(function () {
    if (cartesPortMe == null) cartesPortMe = Java.loadClass('appeng.core.definitions.AEItems')
    let n = part.getInstalledUpgrades(cartesPortMe[nom])
    return Number.isSafeInteger(n) && n >= 0 ? n : undefined
  })
}

function inventairePortMe(port, filtre, inventaire, cases) {
  let champ = filtre ? 'filter_partial' : 'contents_partial'
  port[champ] = true
  if (inventaire == null) return
  let n = inventaire.size()
  if (!Number.isSafeInteger(n) || n < 0) return
  let fin = cases == null ? n : Math.min(n, cases)
  let partiel = fin > 128
  let lignes = []
  for (let i = 0; i < Math.min(fin, 128); i++) {
    let pile = inventaire.getStack(i)
    if (pile == null) continue
    let cle = pile.what(), q = pile.amount()
    // Un filtre CONFIG_TYPES utilise 0 (aucune consigne de quantité).
    if (!cleSimple(cle) || !Number.isSafeInteger(q) || q < (filtre ? 0 : 1)) {
      partiel = true
      continue
    }
    let id = str(cle.getId())
    if (!idPatternValide(id)) { partiel = true; continue }
    if (lignes.length >= (filtre ? 32 : 16)) { partiel = true; break }
    lignes.push({ item: id, unit: estFluide(cle) ? 'mB' : 'item', amount: q })
  }
  port[filtre ? 'filters' : 'contents'] = lignes
  port[champ] = partiel
}

function configurerPortMe(port, part) {
  let config = {}
  port.config = config
  if (port.kind === 'provider') {
    let logique = part.getLogic()
    // isBusy() interroge la présence d'envois dans sendList. Le contenu lisible
    // ici est le tampon des retours, jamais la liste privée des envois.
    config.send_pending = optionPortMe(() => logique.isBusy())
    config.blocking = optionPortMe(() => logique.isBlocking())
    config.blocking_mode = optionPortMe(() => str(logique.getBlockingMode().name()))
    config.lock_mode = reglagePortMe(logique, 'LOCK_CRAFTING_MODE')
    // Un verrou piloté par redstone peut interroger les blocs voisins. Ne pas le forcer.
    if (['NONE', 'LOCK_UNTIL_PULSE', 'LOCK_UNTIL_RESULT'].indexOf(config.lock_mode) >= 0) {
      config.lock = optionPortMe(() => str(logique.getCraftingLockedReason().name()))
    }
    inventairePortMe(port, false, optionPortMe(() => logique.getReturnInv()))
    return
  }
  if (port.kind === 'interface') {
    let logique = part.getInterfaceLogic()
    inventairePortMe(port, false, optionPortMe(() => logique.getStorage()))
    inventairePortMe(port, true, optionPortMe(() => logique.getConfig()))
    return
  }
  if (port.kind === 'storage') {
    config.access = reglagePortMe(part, 'ACCESS')
    config.storage_filter = reglagePortMe(part, 'STORAGE_FILTER')
    let extraction = reglagePortMe(part, 'FILTER_ON_EXTRACT')
    if (extraction === 'YES' || extraction === 'NO') config.filter_on_extract = extraction === 'YES'
    config.priority = optionPortMe(() => part.getPriority())
  } else config.redstone = reglagePortMe(part, 'REDSTONE_CONTROLLED')
  let flou = cartesDuPortMe(part, 'FUZZY_CARD')
  if (flou != null) config.fuzzy = flou > 0
  if (flou > 0) config.fuzzy_mode = reglagePortMe(part, 'FUZZY_MODE')
  let inverse = port.kind === 'export' ? 0 : cartesDuPortMe(part, 'INVERTER_CARD')
  if (inverse != null) port.mode = inverse > 0 ? 'exclude' : 'include'
  // AE2 15.4.10-cosmolite.36, StorageBusPart.createFilter et IOBusPart.availableSlots.
  let cartes = cartesDuPortMe(part, 'CAPACITY_CARD')
  inventairePortMe(port, true, optionPortMe(() => part.getConfig()), cartes == null ? 18 : 18 + 9 * cartes)
  if (cartes == null || flou == null || inverse == null) port.filter_partial = true
}

// Uniquement les entrées GT locales autorisées. Le chemin natif de PatternProviderLogic
// simule une clé à la fois. Un refus ne prouve ni le remplissage ni la cause du refus.
let typesSondeMe = null
function adaptateurPortMe(level, source, cible, cote) {
  if (typesSondeMe == null) {
    typesSondeMe = {
      cible: Java.loadClass('appeng.helpers.patternprovider.PatternProviderTarget'),
      origine: Java.loadClass('appeng.api.networking.security.IActionSource'),
      action: Java.loadClass('appeng.api.config.Actionable').SIMULATE
    }
  }
  if (typesSondeMe.action == null) return null
  return typesSondeMe.cible.get(level, cible.pos, cible.entite, cote, typesSondeMe.origine.ofMachine(source))
}

function capacitesPortMe(port, cible, cote, grille, level, source) {
  if (CapacitesForge == null) CapacitesForge = Java.loadClass('net.minecraftforge.common.capabilities.ForgeCapabilities')
  for (let type of ['item', 'fluid']) {
    let cap = type === 'item' ? CapacitesForge.ITEM_HANDLER : CapacitesForge.FLUID_HANDLER
    if (cap == null) continue
    let resultat = optionPortMe(() => cible.entite.getCapability(cap, cote).orElse(null))
    if (resultat === undefined) continue
    if (!port.accepts) port.accepts = {}
    port.accepts[type] = resultat != null
  }
  if (port.kind !== 'provider' || !grille.sondes
      || !/^gtceu:(?:ulv|lv|mv|hv|ev|iv|luv|zpm|uv|uhv|uev|uiv|uxv|opv|max)_input_(bus|hatch(_[0-9]+x)?)$/.test(cible.b)) return
  let sondes = grille.sondes[port.p.join(',') + port.face]
  if (!sondes || !sondes.length) return
  let adaptateur = adaptateurPortMe(level, source, cible, cote)
  if (adaptateur == null) return
  let debut = Date.now()
  for (let j = 0; j < sondes.length && (j === 0 || Date.now() - debut < PATTERNS_BUDGET_MS); j++) {
    let c = sondes[j]
    if (!port.accepts || port.accepts[c.unite === 'mB' ? 'fluid' : 'item'] !== true) continue
    let q = optionPortMe(() => adaptateur.insert(c.cle, 1, typesSondeMe.action))
    if (q !== 0 && q !== 1) continue
    if (!port.probes) port.probes = []
    port.probes.push({ item: c.id, unit: c.unite, accepted: q === 1 })
  }
}

function ciblePortMe(travail, pos) {
  if (!positionChargee(travail, pos) || travail.autorise(pos) !== true) return null
  let bloc = travail.joueur.level.getBlock(pos)
  let entite = bloc.entity, machine = null
  if (entite != null && typeof entite.getMetaMachine == 'function') {
    machine = entite.getMetaMachine()
    if (machine == null || droitMachine(travail.joueur, machine) !== true) return null
  }
  let b = str(bloc.id)
  if (!idPatternValide(b)) return null
  return { pos: pos, b: b, entite: entite, machine: machine }
}

function memeCiblePortMe(travail, avant) {
  try {
    let cible = ciblePortMe(travail, avant.pos)
    return cible != null && avant.b === cible.b
      && (avant.entite == null ? cible.entite == null : avant.entite.equals(cible.entite))
      && (avant.machine == null ? cible.machine == null : avant.machine.equals(cible.machine))
  } catch (e) { return false }
}

function verifierPortMe(travail, controle) {
  try {
    let grille = travail.grilles[controle.g].g, entite = controle.entite
    if (!grille.equals(grilleDe(travail, entite))) return false
    let bloc = travail.joueur.level.getBlock(controle.pos)
    if (!entite.equals(bloc.entity)) return false
    if (controle.bloc != null) {
      if (controle.bloc !== str(bloc.id) || !grille.equals(entite.getMainNode().getGrid())) return false
      if (BLOCS_PORT_ME[controle.bloc] === 'provider' && rangCibleMe(entite) !== controle.rang) return false
    } else {
      let part = entite.getPart(controle.cote)
      if (!controle.part.equals(part) || !grille.equals(part.getGridNode().getGrid())) return false
    }
    return controle.cible == null || memeCiblePortMe(travail, controle.cible)
  } catch (e) { return false }
}

// Une interface pleine n'a pas de sens de sortie, un provider peut avoir plusieurs cibles.
// Dans ces deux cas, conserver le réseau et le tampon locaux, sans inspecter un voisin arbitraire.
function releverPortMe(travail, source, controle, b, type, i, actif) {
  let g = controle.g, pos = controle.pos
  let port = { p: coordonnees(pos), face: i < 0 ? 'block' : FACES[i], b: b, g: g, kind: type,
    node_authorized: true, sample_ms: Date.now(), active: actif }
  try { configurerPortMe(port, source) } catch (e) { travail.portsPartiels = true }
  if (i >= 0) {
    let dirs = directions()
    let cible = optionPortMe(() => ciblePortMe(travail, pos.relative(dirs[i])))
    if (cible == null) travail.portsPartiels = true
    else {
      controle.cible = cible
      port.target = { p: coordonnees(cible.pos), b: cible.b, node_authorized: true }
      if (cible.machine != null) {
        // FACES est organisé en paires de directions opposées.
        optionPortMe(() => capacitesPortMe(port, cible, dirs[i ^ 1], travail.grilles[g], travail.joueur.level, source))
      }
    }
  }
  ajouterPortMe(travail, port, controle)
}

function collecterPortsMe(travail, entite, g) {
  let grille = travail.grilles[g]
  if (!grille.g.equals(grilleDe(travail, entite))) { travail.portsPartiels = true; return }
  let pos = positionEntite(entite)
  let bloc = travail.joueur.level.getBlock(pos)
  if (!entite.equals(bloc.entity)) { travail.portsPartiels = true; return }
  if (typeof entite.getPart !== 'function') {
    let id = str(bloc.id), genre = BLOCS_PORT_ME[id]
    if (!genre) return
    if (!grille.g.equals(entite.getMainNode().getGrid())) { travail.portsPartiels = true; return }
    let rang = genre === 'provider' ? rangCibleMe(entite) : -1
    let preuve = { entite: entite, pos: pos, g: g, bloc: id, rang: rang }
    releverPortMe(travail, entite, preuve, id, genre, rang, optionPortMe(() => entite.getMainNode().isActive()))
    return
  }
  let dirs = directions()
  for (let i = 0; i < dirs.length; i++) {
    try {
      let part = entite.getPart(dirs[i])
      if (part == null) continue
      let b = idObjet(part.getPartItem()), type = TYPES_PORT_ME[b]
      if (!type) continue
      if (!grille.g.equals(part.getGridNode().getGrid())) { travail.portsPartiels = true; continue }
      let controle = { entite: entite, pos: pos, cote: dirs[i], part: part, g: g }
      releverPortMe(travail, part, controle, b, type, i, optionPortMe(() => part.isActive()))
    } catch (e) { travail.portsPartiels = true }
  }
}

// Preuve locale à cette grille, cette connexion et cette face. La conserver
// uniquement si ce port figure dans la trame envoyée, après contrôle des droits.
function preuvePortMe(grille, ligne, controle) {
  if (grille == null || grille.suivi == null) return null
  try {
    let objet = controle.part == null ? controle.entite : controle.part
    let cle = ligne.p.join(',') + '/' + ligne.face + '/' + ligne.b
    let ancien = grille.ancienne == null ? null : grille.ancienne.ports[cle]
    let preuve = memeObjet(ancien, objet) ? ancien : preuveObjet(objet)
    if (preuve == null) return null
    ligne.port_epoch = preuve.numero
    return { cle: cle, preuve: preuve }
  } catch (e) { return null }
}

// Les observations de faces sont complémentaires. Une lacune sur les ports
// n'interrompt pas l'historique des CPU autorisés. Un retrait de droit, si.
function ajouterPortMe(travail, ligne, controle) {
  if (travail.portsSatures) return false
  let preuve = preuvePortMe(travail.grilles[ligne.g], ligne, controle)
  let taille = octetsUtf(JSON.stringify(ligne)) + 1
  if (controle == null || travail.ports.length >= PATTERNS_PORTS_MAX
      || travail.octetsPorts + taille > PATTERNS_PORTS_OCTETS) {
    travail.portsPartiels = true
    travail.portsSatures = true
    return false
  }
  travail.octetsPorts += taille
  travail.ports.push(ligne)
  if (travail.preuvesPorts != null) travail.preuvesPorts.push({ taille: taille, memo: preuve })
  travail.controles.push({ port: controle })
  return true
}

function etapePorts(travail) {
  if (travail.portsSatures || travail.hote >= travail.hotes.length) {
    travail.etape = 'controle'
    return
  }
  let hote = travail.hotes[travail.hote++]
  // La collecte revalide l'entité, les droits et la grille avant de lire les parts.
  try { collecterPortsMe(travail, hote.entite, hote.g) }
  catch (e) { travail.portsPartiels = true }
}

// Les objets des patterns d'abord, puis les plus gros stocks (64 et plus).
function stockUtileServeur(travail, grille) {
  const resultat = {}
  const total = grille.total
  const ids = Object.keys(total)
  const gros = []
  let nombre = 0
  for (let i = 0; i < ids.length; i++) {
    let n = total[ids[i]]
    if (travail.utilises[ids[i]]) {
      if (nombre >= PATTERNS_STOCK_MAX) { travail.stockPartiel = true; break }
      resultat[ids[i]] = n
      nombre++
    } else if (n >= PATTERNS_STOCK_UTILE) gros.push(ids[i])
  }
  if (nombre + gros.length > PATTERNS_STOCK_MAX) {
    travail.stockPartiel = true
    gros.sort(function (a, b) { return total[b] - total[a] })
  }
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
    let stock = grille.stock
    if (!grosStocks) {
      stock = {}
      Object.keys(grille.stock).forEach(function (id) {
        if (travail.utilises[id]) stock[id] = grille.stock[id]
      })
    }
    let ambigus = grille.ambigus
    reseaux.push({
      node_authorized: true, p: grille.p, noeuds: grille.taille, providers: grille.providers,
      grid_epoch: grille.suivi == null ? undefined : grille.suivi.grille.numero,
      cpus: grille.cpus, cpus_partial: !!grille.cpusPartial,
      stock: stock, stock_ambigu: ambigus.slice(0, 64), stock_ambigu_total: ambigus.length,
      stock_fluides: Object.keys(stock).filter(function (id) { return grille.fluides[id] })
    })
  }
  return reseaux
}

// Sans ce témoin le client continuerait à exploiter le précédent relevé autorisé.
// Reconstruire entièrement la trame : ni position, ni historique, ni erreur du scan.
function refuserPatterns(joueur, demande) {
  const t = Date.now()
  const json = JSON.stringify({
    v: 1, version_serveur: VERSION_SERVEUR, n: demande.n, debut: demande.debut || t,
    t: t, dimension: demande.dimension, droits_indisponibles: true, masques: 1,
    tronque: true, stock_partiel: true, reseaux: [], providers: [], patterns: [], fluides: [], erreurs: []
  })
  joueur.sendData('assistant_ia_patterns', { n: 1, p0: json })
}

function envoyerPatterns(joueur, travail) {
  for (let i = 0; i < travail.grilles.length; i++) {
    let grille = travail.grilles[i]
    let maintenant = grilleDe(travail, grille.acces)
    if (maintenant == null || !grille.g.equals(maintenant)
        || coordonnees(positionEntite(grille.acces)).join(',') !== grille.p.join(',')) {
      return refuserPatterns(joueur, travail)
    }
  }
  const cpusComplets = travail.grilles.length > 0 && !travail.grillesPartielles
    && !travail.masques && !erreursServeur.length
    && travail.grilles.every(function (g) { return g.cpus != null && !g.cpusPartial })
  let patterns = travail.patterns
  let detailsRetires = false
  let grosStocks = true
  let json = ''
  let detailsCpu = true
  for (let essai = 0; essai < 10; essai++) {
    json = JSON.stringify({
      v: 1, version_serveur: VERSION_SERVEUR, n: travail.n, debut: travail.debut,
      t: Date.now(), dimension: travail.dimension, joueur: travail.centre,
      grid_scan: { seen: travail.grilles.length, limited: !!travail.depassementGrilles },
      specific_patterns: travail.specifiques || [],
      ports: travail.ports, ports_partial: travail.portsPartiels || travail.refusAcces,
      reseaux: reseauxPatterns(travail, grosStocks), providers: travail.providers,
      pattern_format: 2, cpu_survey_complete: cpusComplets,
      patterns: patterns, patterns_omis: travail.omis, fluides: Object.keys(travail.fluides), masques: travail.masques,
      tronque: travail.tronque, stock_partiel: travail.stockPartiel, erreurs: erreursServeur
    })
    if (dansLimite(json)) break
    // Garder les compteurs du CPU avant les ports et les gros stocks facultatifs.
    if (travail.ports.length) {
      // Ne couper que le suffixe nécessaire, jamais une ligne ou ses filtres.
      // La mesure exacte en UTF modifié tient compte des noms non ASCII.
      let excedent = longueur(json) - TAILLE_MAX
      if (excedent < travail.octetsPorts) excedent = octetsUtf(json) - TAILLE_MAX
      while (excedent > 0 && travail.ports.length) {
        travail.ports.pop()
        excedent -= travail.preuvesPorts.pop().taille
      }
      travail.portsPartiels = true
      continue
    }
    if (grosStocks) {
      travail.stockPartiel = true
      grosStocks = false
      continue
    }
    if (detailsCpu) {
      detailsCpu = false
      let retire = false
      travail.grilles.forEach(function (g) {
        if (g.cpus) g.cpus.forEach(function (cpu) {
          if (cpu.job && cpu.job.crafting_status) {
            delete cpu.job.crafting_status
            retire = true
          }
        })
      })
      if (retire) continue
    }
    if (travail.specifiques && travail.specifiques.length) {
      let reste = Math.max(2048, longueur(json) - TAILLE_MAX + 2048)
      while (travail.specifiques.length && reste > 0) {
        let carte = travail.specifiques.pop()
        reste -= longueur(JSON.stringify(carte))
        noterRejetPattern(travail, carte.provider, { i: carte.index, r: carte.r, code: 'payload_limit' })
      }
      continue
    }
    if (patterns.length) {
      // Les associations supprimées sont des occurrences, même avec plusieurs providers.
      // Retirer d'abord les détails facultatifs. Ne jamais couper une entrée de recette.
      if (travail.rejets > 32 && !detailsRetires) {
        detailsRetires = true
        travail.providers.forEach(function (p) { p.rejets = [] })
        travail.rejets = 0
        continue
      }
      let reste = Math.max(2048, longueur(json) - TAILLE_MAX + 2048)
      while (patterns.length && reste > 0) {
        let p = patterns.pop(), occurrences = travail.occurrences.pop()
        reste -= longueur(JSON.stringify(p))
        for (let j = 0; j < p.pv.length; j++) {
          let index = p.pv[j], occur = occurrences[index]
          travail.providers[index].doublons -= occur.n - 1
          for (let k = 0; k < occur.indices.length; k++) {
            noterRejetPattern(travail, index, { i: occur.indices[k], code: 'payload_limit' })
          }
          if (occur.n > occur.indices.length) noterRejetPattern(travail, index, { n: occur.n - occur.indices.length })
        }
      }
      let gardes = Object.create(null)
      patterns.forEach(function (p) {
        p.i.forEach(function (ligne) { ligne[0].forEach(function (id) { gardes[id] = true }) })
        p.o.forEach(function (ligne) { gardes[ligne[0]] = true })
      })
      travail.utilises = gardes
      Object.keys(travail.fluides).forEach(function (id) { if (!gardes[id]) delete travail.fluides[id] })
      travail.tronque = true
    } else break
  }
  if (!dansLimite(json)) return refuserPatterns(joueur, travail)
  const data = {}
  let parties = 0
  for (let i = 0; i < longueur(json); i += TAILLE_PARTIE) {
    data['p' + parties] = json.substring(i, Math.min(i + TAILLE_PARTIE, longueur(json)))
    parties++
  }
  data.n = parties
  joueur.sendData('assistant_ia_patterns', data)
  if (travail.suivi != null) {
    for (let i = 0; i < travail.ports.length; i++) {
      let memo = travail.preuvesPorts[i].memo
      if (memo != null) travail.grilles[travail.ports[i].g].suivi.ports[memo.cle] = memo.preuve
    }
    travail.suivi.grilles = travail.grilles.filter(g => g.suivi != null).map(g => g.suivi)
  }
}

NetworkEvents.dataReceived('assistant_ia_patterns', function (event) {
  essayerServeur('demande de patterns', function () {
    const d = event.data
    const nom = str(event.player.getName().getString())
    demandesPatterns[nom] = { n: entierDe(d, 'n'), dimension: texteNbt(d, 'dimension'), joueur: event.player }
  })
})

// Repasser sur les droits individuels après la lecture du stock, par pas soumis au même budget.
// Au premier retrait, abandonner toute la trame, y compris les agrégats qui en dépendent.
function etapeControle(travail) {
  if (travail.controle >= travail.controles.length) {
    travail.etape = 'fin'
    return
  }
  const c = travail.controles[travail.controle++]
  if (c.port != null) {
    if (verifierPortMe(travail, c.port) !== true) travail.etape = 'refus'
  } else if (c.cpu != null) {
    if (accesCpu(travail, c.grille, c.cpu) == null) travail.etape = 'refus'
  } else if (!accesProvider(travail, c.provider, c.lieu, c.g)) {
    travail.etape = 'refus'
  }
}

function avancerPatterns(travail) {
  if (travail.etape === 'chunks') etapeChunks(travail)
  else if (travail.etape === 'classes') etapeClasses(travail)
  else if (travail.etape === 'providers') etapeProvider(travail)
  else if (travail.etape === 'stock') etapeStock(travail)
  else if (travail.etape === 'ports') etapePorts(travail)
  else if (travail.etape === 'controle') etapeControle(travail)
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
    if (!memeJoueur(joueur, demande.joueur) || str(joueur.level.dimension) !== demande.dimension) return
    travailPatterns = commencerPatterns(joueur, demande, nom)
    if (travailPatterns == null) return refuserPatterns(joueur, demande)
  }
  const travail = travailPatterns
  const joueur = joueurNomme(serveur, travail.nom)
  if (!memeJoueur(joueur, travail.joueur) || str(joueur.level.dimension) !== travail.dimension) {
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
      travail.etape = 'refus'
    }
    if (travail.etape === 'refus') break
  }
  travailPatterns = null
  if (travail.etape === 'refus' || travail.grilles.length === 0 && travail.refusAcces) {
    return refuserPatterns(joueur, travail)
  }
  // Voisinage vide sans refus : comportement historique, aucune réponse.
  if (travail.grilles.length > 0) envoyerPatterns(joueur, travail)
}

ServerEvents.tick(function (event) {
  releveServeur(travailPatterns, 'patterns', function () { tickPatterns(event.server) })
})
