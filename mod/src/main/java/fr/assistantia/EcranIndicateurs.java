package fr.assistantia;

import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

final class EcranIndicateurs extends Screen {
    private final Screen parent;
    private final BarreDefilement barre = new BarreDefilement();
    private final BoutonTheme[] boutons = new BoutonTheme[ReglagesVisuels.Option.values().length];
    private int x, largeur, haut, bas;

    EcranIndicateurs(Screen parent) {
        super(Component.literal("Indicateurs visuels"));
        this.parent = parent;
    }

    @Override
    protected void init() {
        largeur = Math.min(380, width - 18);
        x = (width - largeur) / 2;
        haut = 29;
        bas = height - Theme.BOUTON - 14;
        for (var option : ReglagesVisuels.Option.values()) {
            boutons[option.ordinal()] =
                    addRenderableWidget(
                            BoutonTheme.creer(
                                            option.nom,
                                            b -> {
                                                option.basculer();
                                                placer();
                                            })
                                    .infobulle(
                                            option == ReglagesVisuels.Option.DRAWERS
                                                    ? ReglageDrawers.description()
                                                    : option.description));
        }
        addRenderableWidget(BoutonTheme.creer("Retour", b -> onClose()).zone(x, bas + 5, largeur));
        placer();
    }

    private void placer() {
        int ligne = Theme.BOUTON + 3;
        barre.regler(
                x + largeur - Theme.DEFILEMENT, haut, bas - haut, boutons.length * ligne + 4 * 16);
        int y = haut - barre.position();
        String groupe = "";
        for (var option : ReglagesVisuels.Option.values()) {
            if (!groupe.equals(option.groupe)) {
                groupe = option.groupe;
                y += 16;
            }
            var b = boutons[option.ordinal()];
            boolean actif = option.active();
            b.texte((actif ? "✔ " : "✘ ") + option.nom)
                    .choisi(actif)
                    .zone(x, y, largeur - Theme.DEFILEMENT - 5);
            b.visible = y >= haut && y + Theme.BOUTON <= bas;
            y += ligne;
        }
    }

    @Override
    public void render(GuiGraphics g, int mx, int my, float delta) {
        renderBackground(g);
        Theme.panneau(g, x - 4, 4, largeur + 8, height - 8);
        g.drawString(font, title.getString(), x, 12, Theme.TEXTE, false);
        int y = haut - barre.position();
        String groupe = "";
        g.enableScissor(x, haut, x + largeur, bas);
        for (var option : ReglagesVisuels.Option.values()) {
            if (!groupe.equals(option.groupe)) {
                groupe = option.groupe;
                g.drawString(font, groupe, x + 2, y + 3, Theme.TEXTE_SECONDAIRE, false);
                y += 16;
            }
            y += Theme.BOUTON + 3;
        }
        g.disableScissor();
        super.render(g, mx, my, delta);
        Theme.barre(g, barre, mx, my);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double delta) {
        barre.defiler(delta);
        placer();
        return true;
    }

    @Override
    public boolean mouseClicked(double mx, double my, int b) {
        if (barre.cliquer(mx, my, b)) {
            placer();
            return true;
        }
        return super.mouseClicked(mx, my, b);
    }

    @Override
    public boolean mouseDragged(double mx, double my, int b, double dx, double dy) {
        if (barre.glisser(my)) {
            placer();
            return true;
        }
        return super.mouseDragged(mx, my, b, dx, dy);
    }

    @Override
    public boolean mouseReleased(double mx, double my, int b) {
        barre.relacher();
        return super.mouseReleased(mx, my, b);
    }

    @Override
    public void onClose() {
        minecraft.setScreen(parent);
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }
}
