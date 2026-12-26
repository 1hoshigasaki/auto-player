package dev.autoplayer;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.util.Set;

/** Small typed protocol. No free-form game commands or chat. */
record Command(String action, String session, int x, int y, int z, String block, int count, String side) {
    /** Zero means no circuit, or any container of the kind. The client and the server share this rule. */
    static int least(String action) { return Set.of("circuit","toggle","fill","drain").contains(action) || Set.of("ae_filter","ae_tunnel").contains(action) ? 0 : 1; }
    /** AE2 counts fluids in millibuckets and orders in thousands. The number of a tunnel has 16 bits. */
    static int most(String action) {
        return switch (action) {
            case "ae_request","ae_filter" -> 1_000_000;
            case "ae_tunnel" -> 65535;
            case "ae_pattern","ae_nodes" -> 1024;
            default -> 64;
        };
    }
    /** The server checks again what arrives over the network. */
    boolean sound() { return count>=least(action) && count<=most(action); }

    static Command parse(String body) {
        JsonElement root = JsonParser.parseString(body);
        if (!root.isJsonObject()) throw new IllegalArgumentException("Expected a JSON object");
        JsonObject obj = root.getAsJsonObject();
        String action = string(obj, "action");
        Set<String> fields = switch (action) {
            case "stop" -> Set.of("action");
            case "survey","bucket","lava","gate","claim","loadout","prospect","yard" -> Set.of("action","session");
            case "scout","trek","anchor" -> Set.of("action","session","x","z");
            case "walk","return","maintain","picture","probe","dig","shaft","tunnel","dive","cast","ignite" -> Set.of("action","session","x","y","z");
            case "plot" -> Set.of("action","session","count");
            case "climb" -> Set.of("action","session","y");
            case "platform","gaps" -> obj.has("side") ? Set.of("action","session","x","y","z","count","side")
                                            : Set.of("action","session","x","y","z","count");
            case "circuit","grove","toggle" -> Set.of("action","session","x","y","z","count");
            case "connect","shutter","face","uncover","output_items","output_fluids" -> Set.of("action","session","x","y","z","side");
            case "well" -> Set.of("action","session","block","x","z");
            case "mine","scoop" -> Set.of("action","session","block","count");
            case "craft" -> obj.has("count") ? Set.of("action","session","recipe","count") : Set.of("action","session","recipe");
            case "equip","build" -> Set.of("action","session","item");
            case "place" -> obj.has("side") ? Set.of("action","session","item","x","y","z","side")
                                            : Set.of("action","session","item","x","y","z");
            case "inspect" -> Set.of("action","session","x","y","z","side");
            // With a slot, exactly that container is used. Two cells of the same kind can hold different liquids.
            case "fill","drain" -> obj.has("slot") ? Set.of("action","session","x","y","z","side","item","slot")
                                                   : Set.of("action","session","x","y","z","side","item");
            case "unbuild","cover" -> Set.of("action","session","x","y","z","side","item");
            case "purge" -> Set.of("action","session","item","slot");
            case "ae_info","ae_cancel","ae_abort","ae_place","ae_remove","ae_card" -> Set.of("action","session","x","y","z","side","item");
            case "ae_setting" -> Set.of("action","session","x","y","z","side","setting");
            // The product that orders ask for, when a recipe has several.
            case "ae_pattern" -> obj.has("product") ? Set.of("action","session","x","y","z","side","recipe","count","product")
                                                    : Set.of("action","session","x","y","z","side","recipe","count");
            case "ae_forget" -> Set.of("action","session","x","y","z","side","recipe","product");
            case "ae_tunnel","ae_nodes" -> Set.of("action","session","x","y","z","side","count");
            case "discard","trash" -> Set.of("action","session","item","count");
            case "insert","extract","ae_store","ae_take","ae_request","ae_filter" ->
                    Set.of("action","session","x","y","z","side","item","count");
            default -> throw new IllegalArgumentException("Unknown action");
        };
        if (!fields.equals(obj.keySet())) throw new IllegalArgumentException("Incorrect command fields");
        if (action.equals("stop")) return new Command(action,"",0,0,0,"",0,"up");
        String session = string(obj,"session");
        String id = obj.has("recipe") ? string(obj,"recipe") : obj.has("item") ? string(obj,"item")
                : obj.has("block") ? string(obj,"block") : obj.has("setting") ? string(obj,"setting") : "";
        if (!Set.of("walk","return","picture","probe","dig","shaft","tunnel","climb","dive","scout","trek","anchor","bucket","lava","gate","cast","ignite","claim","loadout","inspect","survey","prospect","yard",
                "plot","platform","gaps","grove","circuit","toggle","connect","shutter","face","uncover","maintain","output_items","output_fluids","ae_tunnel","ae_nodes").contains(action) &&
                (!id.matches("[a-z0-9_.-]+:[a-z0-9_/.-]+") || id.length()>200))
            throw new IllegalArgumentException("Use a namespaced ID like minecraft:oak_log");
        if (obj.has("product")) {
            String product = string(obj,"product");
            // After it the ingredients that the plan chose, where a recipe takes one of several.
            if (!product.matches("[a-z0-9_.-]+:[a-z0-9_/.-]+(\\|[a-z0-9_.-]+:[a-z0-9_/.-]+){0,20}") || product.length()>1500) throw new IllegalArgumentException("Use a namespaced ID like minecraft:oak_log");
            id += "|"+product;
        }
        String side = obj.has("side") ? string(obj,"side") : "up";
        if (!Set.of("north","south","east","west","up","down").contains(side))
            throw new IllegalArgumentException("Invalid block face");
        return new Command(action,session,obj.has("x") ? number(obj,"x",-29999984,29999984) : 0,
                obj.has("y") ? number(obj,"y",-2048,2048) : 0,
                obj.has("z") ? number(obj,"z",-29999984,29999984) : 0,id,
                obj.has("slot") ? number(obj,"slot",0,35)+1 : obj.has("count") ? number(obj,"count",least(action),action.equals("circuit") ? 32 : most(action)) : action.equals("circuit") ? 1 : least(action),side);
    }

    private static String string(JsonObject o, String key) {
        if (o.has(key) && o.get(key).isJsonPrimitive() && o.getAsJsonPrimitive(key).isString()) {
            return o.get(key).getAsString();
        }
        throw new IllegalArgumentException("Missing or invalid "+key);
    }

    private static int number(JsonObject o, String key, int min, int max) {
        JsonElement value = o.get(key);
        if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isNumber()
                && value.getAsString().matches("-?[0-9]{1,9}")) {
            int n = value.getAsInt();
            if (n >= min && n <= max) return n;
        }
        throw new IllegalArgumentException("Invalid "+key+" ("+min+" to "+max+")");
    }
}
