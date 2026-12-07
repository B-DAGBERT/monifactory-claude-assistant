package fr.assistantia.mixin;

import fr.assistantia.MesuresGregTech;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;

/**
 * Dans serverTick, le seul débit du tampon est tension × ampères acceptés par les destinataires.
 */
@Pseudo
@Mixin(targets = "com.gregtechceu.gtceu.api.machine.trait.NotifiableEnergyContainer", remap = false)
public abstract class EmissionGregTechMixin implements MesuresGregTech.Emission {
    @Shadow
    public abstract long getEnergyStored();

    @Shadow
    public abstract long getOutputVoltage();

    @Unique private long assistantia$livres;

    @ModifyArg(
            method = "serverTick",
            at =
                    @At(
                            value = "INVOKE",
                            target =
                                    "Lcom/gregtechceu/gtceu/api/machine/trait/NotifiableEnergyContainer;setEnergyStored(J)V"),
            index = 0,
            require = 1)
    private long assistantia$livraison(long restant) {
        long tension = getOutputVoltage();
        if (tension > 0) assistantia$livres += (getEnergyStored() - restant) / tension;
        return restant;
    }

    public long assistantia$amperesLivres() {
        return assistantia$livres;
    }
}
