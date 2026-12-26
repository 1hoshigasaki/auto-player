package dev.autoplayer.core;

import java.util.Arrays;
import java.util.Collection;
import java.util.HashSet;
import java.util.Set;
import java.util.regex.Pattern;

/** What may be destroyed and what may be taken down. The script cannot widen these lists. */
public final class Junk {
    private static final Set<String> TRASH = new HashSet<>(Arrays.asList("minecraft:cobblestone:0","minecraft:stone:0","minecraft:dirt:0","minecraft:dirt:1","minecraft:gravel:0",
            "minecraft:sand:0","minecraft:sand:1","minecraft:sandstone:0","minecraft:netherrack:0","minecraft:soul_sand:0","minecraft:end_stone:0","minecraft:snowball:0",
            "minecraft:wheat_seeds:0","minecraft:rotten_flesh:0","minecraft:poisonous_potato:0","minecraft:spider_eye:0"));
    /** Marble, basalt and granite as they come out of the ground: the stone and its cobble, not the bricks. */
    private static final Pattern ROCK = Pattern.compile("gregtech:gt\\.(blockstones|blockgranites):(0|1|8|9)");
    /** Dust of plain rock, by its ore dictionary name. */
    private static final Pattern DUST = Pattern.compile("dust(Small|Tiny)?(Stone|Netherrack|Endstone|Basalt|Marble|GraniteBlack|GraniteRed)");
    private static final Pattern PARTS = Pattern.compile("minecraft:(chest|furnace|crafting_table|hopper|ladder|torch|brick_block):0"
            +"|gregtech:gt\\.blockcasings[A-Za-z0-9]*:[0-9]+");
    public static final String MACHINES = "gregtech:gt.blockmachines:";

    /** An id without a number means 0. */
    public static String full(String id) { return id.indexOf(':')==id.lastIndexOf(':') ? id+":0" : id; }
    /** Extra holds exact names that the person who started the game has allowed. */
    public static boolean disposable(String id,Collection<String> ores,Collection<String> extra) {
        if (TRASH.contains(full(id)) || ROCK.matcher(id).matches() || extra.contains(full(id))) return true;
        // All its names must be harmless. An item that is also an ingot or a circuit stays.
        if (ores.isEmpty()) return false;
        for (String ore : ores) if (!DUST.matcher(ore).matches()) return false;
        return true;
    }
    /** Reads the list of extra names. Anything that is not an exact name with its number is left out. */
    public static Set<String> list(String text) {
        Set<String> all = new HashSet<>();
        for (String id : text.split(",")) if (Command.named(id.trim()) && full(id.trim()).equals(id.trim())) all.add(id.trim());
        return all;
    }
    /** Machines need an owner check on top, everything else is only a plain part. */
    public static boolean movable(String id) { return PARTS.matcher(full(id)).matches() || machine(id); }
    public static boolean machine(String id) { return id.matches(Pattern.quote(MACHINES)+"[0-9]+"); }
}
