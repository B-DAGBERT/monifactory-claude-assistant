"""Parcours simples, rejoués sur le vrai contrôleur client et la vraie recherche Python."""

import unittest

from monifactory_assistant.game.emi_search import chest_search
from tests.scenarios.fixtures import ClientJava, ContratJava


def noeud(item, n=1, enfants=(), *, outil=False):
    return {
        "ids": [item] if item else [],
        "quantite": n,
        "production": 1,
        "outil": outil,
        "enfants": list(enfants),
    }


def coffre(x, item="test:plate", n=2, **kw):
    return {
        "cle": f"test:world|{x}|64|0",
        "x": x,
        "y": 64,
        "z": 0,
        "t": 1_000_000,
        "dimension": "test:world",
        "bloc": "minecraft:chest",
        "objets": [{"item": item, "n": n}],
        **kw,
    }


class Parcours(ContratJava):
    def setUp(self):
        self.client = ClientJava(self)
        self.addCleanup(self.client.close)
        self.state = {"dimension": "test:world", "x": 0, "y": 64, "z": 0}

    def demarrer(self, n=2, *, arbre=None):
        if arbre is None:
            arbre = noeud("test:machine", enfants=[noeud("test:plate", n, [noeud("test:dust")])])
        return self.client.step(arbre=arbre)

    def rafraichir(self, coffres, **event):
        last = self.client.last
        reply = chest_search(last["demande"], coffres, self.state, last["temps"] / 1000)
        return self.client.step(reponse=reply or {}, **event)


class ScenariosBasiques(Parcours, unittest.TestCase):
    def test_matiere_couverte_par_un_tampon_reste_proposee_dans_ce_tampon(self):
        tampon = "test:world|3|64|0"
        plaque = "test:plate"
        self.client.step(tampon=[tampon], stock_tampons={tampon: {plaque: 2}})
        recherche = self.demarrer(arbre=noeud(None, enfants=[noeud(plaque, 2)]))
        self.assertTrue(recherche["actif"])
        self.assertEqual(recherche["demande"]["objets"], [])
        ordinaire = self.rafraichir(
            [coffre(10, item=plaque, n=32)], ouvert=[10, 64, 0], locaux={plaque: 32}
        )
        self.assertEqual(ordinaire["coffres"], [])
        self.assertEqual(ordinaire["selection"], {})
        ouvert = self.client.step(ouvert=[3, 64, 0], locaux={plaque: 2})
        self.assertEqual(ouvert["selection"], {plaque: 2})

    def test_sapling_consomme_pour_un_composant_depose_dans_le_tampon(self):
        sapling, composant = "minecraft:oak_sapling", "test:component"
        tampon = "test:world|3|64|0"
        arbre = noeud(None, enfants=[noeud(composant, enfants=[noeud(sapling)])])
        self.client.step(inventaire={sapling: 1}, tampon=[tampon])
        self.demarrer(arbre=arbre)
        self.client.step(inventaire={composant: 1})
        resultat = self.client.step(inventaire={}, stock_tampons={tampon: {composant: 1}})
        self.assertEqual(resultat["demande"]["objets"], [])
        ordinaire = self.rafraichir(
            [coffre(10, item=sapling, n=16)], ouvert=[10, 64, 0], locaux={sapling: 16}
        )
        self.assertEqual(ordinaire["selection"], {})
        self.assertEqual(ordinaire["coffres"], [])
        self.assertEqual(
            self.client.step(ouvert=[3, 64, 0], locaux={composant: 1})["selection"],
            {composant: 1},
        )

    def test_liquide_du_coffre_collecte_selon_le_volume_manquant(self):
        lave = "fluide|test:lava|null"
        seau = "test:lava_bucket"
        autre_seau = "test:water_bucket"
        mold = "test:mold"
        locaux = {seau: 3, autre_seau: 2, mold: 1}
        self.client.step(
            contenants={seau: [lave, 1000], autre_seau: ["fluide|test:water|null", 1000]}
        )
        debut = self.demarrer(arbre=noeud(None, enfants=[noeud(lave, 1500), noeud(mold)]))
        self.assertEqual(debut["demande"]["objets"], [mold])
        self.assertEqual(self.client.step(locaux=locaux)["selection"], {seau: 2, mold: 1})

        avec_sac = self.client.step(sac={seau: 1}, locaux=locaux)
        self.assertEqual(avec_sac["selection"], {seau: 1, mold: 1})
        sans_sac = self.client.step(compte_sac=False, locaux=locaux)
        self.assertEqual(sans_sac["selection"], {seau: 2, mold: 1})

        tampon = "test:world|3|64|0"
        couvert = self.client.step(
            tampon=[tampon], stock_tampons={tampon: {seau: 2}}, locaux=locaux
        )
        self.assertEqual(couvert["selection"], {mold: 1})
        self.assertEqual(couvert["demande"]["objets"], [mold])

    def test_fut_tampon_avec_objet_et_liquide_distincts(self):
        liquide, fut, temoin = "fluide|test:water|null", "test:full_drum", "test:witness_drum"
        tampon = "test:world|3|64|0"
        self.client.step(contenants={fut: [liquide, 1000], temoin: [liquide, 1000]})
        self.demarrer(arbre=noeud(None, enfants=[noeud(liquide, 1000)]))
        self.assertEqual(self.client.step(locaux={temoin: 1})["selection"], {temoin: 1})
        self.assertEqual(self.client.step(inventaire={fut: 1}, locaux={temoin: 1})["selection"], {})
        self.assertEqual(
            self.client.step(inventaire={}, sac={fut: 1}, locaux={temoin: 1})["selection"], {}
        )
        self.assertEqual(
            self.client.step(
                sac={}, tampon=[tampon], stock_tampons={tampon: {fut: 1}}, locaux={temoin: 1}
            )["selection"],
            {},
        )
        self.client.step(arreter=True)
        mixed = self.client.step(
            temps=self.client.last["temps"] + 700,
            arbre=noeud(None, enfants=[noeud(fut), noeud(liquide, 1000)]),
        )
        self.assertTrue(mixed["actif"])
        self.assertEqual(
            self.client.step(inventaire={fut: 1}, stock_tampons={tampon: {}}, locaux={temoin: 1})[
                "selection"
            ],
            {temoin: 1},
        )
        self.assertEqual(
            self.client.step(
                inventaire={},
                tampon=[tampon],
                stock_tampons={tampon: {fut: 1}},
                locaux={temoin: 1},
            )["selection"],
            {temoin: 1},
        )

    def test_option_sac_recalcule_le_reperage_actif(self):
        plaque = "test:plate"
        stockage = [coffre(3, item=plaque, n=8)]
        self.client.step(inventaire={plaque: 3}, sac={plaque: 5})
        self.demarrer(arbre=noeud("test:machine", enfants=[noeud(plaque, 8)]))
        self.assertEqual(self.rafraichir(stockage)["selection"], {})

        # La recherche peut continuer avec les poches pendant une lecture du sac.
        self.client.step(compte_sac=False, sync=False)
        avec_poches = self.rafraichir(stockage)
        self.assertTrue(avec_poches["actif"])
        self.assertEqual(avec_poches["quotas"], {"3": 5})
        self.assertEqual(avec_poches["selection"], {plaque: 5})

        attente = self.client.step(compte_sac=True)
        self.assertEqual(attente["quotas"], {})
        self.assertEqual(attente["selection"], {})
        self.client.step(sync=True)
        self.assertEqual(self.rafraichir(stockage)["selection"], {})

    def test_01_craft_machine_coffre_retrait_puis_pose(self):
        self.demarrer()
        self.client.step(lot={"item": "test:plate", "n": 2})
        r = self.rafraichir([coffre(3)])
        self.assertEqual(r["selection"], {"test:plate": 2})
        self.assertEqual(r["coffres"], [{"x": 3, "jaune": True}])
        r = self.client.step(inventaire={"test:plate": 2})
        self.assertEqual(r["restants"], {})
        r = self.rafraichir([coffre(3)])
        self.assertEqual(r["coffres"], [])
        self.client.step(inventaire={})
        r = self.rafraichir([coffre(3)])
        self.assertEqual(r["selection"], {})
        self.assertEqual(r["coffres"], [])

    def test_02_livraison_partielle_puis_solde(self):
        self.demarrer(10)
        self.client.step(lot={"item": "test:plate", "n": 10})
        self.assertEqual(self.rafraichir([coffre(3, n=4)])["selection"], {"test:plate": 4})
        r = self.client.step(inventaire={"test:plate": 4})
        self.assertEqual(r["restants"], {"test:plate": 6})
        self.assertEqual(self.rafraichir([coffre(3, n=6)])["selection"], {"test:plate": 6})
        self.assertEqual(self.client.step(inventaire={"test:plate": 10})["restants"], {})

    def test_03_outil_unique_pour_un_lot(self):
        arbre = noeud("test:gear", 20, [noeud("test:ingot", 2), noeud("test:mold", outil=True)])
        self.demarrer(arbre=arbre)
        r = self.rafraichir([coffre(2, "test:mold", 12), coffre(4, "test:ingot", 40)])
        self.assertEqual(r["selection"], {"test:mold": 1, "test:ingot": 40})

    def test_04_arret_retirant_tous_les_contours(self):
        self.demarrer()
        self.client.step(lot={"item": "test:plate", "n": 2})
        self.assertTrue(self.rafraichir([coffre(3)])["coffres"])
        r = self.client.step(arreter=True)
        self.assertFalse(r["actif"])
        self.assertEqual(r["coffres"], [])
        self.assertEqual(r["selection"], {})

    def test_05_un_resultat_arrive_apres_un_coffre_vide(self):
        self.demarrer()
        self.client.step(lot={"item": "test:plate", "n": 2})
        self.assertEqual(self.rafraichir([])["coffres"], [])
        self.assertEqual(self.rafraichir([coffre(3)])["coffres"], [{"x": 3, "jaune": True}])

    def test_06_moule_installe_disponibilite_reversible(self):
        arbre = noeud("test:gear", 20, [noeud("test:ingot", 2), noeud("test:mold", outil=True)])
        self.demarrer(arbre=arbre)
        self.client.step(outils={"test:mold": 1})
        r = self.rafraichir([coffre(2, "test:mold", 3), coffre(4, "test:ingot", 40)])
        self.assertEqual(r["selection"], {"test:ingot": 40})
        self.client.step(outils={})
        r = self.rafraichir([coffre(2, "test:mold", 3), coffre(4, "test:ingot", 40)])
        self.assertEqual(r["selection"], {"test:mold": 1, "test:ingot": 40})

    def test_07_le_reperage_ignore_le_tampon_et_garde_le_retrait_direct(self):
        self.demarrer(6)
        coffres = [coffre(3), coffre(4), coffre(3, n=1, y=65), coffre(11, n=1)]
        r = self.rafraichir(coffres)
        self.assertCountEqual([c["x"] for c in r["coffres"]], [3, 4, 3, 11])
        # Changer la sélection réutilise le dernier relevé, avant toute lecture du contenu réel.
        r = self.client.step(tampon=["test:world|3|64|0", "test:world|4|64|0"])
        self.assertCountEqual([c["x"] for c in r["coffres"]], [3, 11])
        r = self.client.step(ouvert=[4, 64, 0], locaux={"test:plate": 2})
        self.assertEqual(r["selection"], {"test:plate": 2})
        # Deux coffres simples de même contenu peuvent avoir le même groupe dans le relevé.
        r = self.client.step(tampon=["test:world|3|64|0"])
        self.assertCountEqual([c["x"] for c in r["coffres"]], [4, 3, 11])
        r = self.client.step(tampon=[])
        self.assertCountEqual([c["x"] for c in r["coffres"]], [3, 4, 3, 11])

    def test_08_le_reperage_ne_propose_que_le_complement_des_tampons(self):
        premier, second = "test:world|3|64|0", "test:world|4|64|0"
        self.client.step(inventaire={"test:plate": 3})
        self.demarrer(10)
        r = self.rafraichir([coffre(12, n=24)])
        self.assertEqual(r["quotas"], {"12": 7})

        r = self.client.step(
            tampon=[premier, second],
            stock_tampons={premier: {"test:plate": 2}, second: {"test:plate": 3}},
        )
        self.assertEqual(r["quotas"], {"12": 2})
        r = self.client.step(
            inventaire={},
            stock_tampons={premier: {"test:plate": 5}, second: {"test:plate": 3}},
            ouvert=[12, 64, 0],
            locaux={"test:plate": 24},
        )
        self.assertEqual(r["quotas"], {"12": 2})
        self.assertEqual(r["selection"], {"test:plate": 2})
        r = self.client.step(ouvert=[3, 64, 0], locaux={"test:plate": 5})
        self.assertEqual(r["selection"], {"test:plate": 5})

        r = self.client.step(stock_tampons={premier: {"test:plate": 5}, second: {"test:plate": 5}})
        self.assertEqual(r["quotas"], {})
        r = self.client.step(tampon=[premier])
        self.assertEqual(r["quotas"], {"12": 5})
        r = self.client.step(tampon=[])
        self.assertEqual(r["quotas"], {"12": 7})

    def test_09_les_sorties_dans_le_tampon_restent_a_receptionner(self):
        tampon = "test:world|3|64|0"
        self.demarrer()
        self.client.step(lot={"item": "test:plate", "n": 2})
        self.client.step(tampon=[tampon], stock_tampons={tampon: {"test:plate": 1}})
        r = self.client.step(ouvert=[12, 64, 0], locaux={"test:plate": 1})
        self.assertEqual(r["resultats"], {"test:plate": 2})
        r = self.client.step(ouvert=[3, 64, 0], locaux={"test:plate": 1})
        self.assertEqual(r["resultats"], {"test:plate": 1})
        r = self.rafraichir([coffre(12)])
        self.assertEqual(r["coffres"], [{"x": 12, "jaune": True}])
        self.assertEqual(r["quotas"], {"12": 1})
        self.assertEqual(r["resultats"], {"test:plate": 2})
        self.assertEqual(r["restants"], {"test:plate": 2})
        r = self.client.step(
            stock_tampons={tampon: {"test:plate": 2}},
            ouvert=[3, 64, 0],
            locaux={"test:plate": 2},
        )
        self.assertEqual(r["coffres"], [])
        self.assertEqual(r["selection"], {"test:plate": 2})
        self.assertEqual(r["restants"], {"test:plate": 2})

    def test_10_les_variantes_des_tampons_sont_reaffectees_avant_un_coffre_ordinaire(self):
        flexible = {**noeud("test:a"), "ids": ["test:a", "test:b"]}
        self.demarrer(arbre=noeud("test:result", enfants=[flexible, noeud("test:a")]))
        premier, second = "test:world|3|64|0", "test:world|4|64|0"
        self.client.step(
            tampon=[premier, second],
            stock_tampons={premier: {"test:a": 1}, second: {"test:b": 1}},
        )
        r = self.rafraichir([coffre(12, item="test:a", n=1)])
        self.assertEqual(r["coffres"], [])
        self.assertEqual(r["selection"], {})

    def test_11_exclure_un_double_enleve_ses_deux_reperes_et_ses_retraits(self):
        self.demarrer(4)
        self.client.step(lot={"item": "test:plate", "n": 4})
        r = self.rafraichir([coffre(3), coffre(4), coffre(11)])
        self.assertCountEqual([c["x"] for c in r["coffres"]], [3, 4, 11])
        r = self.client.step(
            exclus=["test:world|3|64|0", "test:world|4|64|0"],
            ouvert=[4, 64, 0],
            locaux={"test:plate": 2},
        )
        self.assertEqual(r["coffres"], [{"x": 11, "jaune": True}])
        self.assertEqual(r["quotas"], {"11": 2})
        self.assertEqual(r["selection"], {})
        self.assertEqual(r["resultats"], {"test:plate": 2})
        # Une paire supposée par le relevé peut aussi être deux coffres simples.
        r = self.client.step(
            exclus=["test:world|3|64|0"], ouvert=[4, 64, 0], locaux={"test:plate": 2}
        )
        self.assertCountEqual([c["x"] for c in r["coffres"]], [4, 11])
        self.assertEqual(r["selection"], {"test:plate": 2})
        r = self.client.step(exclus=[])
        self.assertCountEqual([c["x"] for c in r["coffres"]], [3, 4, 11])
