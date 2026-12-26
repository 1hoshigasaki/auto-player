package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/** What the AE2 commands may say. Command asks here, so the client and the server share the rules. */
public final class GridWords {
    /** Stock and orders, and building. Listed here, so nothing has to load AE2 to know them. */
    public static final Set<String> STOCK = Command.set("ae_info","ae_store","ae_take","ae_request","ae_cancel");
    public static final Set<String> BUILD = Command.set("ae_place","ae_remove","ae_pattern","ae_forget","ae_filter","ae_setting","ae_card","ae_tunnel","ae_nodes");
    /** Bees. Here too, so that a missing Forestry does not take the whole workshop with it. */
    public static final Set<String> BEES = Command.set("bee_bag","bee_read","bee_scoop","bee_put","bee_take","bee_fetch","bee_scan");
    /** Armor, space and magic: the armor itself, things of Galacticraft, and the rest. */
    public static final Set<String> SUIT = Command.set("vitals","wear","doff","augment","charge"), SPACE = Command.set("launch","unload","board","refuel"), MAGIC = Command.set("pedestal","toss");
    /** Wishes on top of a recipe and its product. */
    private static final int EXTRA = 20, LONGEST = 1500;

    /** A recipe with its product and wishes, or a product with an ingredient. */
    public static boolean composed(String action) { return action.equals("ae_pattern") || action.equals("ae_forget"); }
    /** Zero takes a filter out, and makes a tunnel an input. */
    public static int least(String action) { return action.equals("ae_filter") || action.equals("ae_tunnel") ? 0 : 1; }
    public static int most(String action) {
        switch (action) {
            case "ae_request": case "ae_filter": return 1000000;
            case "ae_tunnel": return 65535;
            case "ae_pattern": case "ae_nodes": return 1024;
            case "census": return Tally.MOST;
            default: return 64;
        }
    }
    /** Names may hold a bar themselves, like BuildCraft|Core:engine. A piece without a colon belongs to the next one. */
    public static List<String> split(String text) {
        List<String> all = new ArrayList<>();
        String open = "";
        for (String piece : text.split("\\|",-1)) {
            open += piece;
            if (open.indexOf(':')<0) { open += "|"; continue; }
            all.add(open);
            open = "";
        }
        if (!open.isEmpty()) all.add(open);  // It has no colon, so the check refuses it.
        return all;
    }
    /** One or more whole names with bars between them. */
    public static boolean sound(String text) {
        if (text.length()>LONGEST+200) return false;
        List<String> all = split(text);
        if (all.isEmpty() || all.size()>EXTRA+2) return false;
        for (String id : all) if (!Command.named(id)) return false;
        return true;
    }

    /** Setting and value of a text like ae2:blocking_mode/yes. */
    public static String[] setting(String text) {
        String[] words = text.substring(text.indexOf(':')+1).split("/",-1);
        if (words.length!=2 || words[0].isEmpty() || words[1].isEmpty()) throw new IllegalArgumentException("Write it like ae2:blocking_mode/yes");
        return new String[]{words[0].toLowerCase(Locale.ROOT),words[1]};
    }
    /** The scripts use the names of 1.20.1. Only this one differs. */
    public static String settingName(String name) { return name.equals("blocking_mode") ? "BLOCK" : name.toUpperCase(Locale.ROOT); }
    public static int number(String text) {
        if (!text.matches("-?[0-9]{1,9}")) throw new IllegalArgumentException("Expected a number");
        return Integer.parseInt(text);
    }

    /** AE2 and its add-ons in this pack. */
    public static boolean ours(String id) { return id.matches("(appliedenergistics2|ae2fc|thaumicenergistics|neenergistics|ae2wct|betterp2p):.+"); }
}
