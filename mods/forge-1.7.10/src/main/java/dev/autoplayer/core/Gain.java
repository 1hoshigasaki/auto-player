package dev.autoplayer.core;

import java.util.Map;
import java.util.TreeMap;

/** What came into the bag between two looks, and which items are loot bags. */
public final class Gain {
    /** Free slots that stay free. A full bag would drop the rest on the floor. */
    public static final int SPARE = 3;

    public static Map<String,Integer> of(Map<String,Integer> before,Map<String,Integer> after) {
        Map<String,Integer> all = new TreeMap<>();
        for (Map.Entry<String,Integer> e : after.entrySet()) {
            int more = e.getValue()-before.getOrDefault(e.getKey(),0);
            if (more>0) all.put(e.getKey(),more);
        }
        return all;
    }
    /** Free slots to have before one more bag: one of Thaumcraft gives 8 to 12 stacks, the others up to 8. */
    public static int room(String id) { return id.startsWith("Thaumcraft:") ? 12 : 8; }
    /** Bags of Enhanced LootBags and Thaumcraft. Both open with a right click and throw their content at the feet. */
    public static boolean bag(String id) { return id.startsWith("enhancedlootbags:lootbag:") || id.startsWith("Thaumcraft:ItemLootBag:"); }
}
