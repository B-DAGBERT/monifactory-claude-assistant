"""Contrat Rhino du complément de catalogue GT, sans altérer la ligne EMI existante."""

import subprocess
import unittest
from pathlib import Path


class ExportTests(unittest.TestCase):
    def test_details_in_generation(self):
        src = (Path(__file__).parents[1] / "jeu/assistant_ia.js").read_text()
        functions = src[
            src.index("function decrireStack") : src.index("function lancerExportRecettes")
        ]
        check = """
const assert = require("node:assert/strict")
const liste = Array.from, str = String
const premiereValeur = fs => fs[0]()
const exportRecettes = {details:{}}
const mold = {isEmpty:()=>false, getId:()=>"gtceu:mold", getAmount:()=>1,
 getChance:()=>1, getEmiStacks:()=>[mold]}
const gt = {duration:200, getInputEUt:()=>({voltage:()=>240,amperage:()=>2}),
 conditions:[{isReverse:()=>false,getType:()=>"cleanroom",getCleanroom:()=>"cleanroom"}],
 data:{getInt:()=>1800}}
gestionRecettes = {byKey:()=>({orElse:()=>gt})}
const recipe = {getInputs:()=>[],getOutputs:()=>[],getId:()=>"test:one",
 getCategory:()=>({getId:()=>"gtceu:assembler"}),getCatalysts:()=>[mold]}
const expected = "gtceu:assembler |  =>  | test:one | 200t 240EU/t"
assert.equal(decrireRecette(recipe),expected)
let d=exportRecettes.details["test:one"]
assert.deepEqual(d.catalysts,["gtceu:mold"])
assert.equal(d.amps,2)
assert.equal(d.cleanroom,true)
assert.equal(d.temperature,1800)
gt.conditions[0].isReverse=()=>true
assert.equal(decrireRecette(recipe),expected)
assert(!exportRecettes.details["test:one"].cleanroom)
gt.conditions=null
delete recipe.getCatalysts
assert.equal(decrireRecette(recipe),expected)
assert(exportRecettes.details["test:one"].partial)
"""
        subprocess.run(["node", "-e", functions + check], check=True, timeout=10)
