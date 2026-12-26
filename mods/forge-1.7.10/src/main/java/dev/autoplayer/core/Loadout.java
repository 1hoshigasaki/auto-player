package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Order of the hotbar: hammer, pickaxe or a second hammer, shovel, ladders, axe, spare pickaxe. The same as in the 1.20.1 bridge. */
public final class Loadout {
    /** Speeds are 0 when the tool does not fit that ground. */
    public static final class Tool {
        final String name;
        final double stone, dirt, wood;
        final boolean broad, ladder;
        public Tool(String name,double stone,double dirt,double wood,boolean broad,boolean ladder) {
            this.name = name;
            this.stone = stone;
            this.dirt = dirt;
            this.wood = wood;
            this.broad = broad;
            this.ladder = ladder;
        }
    }
    /** Pairs of slots to swap, one after the other. */
    public final List<int[]> swaps = new ArrayList<>();
    public final Map<String,Object> held = new LinkedHashMap<>();
    private final Tool[] bag;
    private final boolean[] used;

    public Loadout(Tool[] slots) {
        bag = slots.clone();
        used = new boolean[bag.length];
        put(0,"mining_hammer",t -> t.broad ? t.stone : 0);
        if (!put(1,"pickaxe",t -> t.broad ? 0 : t.stone)) put(1,"spare_hammer",t -> t.broad ? t.stone : 0);
        put(2,"spade",t -> t.stone>=t.dirt ? 0 : t.dirt+(t.broad ? 100 : 0));
        put(4,"axe",t -> t.stone>=t.wood || t.dirt>=t.wood ? 0 : t.wood);
        Go.check(!held.isEmpty(),"No digging tools in the bag");
        put(3,"ladder",t -> t.ladder ? 1 : 0);
        put(5,"spare_pickaxe",t -> t.broad ? 0 : t.stone);
    }
    private interface Worth { double of(Tool tool); }
    private boolean put(int slot,String kind,Worth worth) {
        int best = -1;
        double most = 0;
        for (int i=0;i<bag.length;i++) if (bag[i]!=null && !used[i]) {
            double value = worth.of(bag[i]);
            if (value>most || value==most && value>0 && i==slot) { most = value; best = i; }
        }
        if (best<0) return false;
        if (best!=slot) {
            Tool other = bag[slot];
            bag[slot] = bag[best];
            bag[best] = other;
            swaps.add(new int[]{best,slot});
        }
        used[slot] = true;
        held.put(kind,bag[slot].name);
        return true;
    }
}
