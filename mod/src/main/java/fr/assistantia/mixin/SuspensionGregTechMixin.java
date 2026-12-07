package fr.assistantia.mixin;

import fr.assistantia.MesuresGregTech;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Pseudo
@Mixin(targets = "com.gregtechceu.gtceu.api.machine.trait.RecipeLogic", remap = false)
public abstract class SuspensionGregTechMixin implements MesuresGregTech.Suspension {
    @Unique private boolean assistantia$coupure;

    @Inject(
            method = {"setStatus", "resetRecipeLogic"},
            at = @At("HEAD"),
            require = 1)
    private void assistantia$effacer(CallbackInfo ci) {
        assistantia$coupure = false;
    }

    // GTCEu 7.5.3, cinquième échec de l'entrée EU sur un Controller sans protection.
    @Inject(
            method = "handleRecipeWorking",
            at =
                    @At(
                            value = "INVOKE",
                            target =
                                    "Lcom/gregtechceu/gtceu/api/machine/trait/RecipeLogic;setStatus(Lcom/gregtechceu/gtceu/api/machine/trait/RecipeLogic$Status;)V",
                            ordinal = 1,
                            shift = At.Shift.AFTER),
            require = 1)
    private void assistantia$suspensionElectrique(CallbackInfo ci) {
        assistantia$coupure = true;
    }

    public boolean assistantia$coupure() {
        return assistantia$coupure;
    }
}
