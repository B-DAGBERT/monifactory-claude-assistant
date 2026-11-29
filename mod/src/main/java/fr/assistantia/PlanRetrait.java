package fr.assistantia;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Predicate;

/** Allocation exacte, indépendante de Minecraft. Les variantes partagent les mêmes réserves. */
public final class PlanRetrait {
    /** Les deux lectures d'une pile partagent cette identité, propre au relevé. */
    public static final class Contenant {
        private final int volumeUnitaire;

        public Contenant(int volumeUnitaire) {
            this.volumeUnitaire = volumeUnitaire;
        }

        public int volumeUnitaire() {
            return volumeUnitaire;
        }
    }

    public record Stock<T>(
            T objet, int quantite, boolean inventaire, Contenant contenant, boolean liquide) {
        public Stock(T objet, int quantite, boolean inventaire) {
            this(objet, quantite, inventaire, null, false);
        }

        public <U> Stock<U> projeter(U valeur, int nombre, boolean porte) {
            return new Stock<>(valeur, nombre, porte, contenant, liquide);
        }

        Stock<T> quantite(int nombre) {
            return projeter(objet, nombre, inventaire);
        }
    }

    public record Besoin<T>(Predicate<T> accepte, int quantite) {}

    public record Prise(int index, int quantite) {}

    public record Resultat(
            List<Prise> prises, long manquants, List<Integer> fournis, List<Integer> utilises) {
        public int total() {
            return prises.stream().mapToInt(Prise::quantite).sum();
        }
    }

    /** Reste d'un lot calculé, réservé aux occurrences du même produit et de la même branche. */
    static final class Surplus {
        private final Map<Object, Long> restants = new HashMap<>();

        int deduire(Object lot, int besoin) {
            if (lot == null || besoin <= 0) return besoin;
            Long reste = restants.get(lot);
            if (reste == null) return besoin;
            int utilise = (int) Math.min(besoin, reste);
            if (reste == utilise) restants.remove(lot);
            else restants.put(lot, reste - utilise);
            return besoin - utilise;
        }

        void retenir(Object lot, int besoin, long production) {
            if (lot == null) return;
            long reste = besoin % production;
            if (reste != 0) restants.put(lot, production - reste);
        }
    }

    private static final class Arc {
        final int vers;
        long capacite;
        Arc inverse;

        Arc(int vers, long capacite) {
            this.vers = vers;
            this.capacite = capacite;
        }
    }

    private static Arc lien(List<List<Arc>> graphe, int de, int vers, long capacite) {
        Arc a = new Arc(vers, capacite), b = new Arc(de, 0);
        a.inverse = b;
        b.inverse = a;
        graphe.get(de).add(a);
        graphe.get(vers).add(b);
        return a;
    }

    public static <T> Resultat calculer(List<Stock<T>> stocks, List<Besoin<T>> besoins) {
        return calculer(stocks, besoins, 0);
    }

    static <T> Resultat calculer(
            List<Stock<T>> stocks, List<Besoin<T>> besoins, int finPrioritaire) {
        var resultat = flot(stocks, besoins, finPrioritaire);
        var contenants = contenants(stocks);
        if (contenants.isEmpty()) return resultat;
        var limites = new ArrayList<>(stocks);
        boolean corrige;
        do {
            corrige = false;
            for (var paire : contenants.values()) {
                int objet = paire[0], liquide = paire[1];
                if (objet < 0 || liquide < 0) continue;
                int disponible =
                        volumeApresObjets(stocks.get(liquide), resultat.utilises().get(objet));
                int utilise = resultat.utilises().get(liquide);
                if (utilise <= disponible) continue;
                var volume = stocks.get(liquide);
                var entier = limites.get(objet);
                var limiteVolume = limites.get(liquide);
                int objetLibre =
                        (volume.quantite() - utilise) / volume.contenant().volumeUnitaire();
                // Comparer les deux allocations avant de figer une variante. Le volume peut
                // aussi venir d'un autre fût qui n'a pas encore été utilisé par le flot.
                limites.set(liquide, limiteVolume.quantite(disponible));
                var garderObjet = flot(limites, besoins, finPrioritaire);
                limites.set(liquide, limiteVolume);
                limites.set(objet, entier.quantite(Math.min(entier.quantite(), objetLibre)));
                var autre = flot(limites, besoins, finPrioritaire);
                if (couvreAutant(autre, resultat)
                        && (!couvreAutant(garderObjet, autre)
                                || moinsDeRetraits(autre, garderObjet, finPrioritaire))) {
                    resultat = autre;
                } else {
                    limites.set(objet, entier);
                    limites.set(liquide, limiteVolume.quantite(disponible));
                    resultat = garderObjet;
                }
                corrige = true;
            }
        } while (corrige);
        return resultat;
    }

    private static boolean moinsDeRetraits(Resultat nouveau, Resultat precedent, int prioritaire) {
        long avant = retraitsHorsPriorite(precedent, prioritaire);
        long apres = retraitsHorsPriorite(nouveau, prioritaire);
        if (apres != avant) return apres < avant;
        return retraitsHorsPriorite(nouveau, 0) < retraitsHorsPriorite(precedent, 0);
    }

    private static long retraitsHorsPriorite(Resultat resultat, int prioritaire) {
        return resultat.prises().stream()
                .filter(prise -> prise.index() >= prioritaire)
                .mapToLong(Prise::quantite)
                .sum();
    }

    private static boolean couvreAutant(Resultat nouveau, Resultat precedent) {
        for (int i = 0; i < precedent.fournis().size(); i++)
            if (nouveau.fournis().get(i) < precedent.fournis().get(i)) return false;
        return true;
    }

    private static <T> Map<Contenant, int[]> contenants(List<Stock<T>> stocks) {
        Map<Contenant, int[]> paires = new LinkedHashMap<>();
        for (int i = 0; i < stocks.size(); i++) {
            var stock = stocks.get(i);
            if (stock.contenant() != null)
                paires.computeIfAbsent(stock.contenant(), k -> new int[] {-1, -1})[
                                stock.liquide() ? 1 : 0] =
                        i;
        }
        return paires;
    }

    private static int volumeApresObjets(Stock<?> liquide, int objets) {
        return (int)
                Math.max(
                        0L,
                        liquide.quantite() - (long) objets * liquide.contenant().volumeUnitaire());
    }

    private static <T> Resultat flot(
            List<Stock<T>> stocks, List<Besoin<T>> besoins, int finPrioritaire) {
        int n = stocks.size(), m = besoins.size(), fin = n + m + 1;
        List<List<Arc>> graphe = new ArrayList<>();
        for (int i = 0; i <= fin; i++) graphe.add(new ArrayList<>());
        List<Arc> sources = new ArrayList<>();
        for (int i = 0; i < n; i++)
            sources.add(
                    lien(
                            graphe,
                            0,
                            i + 1,
                            stocks.get(i).inventaire()
                                    ? Math.max(0, stocks.get(i).quantite())
                                    : 0));
        List<Arc> destinations = new ArrayList<>();
        long demande = 0;
        for (int j = 0; j < m; j++) {
            long q = Math.max(0, besoins.get(j).quantite());
            destinations.add(lien(graphe, n + 1 + j, fin, q));
            demande += q;
            for (int i = 0; i < n; i++)
                if (besoins.get(j).accepte().test(stocks.get(i).objet()))
                    lien(graphe, i + 1, n + 1 + j, q);
        }
        // Réserver d'abord l'inventaire, puis les tampons, puis les autres coffres.
        // Les chemins résiduels réaffectent les variantes sans compter deux fois un objet.
        long fourni = augmenter(graphe, fin);
        for (int i = 0; i < finPrioritaire; i++)
            if (!stocks.get(i).inventaire())
                sources.get(i).capacite = Math.max(0, stocks.get(i).quantite());
        if (finPrioritaire > 0) fourni += augmenter(graphe, fin);
        for (int i = finPrioritaire; i < n; i++)
            if (!stocks.get(i).inventaire())
                sources.get(i).capacite = Math.max(0, stocks.get(i).quantite());
        fourni += augmenter(graphe, fin);
        List<Prise> prises = new ArrayList<>();
        for (int i = 0; i < n; i++)
            if (!stocks.get(i).inventaire() && sources.get(i).inverse.capacite > 0)
                prises.add(new Prise(i, (int) sources.get(i).inverse.capacite));
        return new Resultat(
                List.copyOf(prises),
                demande - fourni,
                destinations.stream().map(a -> (int) a.inverse.capacite).toList(),
                sources.stream().map(a -> (int) a.inverse.capacite).toList());
    }

    /** Alloue et débite un niveau de l'arbre, en conservant l'origine de chaque pile. */
    public static <T> Resultat reserver(
            List<Stock<T>> reserves, List<Besoin<T>> besoins, int finPrioritaire, int[] retraits) {
        var allocation = calculer(reserves, besoins, finPrioritaire);
        if (retraits != null)
            for (int i = 0; i < reserves.size(); i++)
                if (!reserves.get(i).inventaire()) retraits[i] += allocation.utilises().get(i);
        debiter(reserves, allocation.utilises());
        return allocation;
    }

    static <T> void debiter(List<Stock<T>> reserves, List<Integer> utilises) {
        var paires = contenants(reserves);
        for (int i = 0; i < reserves.size(); i++) {
            var stock = reserves.get(i);
            int utilise = utilises.get(i);
            if (utilise > 0) reserves.set(i, stock.quantite(stock.quantite() - utilise));
        }
        for (var paire : paires.values()) {
            int objet = paire[0], liquide = paire[1];
            if (objet < 0 || liquide < 0) continue;
            var reserve = reserves.get(liquide);
            int volume = volumeApresObjets(reserve, utilises.get(objet));
            reserves.set(liquide, reserve.quantite(volume));
            var entiers = reserves.get(objet);
            reserves.set(
                    objet,
                    entiers.quantite(
                            Math.min(
                                    entiers.quantite(),
                                    volume / reserve.contenant().volumeUnitaire())));
        }
    }

    private static long augmenter(List<List<Arc>> graphe, int fin) {
        long total = 0;
        while (true) {
            Arc[] parent = new Arc[graphe.size()];
            boolean[] visite = new boolean[graphe.size()];
            visite[0] = true;
            ArrayDeque<Integer> file = new ArrayDeque<>();
            file.add(0);
            while (!file.isEmpty() && !visite[fin]) {
                int u = file.remove();
                for (Arc a : graphe.get(u))
                    if (!visite[a.vers] && a.capacite > 0) {
                        visite[a.vers] = true;
                        parent[a.vers] = a;
                        file.add(a.vers);
                    }
            }
            if (!visite[fin]) return total;
            long q = Long.MAX_VALUE;
            for (int v = fin; v != 0; v = parent[v].inverse.vers)
                q = Math.min(q, parent[v].capacite);
            for (int v = fin; v != 0; v = parent[v].inverse.vers) {
                parent[v].capacite -= q;
                parent[v].inverse.capacite += q;
            }
            total += q;
        }
    }
}
