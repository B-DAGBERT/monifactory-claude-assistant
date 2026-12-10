"""Branch readings from the optional KubeJS server, using the same interfaces as the pack."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "serveur/assistant_ia_serveur.js"


class VisualIndicatorTests(unittest.TestCase):
    def test_ae2_connections_and_cable_blocks_report_their_own_load(self):
        source = (
            SCRIPT.read_text()
            .split("function retenirRepere(", 1)[1]
            .split("function decrireBloc(", 1)[0]
        )
        harness = """
const assert = require('node:assert/strict')
const str = String
const liste = Array.from
class Bus {}
class Cable {}
class Wire {}
let directions = ['north','south','west','east'].map(name=>({name,toString(){return name}}))
directions.forEach((face,i)=>face.opposite=directions[i^1])
// GregTech cables index the six directions in Java order: down, up, north, south, west, east.
const SIX = ['down','up','north','south','west','east'].map(name=>({name,toString(){return name}}))
const typesVisuels = () => ({bus:Bus,cable:Cable,fil:Wire,directions:SIX,gt:{V:[8,32,512],VN:['ULV','LV','HV']}})
let player={x:0,y:0,z:0}, info={b:'sample',p:[0,0,0]}, trame
let droits = () => true
let pos = { relative: face=>face }
function relever(be,level){
  trame = {choix:['AE2','CABLES'], lignes:[]}
  visuelsBloc(trame,{entity:be,pos,level},info,null,droits,player)
  return Object.fromEntries(trame.lignes.map(({champs})=>[champs[5],champs[6]]))
}
let bus = new Bus(), cable = new Cable()
let valeurs = [6,2,4]
let actives=directions.slice(0,3)
let liens = {size:()=>actives.length,keySet:()=>actives,get:face=>{
  const i=directions.indexOf(face)
  return {getOtherSide:()=>({getOwner:()=>new Cable(),getMaxChannels:()=>i===2?8:32}),
          getUsedChannels:()=>valeurs[i]}
}}
let node={hasGridBooted:()=>true,getInWorldConnections:()=>liens,getMaxChannels:()=>32}
bus.getPart=()=>cable;cable.getGridNode=()=>node
assert.deepEqual(relever(bus),{north:'6/32',south:'2/32',west:'4/8'})
valeurs[0]++;droits=face=>face.name!=='south'
assert.deepEqual(relever(bus),{north:'7/32',west:'4/8'})
droits=()=>true
for (const faces of [[],[0],[0,1],[0,2]]) {
  actives=faces.map(i=>directions[i])
  assert.deepEqual(relever(bus),Object.fromEntries(faces.map(i=>[directions[i].name,valeurs[i]+'/'+(i===2?8:32)])))
}
// One label per GregTech cable block, with the block's own load. Reading a neighbour fails.
const isole = {isLoaded:()=>{throw new Error('neighbour read')}, getBlock:()=>{throw new Error('neighbour read')}}
function fil(a,cuivre,...faces){
  let masque = 0
  for (const f of faces) masque |= 1 << SIX.findIndex(d=>d.name===f)
  return Object.assign(new Wire(), {getConnections:()=>masque, getAverageAmperage:()=>a,
    getMaxAmperage:()=>cuivre?1:2, getMaxVoltage:()=>cuivre?8:32})
}
function bloc(be){
  trame = {choix:['CABLES'], lignes:[]}
  visuelsBloc(trame,{entity:be,pos,level:isole},{b:'etain',p:[1,2,3]},null,droits,player)
  return trame.lignes.map(({champs})=>champs.join(' '))
}
assert.deepEqual(bloc(fil(1.5,false,'west','east')), ['1 2 3 etain CABLES west 1,5/2 A LV 48'])
// A machine on a side keeps the axis and blocks its face. A junction shows everything crossing it.
assert.deepEqual(bloc(fil(3,false,'north','west','east')), ['1 2 3 etain CABLES west 3/2 A LV 52'])
assert.deepEqual(bloc(fil(2.25,false,'south','west','east')), ['1 2 3 etain CABLES west 2,25/2 A LV 56'])
// Elbow, end and vertical cable: a straight connection first, else the first one.
assert.deepEqual(bloc(fil(1,false,'south','east')), ['1 2 3 etain CABLES south 1/2 A LV 40'])
assert.deepEqual(bloc(fil(0,false,'east')), ['1 2 3 etain CABLES east 0/2 A LV 32'])
assert.deepEqual(bloc(fil(1,false,'down','up')), ['1 2 3 etain CABLES down 1/2 A LV 3'])
// A lone block stands up. Another cable type keeps its own limit and tier.
assert.deepEqual(bloc(fil(0.004,true)), ['1 2 3 etain CABLES up <0,01/1 A ULV 0'])
// Beyond 32 blocks, no label.
player={x:40,y:2,z:3}
assert.deepEqual(bloc(fil(1,false,'west','east')), [])
"""
        result = subprocess.run(
            ["node", "-"],
            input="function retenirRepere(" + source + harness,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wiremills_and_controller_hatch_access_through_transport(self):
        self.transport("wire")

    def test_each_enabled_cause_in_both_recipe_orders(self):
        self.transport("alerts")

    def test_closest_of_181_and_empty_packet(self):
        self.transport("count")

    def test_closest_that_fit_character_budget(self):
        self.transport("chars")

    def transport(self, case):
        result = subprocess.run(
            ["node", "tests/visual_transport.cjs", case], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
