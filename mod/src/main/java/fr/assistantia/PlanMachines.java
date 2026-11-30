package fr.assistantia;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BiConsumer;
import java.util.function.BiPredicate;
import java.util.function.Predicate;

/** Besoins de fabrication après réservation des produits déjà disponibles, de haut en bas. */
public final class PlanMachines {
    public record Noeud<T, R>(
            Predicate<T> accepte,
            long quantite,
            long production,
            boolean reutilisable,
            R recette,
            List<Noeud<T, R>> enfants,
            Object lotIdentique,
            List<T> variantes) {
        public Noeud(
                Predicate<T> accepte,
                long quantite,
                long production,
                boolean reutilisable,
                R recette,
                List<Noeud<T, R>> enfants) {
            this(accepte, quantite, production, reutilisable, recette, enfants, null);
        }

        public Noeud(
                Predicate<T> accepte,
                long quantite,
                long production,
                boolean reutilisable,
                R recette,
                List<Noeud<T, R>> enfants,
                Object lotIdentique) {
            this(
                    accepte,
                    quantite,
                    production,
                    reutilisable,
                    recette,
                    enfants,
                    lotIdentique,
                    List.of());
        }
    }

    public record Operation<R>(R recette, int fois) {}

    /** Résultat au moment où cette branche est visitée par l'allocation. */
    public record EtatBesoin(int demande, int stock, int manque, int fabrications) {}

    private record Demande<T, R>(Noeud<T, R> node, int quantite) {}

    public static <T, R> List<Operation<R>> calculer(
            Noeud<T, R> root, long batches, List<PlanRetrait.Stock<T>> stock) {
        return calculer(root, batches, stock, null, null, null, Map.of(), Set.of());
    }

    public static <T, R> void observer(
            Noeud<T, R> root,
            long batches,
            List<PlanRetrait.Stock<T>> stock,
            BiConsumer<Noeud<T, R>, EtatBesoin> observation) {
        calculer(root, batches, stock, null, null, observation, Map.of(), Set.of());
    }

    /** Les quantités consommées par index, y compris celles de l'inventaire. */
    public static <T, R> int[] utilisations(
            Noeud<T, R> root, long lots, List<PlanRetrait.Stock<T>> stocks) {
        int[] utilises = new int[stocks.size()];
        calculer(root, lots, stocks, null, utilises, null, Map.of(), Set.of());
        return utilises;
    }

    /** Parts allouées aux besoins de l'arbre depuis une source extérieure à l'inventaire. */
    public static <T, R> List<PlanRetrait.Prise> retraits(
            Noeud<T, R> root, long batches, List<PlanRetrait.Stock<T>> stock) {
        return retraits(root, batches, stock, Map.of(), Set.of());
    }

    public static <T, R> List<PlanRetrait.Prise> retraits(
            Noeud<T, R> root,
            long batches,
            List<PlanRetrait.Stock<T>> stock,
            Map<R, List<PlanRetrait.Stock<T>>> entrees,
            Set<R> postesInconnus) {
        return retraits(root, batches, stock, entrees, postesInconnus, (noeud, manque) -> false);
    }

    /** La délégation couvre le manque de cette branche pour ce calcul, sans réserver de stock. */
    public static <T, R> List<PlanRetrait.Prise> retraits(
            Noeud<T, R> root,
            long batches,
            List<PlanRetrait.Stock<T>> stock,
            Map<R, List<PlanRetrait.Stock<T>>> entrees,
            Set<R> postesInconnus,
            BiPredicate<Noeud<T, R>, Integer> deleguer) {
        int[] prises = new int[stock.size()];
        calculer(root, batches, stock, prises, null, null, entrees, postesInconnus, deleguer);
        var resultat = new ArrayList<PlanRetrait.Prise>();
        for (int i = 0; i < prises.length; i++)
            if (prises[i] > 0) resultat.add(new PlanRetrait.Prise(i, prises[i]));
        return List.copyOf(resultat);
    }

    private static <T, R> List<Operation<R>> calculer(
            Noeud<T, R> root,
            long batches,
            List<PlanRetrait.Stock<T>> stock,
            int[] prises,
            int[] utilises,
            BiConsumer<Noeud<T, R>, EtatBesoin> observation,
            Map<R, List<PlanRetrait.Stock<T>>> entrees,
            Set<R> postesInconnus) {
        return calculer(
                root,
                batches,
                stock,
                prises,
                utilises,
                observation,
                entrees,
                postesInconnus,
                (noeud, manque) -> false);
    }

    private static <T, R> List<Operation<R>> calculer(
            Noeud<T, R> root,
            long batches,
            List<PlanRetrait.Stock<T>> stock,
            int[] prises,
            int[] utilises,
            BiConsumer<Noeud<T, R>, EtatBesoin> observation,
            Map<R, List<PlanRetrait.Stock<T>>> entrees,
            Set<R> postesInconnus,
            BiPredicate<Noeud<T, R>, Integer> deleguer) {
        var engagees = new LinkedHashMap<R, List<PlanRetrait.Stock<T>>>();
        entrees.forEach((r, piles) -> engagees.put(r, new ArrayList<>(piles)));
        var reserve = new ArrayList<>(stock);
        int[] outilsPris = prises == null ? null : new int[stock.size()];
        var operations = new LinkedHashMap<R, Integer>();
        var outilsPrevus = new LinkedHashMap<R, Integer>();
        var surplus = new PlanRetrait.Surplus();
        List<Demande<T, R>> niveau =
                List.of(new Demande<>(root, produit(root.quantite(), batches)));
        int visites = 0, profondeur = 0;
        while (!niveau.isEmpty()) {
            if (++profondeur > 129 || (visites += niveau.size()) > 4096)
                throw new IllegalArgumentException("Arbre trop grand");
            var besoins =
                    niveau.stream()
                            .map(
                                    d ->
                                            new PlanRetrait.Besoin<>(
                                                    d.node().accepte(),
                                                    d.node().reutilisable() ? 0 : d.quantite()))
                            .toList();
            List<Long> outilsPresents =
                    niveau.stream()
                            .map(
                                    d ->
                                            d.node().reutilisable()
                                                    ? reserve.stream()
                                                            .filter(
                                                                    s ->
                                                                            d.node()
                                                                                    .accepte()
                                                                                    .test(
                                                                                            s
                                                                                                    .objet()))
                                                            .mapToLong(PlanRetrait.Stock::quantite)
                                                            .sum()
                                                    : 0L)
                            .toList();
            var allocation = PlanRetrait.reserver(reserve, besoins, 0, prises);
            if (utilises != null)
                for (int i = 0; i < utilises.length; i++)
                    utilises[i] += allocation.utilises().get(i);
            List<Demande<T, R>> suite = new ArrayList<>();
            for (int i = 0; i < niveau.size(); i++) {
                var d = niveau.get(i);
                int manque =
                        (int)
                                Math.max(
                                        0L,
                                        d.quantite()
                                                - allocation.fournis().get(i)
                                                - outilsPresents.get(i));
                int couvert = d.quantite() - manque;
                if (outilsPris != null && d.node().reutilisable())
                    reserverOutil(d, reserve, outilsPris);
                if (d.node().reutilisable() && d.node().recette() != null) {
                    int deja = outilsPrevus.getOrDefault(d.node().recette(), 0);
                    manque = Math.max(0, manque - deja);
                }
                if (!d.node().reutilisable())
                    manque = surplus.deduire(d.node().lotIdentique(), manque);
                long production = Math.max(1, d.node().production());
                int fois =
                        manque <= 0
                                ? 0
                                : (int) (manque / production + (manque % production == 0 ? 0 : 1));
                if (observation != null)
                    observation.accept(
                            d.node(),
                            new EtatBesoin(
                                    d.quantite(),
                                    couvert,
                                    manque,
                                    d.node().recette() == null ? 0 : fois));
                if (manque <= 0 || deleguer.test(d.node(), manque)) continue;
                if (!d.node().reutilisable())
                    surplus.retenir(d.node().lotIdentique(), manque, production);
                if (d.node().reutilisable() && d.node().recette() != null)
                    outilsPrevus.merge(
                            d.node().recette(),
                            produit(fois, production),
                            (a, b) -> Math.min(1_000_000, a + b));
                if (d.node().recette() != null)
                    operations.merge(d.node().recette(), fois, Integer::sum);
                if (d.node().recette() != null && postesInconnus.contains(d.node().recette()))
                    continue;
                var enfants = d.node().enfants();
                var enMachine = engagees.get(d.node().recette());
                List<Integer> fournis = List.of();
                if (enMachine != null) {
                    var besoinsEnMachine =
                            enfants.stream()
                                    .map(
                                            e ->
                                                    new PlanRetrait.Besoin<>(
                                                            e.accepte(),
                                                            e.reutilisable()
                                                                    ? 0
                                                                    : produit(e.quantite(), fois)))
                                    .toList();
                    fournis = PlanRetrait.reserver(enMachine, besoinsEnMachine, 0, null).fournis();
                }
                for (int j = 0; j < enfants.size(); j++) {
                    var enfant = enfants.get(j);
                    int quantite = produit(enfant.quantite(), enfant.reutilisable() ? 1 : fois);
                    suite.add(
                            new Demande<>(
                                    enfant, quantite - (fournis.isEmpty() ? 0 : fournis.get(j))));
                }
            }
            niveau = suite;
        }
        if (prises != null)
            for (int i = 0; i < prises.length; i++)
                prises[i] = Math.min(stock.get(i).quantite(), prises[i] + outilsPris[i]);
        return operations.entrySet().stream()
                .map(e -> new Operation<>(e.getKey(), e.getValue()))
                .toList();
    }

    private static <T, R> void reserverOutil(
            Demande<T, R> demande, List<PlanRetrait.Stock<T>> stocks, int[] pris) {
        int manque = demande.quantite();
        for (int i = 0; i < stocks.size() && manque > 0; i++) {
            var stock = stocks.get(i);
            if (!demande.node().accepte().test(stock.objet())) continue;
            if (stock.inventaire()) manque -= stock.quantite();
            else manque -= Math.min(pris[i], stock.quantite());
        }
        for (int i = 0; i < stocks.size() && manque > 0; i++) {
            var stock = stocks.get(i);
            if (stock.inventaire() || !demande.node().accepte().test(stock.objet())) continue;
            int utiliser = Math.min(manque, Math.max(0, stock.quantite() - pris[i]));
            pris[i] += utiliser;
            manque -= utiliser;
        }
    }

    public static int produit(long a, long b) {
        return (int)
                Math.min(
                        1_000_000,
                        Math.min(1_000_000, Math.max(0, a)) * Math.min(1_000_000, Math.max(0, b)));
    }
}
