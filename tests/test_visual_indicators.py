"""Branch readings from the optional KubeJS server, using the same interfaces as the pack."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "serveur/assistant_ia_serveur.js"


class VisualIndicatorTests(unittest.TestCase):
    def test_connections_report_their_own_load_and_capacity(self):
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
const typesVisuels = () => ({bus:Bus,cable:Cable,fil:Wire,directions,gt:{V:[32,512],VN:['LV','HV']}})
let ticksServeur = 0
let player={x:0,y:0,z:0}, info={b:'sample',p:[0,0,0]}, trame
let droits = () => true
let pos = { relative: face=>face }
function relever(be,level){
  let avant = trame ? trame.branches : {}
  trame = {choix:['AE2','CABLES'], lignes:[], avant, branches:{}}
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
let wire=(mask,max,v,a)=>Object.assign(new Wire(),{
  equals(other){return this===other},getConnections:()=>mask,getMaxAmperage:()=>max,
  getMaxVoltage:()=>v,getAverageAmperage:()=>a,isConnected:d=>Boolean(mask & 1<<directions.indexOf(d))
})
let jonction=wire(15,8,512,7),segments=[wire(3,8,512,6),wire(7,4,512,4),wire(12,1,32,0),null]
let level={isLoaded:()=>true,getBlock:face=>({entity:segments[directions.indexOf(face)]})}
assert.equal(relever(jonction,level).north,'?/8 A HV')
ticksServeur=20
assert.deepEqual(relever(jonction,level),{north:'6/8 A HV',south:'?/4 A HV',west:'0/1 A LV',east:'?/8 A HV'})
segments[0]=wire(3,8,512,0); ticksServeur=40
assert.equal(relever(jonction,level).north,'?/8 A HV')
for (const mask of [0,1,3,5]) {
  const cable=wire(mask,8,512,2.5)
  const faces=directions.filter(d=>cable.isConnected(d))
  segments=[null,wire(15,4,512,12),null,null]
  assert.deepEqual(relever(cable,level),Object.fromEntries(faces.map(d=>[d.name,'?/8 A HV'])))
  ticksServeur+=20
  assert.deepEqual(relever(cable,level),Object.fromEntries(faces.map(d=>[d.name,'2,5/8 A HV'])))
  droits=d=>d!==directions[0]
  assert.equal(relever(cable,level).north,undefined)
  droits=()=>true
}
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
