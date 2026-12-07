package fr.assistantia;

/** Observations du serveur intégré, attachées aux objets natifs pour leur durée de vie. */
public final class MesuresGregTech {
    public interface Emission {
        long assistantia$amperesLivres();
    }

    public interface Suspension {
        boolean assistantia$coupure();
    }

    private MesuresGregTech() {}
}
