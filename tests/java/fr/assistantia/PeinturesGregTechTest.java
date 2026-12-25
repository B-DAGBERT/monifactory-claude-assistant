package fr.assistantia;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.gregtechceu.gtceu.api.machine.MetaMachine;
import java.nio.file.Files;
import java.nio.file.Path;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;

/** Rejoue l'échange réel avec un niveau client simulé, y compris les rappels différés. */
public class PeinturesGregTechTest {
    private static final Minecraft MC = Minecraft.getInstance();
    private static final Path FILE =
            Path.of(System.getProperty("test.game"), "kubejs/assistant/monde.json");
    private static final String DIM = "test:world";
    private static final String WORLD = IdentiteMonde.monde(), SESSION = IdentiteMonde.session();

    private static JsonObject frame() {
        var object =
                JsonParser.parseString(
                                """
                                {"v":16,"dimension":"test:world","zone":[-2,-2,2,2],
                                 "droits_indisponibles":false,"blocs_masques":[],
                                 "peintures":{"t":1,"lignes":[{"i":0,"rgb":123}]},
                                 "chunks_complets":[[0,0]],"blocs":[
                                 {"p":[3,60,4],"b":"gtceu:lv_input_bus","m":{"machine_epoch":1.0}},
                                 {"p":[4,60,4],"b":"gtceu:ev_input_hatch_9x","m":{"machine_epoch":2}},
                                 {"p":[2,60,3],"b":"gtceu:vacuum_freezer","m":{"machine_epoch":3,"f":true}}]}
                                """)
                        .getAsJsonObject();
        object.addProperty("t", System.currentTimeMillis());
        return object;
    }

    private static void send(JsonObject frame, boolean marked) {
        String s = frame.toString();
        var tag = new CompoundTag();
        tag.putString("p0", s.substring(0, 25));
        tag.putString("p1", s.substring(25));
        if (marked) {
            tag.putString("assistant_monde", WORLD);
            tag.putString("assistant_session", SESSION);
        }
        assert EchangesKubeJS.transmettreMonde(tag, 2, WORLD, SESSION, DIM);
        assert Ecritures.attendre(5000);
    }

    private static JsonObject receive() throws Exception {
        while (!MC.calls.isEmpty()) MC.calls.remove().run();
        assert Ecritures.attendre(5000);
        return JsonParser.parseString(Files.readString(FILE)).getAsJsonObject();
    }

    public static void main(String[] args) throws Exception {
        var trame = frame();
        for (int version = 15; version <= 22; version++) {
            trame.addProperty("v", version);
            assert PeinturesGregTech.cibles(trame, System.currentTimeMillis()).isEmpty()
                    == (version < 16 || version > 21);
        }
        var bus = new MetaMachine();
        var tank = new MetaMachine();
        var p = new BlockPos(3, 60, 4);
        var q = new BlockPos(4, 60, 4);
        MC.blocks.put(p, new Minecraft.Entity(p, "gtceu:lv_input_bus", bus));
        MC.blocks.put(q, new Minecraft.Entity(q, "gtceu:ev_input_hatch_9x", tank));
        send(frame(), false);
        assert !receive().has("peintures");
        var invalid = frame();
        invalid.remove("droits_indisponibles");
        send(invalid, true);
        assert !receive().has("peintures");
        var masked = frame();
        masked.getAsJsonArray("blocs_masques").add(JsonParser.parseString("[3,60,4]"));
        send(frame(), true);
        assert MC.calls.size() == 1;
        send(masked, true);
        assert !receive().has("peintures");
        send(frame(), true);
        IdentiteMonde.active = "3".repeat(32);
        assert !receive().has("peintures");
        IdentiteMonde.active = SESSION;
        MC.loaded = false;
        send(frame(), true);
        assert receive().getAsJsonObject("peintures").getAsJsonArray("lignes").size() == 0;
        MC.loaded = true;
        var duplicate = frame();
        duplicate.getAsJsonArray("blocs").add(duplicate.getAsJsonArray("blocs").get(0));
        send(duplicate, true);
        assert !receive().has("peintures");
        assert bus.reads == 0 && tank.reads == 0;
        bus.color = 0x993333;
        tank.color = 0x993333;
        send(frame(), true);
        System.out.println(receive());
        bus.color = 0x334cb2;
        bus.distinct = true;
        tank.color = -1;
        send(frame(), true);
        System.out.println(receive());
        bus.error = true;
        tank.color = 0;
        send(frame(), true);
        System.out.println(receive());
        assert bus.reads == 3 && tank.reads == 3;
    }
}
