"""Branch readings from the optional KubeJS server, using the same interfaces as the pack."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "serveur/assistant_ia_serveur.js"


class VisualIndicatorTests(unittest.TestCase):
    def test_ae2_available_channels_and_gregtech_load(self):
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
class Controller {}
const coordonnees = p=>[p.x,0,0]
class Wire {}
let directions = ['north','south','west','east'].map(name=>({name,toString(){return name}}))
directions.forEach((face,i)=>face.opposite=directions[i^1])
// GregTech cables index the six directions in Java order: down, up, north, south, west, east.
const SIX = ['down','up','north','south','west','east'].map(name=>({name,toString(){return name}}))
const typesVisuels = () => ({bus:Bus,cable:Cable,controleur:Controller,fil:Wire,directions:SIX,gt:{V:[8,32,512],VN:['ULV','LV','HV']}})
let player={x:0,y:0,z:0}, info={b:'sample',p:[0,0,0]}, trame
let droits = () => true
let pos = { relative: face=>face }
function relever(be,level){
  trame = {choix:['AE2','CABLES'], lignes:[]}
  visuelsBloc(trame,{entity:be,pos,level},info,null,droits,player)
  return Object.fromEntries(trame.lignes.map(({champs})=>[champs[5],champs[6]]))
}
let bus = new Bus(), cable = new Cable()
let state='CONTROLLER_ONLINE', error=null, ready=true, total=16
let service={getControllerState:()=>({name:()=>state}),getAdHocNetworkError:()=>error,
  getChannelMode:()=>({getAdHocNetworkChannels:()=>total})}
function segment(max,used,parent){
  return {max,used,parent,equals(n){return this===n},getOwner:()=>new Cable(),
    getMaxChannels(){return this.max},getUsedChannels(){return this.used},
    getControllerRoute(){return {getDirection:()=>directions[0],getControllerRoute:()=>this.parent}}}
}
function position(x,face){
  return {x,face,relative:f=>position(x+(f===directions[0]?1:-1),f)}
}
pos=position(0)
let controller={getOwner:()=>new Controller(),equals:()=>false}
let trunk=segment(16,8,controller), mid=segment(16,2,trunk), node=segment(16,2,mid)
let adjacent=[mid,segment(16,1,node),segment(8,3,node)]
let actives=[directions[0]]
node.hasGridBooted=()=>ready
node.getGrid=()=>({getPathingService:()=>service})
node.getInWorldConnections=()=>({size:()=>actives.length,keySet:()=>actives,
  get:face=>({getOtherSide:()=>adjacent[directions.indexOf(face)]})})
bus.getPart=()=>cable;cable.getGridNode=()=>node
// The tip has two channels in use, but shares a trunk with six other devices.
assert.deepEqual(relever(bus),{north:'+8/16'})
trunk.used=7
assert.deepEqual(relever(bus),{north:'+9/16'})
trunk.used=16
assert.deepEqual(relever(bus),{north:'+0/16'})
trunk.used=2
assert.deepEqual(relever(bus),{north:'+14/16'})
actives=directions.slice(0,3)
assert.deepEqual(relever(bus),{north:'+14/16',south:'+14/16',west:'+5/8'})
droits=p=>p.face!==directions[1] && p.x!==2
assert.deepEqual(relever(bus),{north:'?',west:'?'})
droits=()=>true
actives=[directions[0]]
mid.parent=node
assert.deepEqual(relever(bus),{north:'?'})
mid.parent=trunk
ready=false
assert.deepEqual(relever(bus),{})
ready=true
state='NO_CONTROLLER'
node.max=64;mid.max=64
assert.deepEqual(relever(bus),{north:'+14/64'})
error='TOO_MANY_CHANNELS';node.used=0
assert.deepEqual(relever(bus),{north:'+0/64'})
state='CONTROLLER_CONFLICT'
assert.deepEqual(relever(bus),{north:'?'})
state='CONTROLLER_ONLINE'
node.max=mid.max=2147483647
assert.deepEqual(relever(bus),{north:'+∞'})
actives=[]
assert.deepEqual(relever(bus),{})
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
