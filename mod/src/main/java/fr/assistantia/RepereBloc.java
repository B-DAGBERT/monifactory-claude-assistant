package fr.assistantia;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.renderer.*;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

record RepereBloc(
        BlockPos bloc,
        BlockState etat,
        Vec3 centre,
        Direction face,
        Direction branche,
        AABB section,
        int bloques,
        ReglagesVisuels.Option option,
        String texte) {
    private static final double DECALAGE = 0.003;
    private static final RenderType PLEIN = icone("plein"),
            VOID = icone("void"),
            BATTERIE = icone("batterie"),
            SORTIE = icone("sortie");

    private static RenderType icone(String nom) {
        return RenderType.entityCutoutNoCull(
                new ResourceLocation("assistantia", "textures/indicateurs/" + nom + ".png"));
    }

    static RepereBloc face(
            BlockEntity b,
            Direction face,
            ReglagesVisuels.Option option,
            String texte,
            double hauteur) {
        var pos = b.getBlockPos();
        var etat = b.getBlockState();
        var forme = etat.getShape(b.getLevel(), pos);
        var boite =
                forme.isEmpty()
                        ? new net.minecraft.world.phys.AABB(0, 0, 0, 1, 1, 1)
                        : forme.bounds();
        var axe = face.getAxis();
        double plan =
                face.getAxisDirection() == Direction.AxisDirection.POSITIVE
                        ? boite.max(axe) + DECALAGE
                        : boite.min(axe) - DECALAGE;
        var centre = boite.getCenter().with(axe, plan).add(pos.getX(), pos.getY(), pos.getZ());
        if (axe != Direction.Axis.Y) centre = centre.add(0, hauteur, 0);
        else centre = centre.add(0, 0, hauteur);
        if (option == ReglagesVisuels.Option.BATTERIE || option == ReglagesVisuels.Option.SORTIE) {
            Direction droite =
                    axe == Direction.Axis.Y ? Direction.EAST : face.getCounterClockWise();
            centre =
                    centre.relative(droite, option == ReglagesVisuels.Option.BATTERIE ? -.22 : .22);
        }
        return new RepereBloc(pos, etat, centre, face, null, null, 0, option, texte);
    }

    static RepereBloc branche(
            BlockEntity b, Direction branche, ReglagesVisuels.Option option, String texte) {
        return surCable(b, branche, .32, 0, option, texte);
    }

    /**
     * Repère au centre d’un bloc de câble GregTech, autour de l’axe du câble. Une face bloquée
     * porte une connexion : le texte n’y est posé qu’en dernier recours.
     */
    static RepereBloc cable(BlockEntity b, Direction axe, int bloques, String texte) {
        return surCable(b, axe, 0, bloques, ReglagesVisuels.Option.CABLES, texte);
    }

    private static RepereBloc surCable(
            BlockEntity b,
            Direction branche,
            double decalage,
            int bloques,
            ReglagesVisuels.Option option,
            String texte) {
        var pos = b.getBlockPos();
        var etat = b.getBlockState();
        var ancre = new Vec3(.5, .5, .5).relative(branche, decalage);
        var axe = branche.getAxis();
        double coord = ancre.get(axe);
        // Une branche épaisse ou recouverte peut dépasser la section du centre du câble.
        AABB section = null;
        for (var boite : etat.getShape(b.getLevel(), pos).toAabbs()) {
            if (boite.min(axe) > coord || boite.max(axe) < coord) continue;
            section = section == null ? boite : section.minmax(boite);
        }
        if (section == null) section = new AABB(.25, .25, .25, .75, .75, .75);
        return new RepereBloc(
                pos,
                etat,
                ancre.add(pos.getX(), pos.getY(), pos.getZ()),
                null,
                branche,
                section,
                bloques,
                option,
                texte);
    }

    void dessiner(PoseStack pose, Camera camera, MultiBufferSource buffers) {
        var oeil = camera.getPosition().subtract(centre);
        Direction normale = face;
        Vec3 point = centre;
        if (branche != null) {
            double meilleur = -1;
            // Sur une face connectée, le bras du câble cacherait le texte.
            for (int passe = 0; passe < 2 && normale == null; passe++)
                for (var d : Direction.values())
                    if (d.getAxis() != branche.getAxis()
                            && (passe == 1 || (bloques & 1 << d.ordinal()) == 0)) {
                        double produit = oeil.dot(Vec3.atLowerCornerOf(d.getNormal()));
                        if (normale == null || produit > meilleur) {
                            meilleur = produit;
                            normale = d;
                        }
                    }
            var axe = normale.getAxis();
            double bord =
                    normale.getAxisDirection() == Direction.AxisDirection.POSITIVE
                            ? section.max(axe) - .5
                            : .5 - section.min(axe);
            point = point.relative(normale, bord + DECALAGE);
        }
        if (oeil.dot(Vec3.atLowerCornerOf(normale.getNormal())) <= 0) return;
        point = point.subtract(camera.getPosition());
        pose.pushPose();
        try {
            pose.translate(point.x, point.y, point.z);
            if (branche != null && normale.getAxis() == Direction.Axis.Y)
                pose.mulPose(Axis.YP.rotationDegrees(180 - camera.getYRot()));
            switch (normale) {
                case NORTH -> pose.mulPose(Axis.YP.rotationDegrees(180));
                case EAST -> pose.mulPose(Axis.YP.rotationDegrees(90));
                case WEST -> pose.mulPose(Axis.YP.rotationDegrees(-90));
                case UP -> pose.mulPose(Axis.XP.rotationDegrees(-90));
                case DOWN -> pose.mulPose(Axis.XP.rotationDegrees(90));
                default -> {}
            }
            RenderType symbole =
                    switch (option) {
                        case DRAWERS -> texte.equals("void") ? VOID : PLEIN;
                        case COFFRES -> PLEIN;
                        case BATTERIE -> BATTERIE;
                        case SORTIE -> SORTIE;
                        default -> null;
                    };
            if (symbole != null) {
                var tampon = buffers.getBuffer(symbole);
                var p = pose.last();
                for (int i = 0; i < 4; i++) {
                    int u = i == 1 || i == 2 ? 1 : 0, v = i >= 2 ? 0 : 1;
                    tampon.vertex(p.pose(), (u - .5f) * .38f, (.5f - v) * .38f, 0)
                            .color(255, 255, 255, 255)
                            .uv(u, v)
                            .overlayCoords(OverlayTexture.NO_OVERLAY)
                            .uv2(LightTexture.FULL_BRIGHT)
                            .normal(p.normal(), 0, 0, 1)
                            .endVertex();
                }
            } else {
                Font font = Minecraft.getInstance().font;
                String[] lignes =
                        (branche == null
                                        ? texte.replace(" · ", "\n")
                                        : texte.replace(" A ", "\nA "))
                                .split("\n");
                int max = 1;
                for (String ligne : lignes) max = Math.max(max, font.width(ligne));
                // Seul repère de son bloc, l’ampérage d’un câble peut occuper la moitié du bloc.
                float largeur =
                        branche == null
                                ? .94f
                                : option == ReglagesVisuels.Option.CABLES ? .5f : .31f;
                float echelle = Math.min(.018f, largeur / max);
                // Font place le fond à Z +0,01. Le repousser vers la face laisse les lettres
                // devant.
                pose.scale(echelle, -echelle, -0.15f);
                float y = -lignes.length * 4.5f;
                for (String ligne : lignes) {
                    font.drawInBatch(
                            ligne,
                            -font.width(ligne) / 2f,
                            y,
                            0xffffffff,
                            false,
                            pose.last().pose(),
                            buffers,
                            Font.DisplayMode.NORMAL,
                            0xc0202020,
                            LightTexture.FULL_BRIGHT);
                    y += 9;
                }
            }
        } finally {
            pose.popPose();
        }
    }
}
