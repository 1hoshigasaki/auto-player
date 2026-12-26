package dev.autoplayer.core;

import java.util.Arrays;
import java.util.Collection;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** What to eat. Food that was eaten often is worth less, so the least eaten one goes first. */
public final class Meal {
    /** Eat from here on. Below 7 there is no sprinting, and at 2 the bot stops. */
    public static final int FROM = 14;
    static final int FULL = 20, NEED = 6;
    /** The axe of Extra Utilities feeds whoever holds it, 1 point every 40 ticks. */
    public static final String AXE = "ExtraUtilities:defoliageAxe:0";

    public static final class Food {
        final String id;
        /** Hunger points for this player now, and before the loss for repeating. */
        public final int now, full;
        /** How often it was among the last meals. */
        public final int eaten;
        public Food(String id,int now,int full,int eaten) { this.id = id; this.now = now; this.full = full; this.eaten = eaten; }
    }
    private static final Set<String> BAD = new HashSet<>(Arrays.asList("minecraft:rotten_flesh:0","minecraft:poisonous_potato:0","minecraft:spider_eye:0",
            "minecraft:chicken:0","minecraft:fish:3"));
    /** Goes into the quest and the trade for the healing axe. */
    private static final Set<String> KEPT = new HashSet<>(Arrays.asList("harvestcraft:heartybreakfastItem:0","harvestcraft:supremepizzaItem:0","harvestcraft:rainbowcurryItem:0",
            "harvestcraft:beefwellingtonItem:0","harvestcraft:sausageinbreadItem:0","harvestcraft:delightedmealItem:0","harvestcraft:epicbaconItem:0","harvestcraft:meatfeastpizzaItem:0",
            "harvestcraft:firmtofuItem:0","harvestcraft:silkentofuItem:0","minecraft:golden_apple:0","minecraft:golden_apple:1"));
    public static boolean bad(String id) { return BAD.contains(Junk.full(id)); }
    public static boolean kept(String id) { return KEPT.contains(Junk.full(id)); }

    /** The next bite, or null when nothing fits. With a wish only that one counts. */
    static Food pick(Collection<Food> bag,int hunger,String wish,Collection<String> refused) {
        Food best = null;
        int room = FULL-hunger;
        if (room<=0) return null;
        for (Food f : bag) {
            if (f.now<1 || refused.contains(f.id)) continue;
            if (!wish.isEmpty()) { if (f.id.equals(Junk.full(wish))) return f; continue; }
            if (bad(f.id) || kept(f.id) && hunger>NEED || f.now>room && hunger>FROM) continue;
            if (best==null || before(f,best,room)) best = f;
        }
        return best;
    }
    private static boolean before(Food a,Food b,int room) {
        if (kept(a.id)!=kept(b.id)) return kept(b.id);
        if (a.now<a.full!=b.now<b.full) return b.now<b.full;
        if (a.eaten!=b.eaten) return a.eaten<b.eaten;
        int x = worth(a,room), y = worth(b,room);
        return x!=y ? x>y : a.id.compareTo(b.id)<0;
    }
    /** What it fills, less what would go to waste. */
    private static int worth(Food f,int room) { return Math.min(f.now,room)-Math.max(0,f.now-room); }

    /** Order for the kitchen: what was eaten least, then what fills most. */
    static void rank(List<Food> dishes) {
        dishes.sort((a,b) -> a.now<a.full!=b.now<b.full ? (a.now<a.full ? 1 : -1) : a.eaten!=b.eaten ? a.eaten-b.eaten : a.now!=b.now ? b.now-a.now : a.id.compareTo(b.id));
    }
}
