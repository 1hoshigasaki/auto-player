package dev.autoplayer;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.util.Set;

/** Small typed protocol. No free-form game commands or chat. */
record Command(String action, String session, int x, int y, int z, String block, int count) {
    static Command parse(String body) {
        JsonElement root = JsonParser.parseString(body);
        if (!root.isJsonObject()) throw new IllegalArgumentException("Expected a JSON object");
        JsonObject obj = root.getAsJsonObject();
        String action = string(obj, "action");
        Set<String> fields = switch (action) {
            case "stop" -> Set.of("action");
            case "walk" -> Set.of("action","session","x","y","z");
            case "mine" -> Set.of("action","session","block","count");
            default -> throw new IllegalArgumentException("Unknown action");
        };
        if (!fields.equals(obj.keySet())) throw new IllegalArgumentException("Incorrect command fields");
        if (action.equals("stop")) return new Command(action,"",0,0,0,"",0);
        String session = string(obj,"session");
        if (action.equals("walk")) {
            return new Command(action,session,number(obj,"x",-29999984,29999984),
                    number(obj,"y",-2048,2048),number(obj,"z",-29999984,29999984),"",0);
        }
        String id = string(obj,"block");
        if (!id.matches("[a-z0-9_.-]+:[a-z0-9_/.-]+") || id.length()>160)
            throw new IllegalArgumentException("Use a block ID like minecraft:oak_log");
        return new Command(action,session,0,0,0,id,number(obj,"count",1,64));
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
