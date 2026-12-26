package dev.autoplayer.core;

import java.util.Map;
import java.util.TreeMap;

/** Right clicks with one item on a block, on a creature or into the air, as the player does it. For scanners, wands, sigils, orbs, knives and spawn items. */
public final class Use implements Errand {
    public interface Hand {
        boolean hold(String item);
        double health();
        /** One click with what is in the hand. False when the target cannot be seen or reached. */
        boolean block(int x,int y,int z,String side);
        /** The nearest creature of this name in reach. */
        boolean creature(String name);
        void air();
        /** The item is in use, like a drawn bow. */
        boolean using();
        /** Holds the use button. Keeps the eyes on the target of the last click. */
        void press(boolean on);
        void sneak(boolean on);
        Map<String,Integer> bag();
    }
    /** Without a time an item is held until it is done, but not longer than this. */
    static final int GAP = 5, PATIENCE = 100, SETTLE = 6;
    /** Hearts that the use itself may cost. Below this it stops. */
    static final double SAFE = 10;
    private final Hand hand;
    private final Command c;
    private final Map<String,Integer> before;
    private final double health;
    private int done, waited, held, dressed;
    private boolean holding, over;
    private String why = "";

    public Use(Hand hand,Command c) {
        this.hand = hand;
        this.c = c;
        before = hand.bag();
        health = hand.health();
        Go.check(before.getOrDefault(whole(c.block),0)>0,"Missing "+c.block);
        Go.check(!bleeds(c.block) || health>SAFE,"Too little health for this");
    }
    private static String whole(String id) { return id.indexOf(':')==id.lastIndexOf(':') ? id+":0" : id; }
    /** Items that take their price in health. */
    static boolean bleeds(String id) { String s = id.toLowerCase(java.util.Locale.ROOT); return s.contains("sacrific") || s.contains("bloodorb") || s.contains("dagger"); }

    @Override public void end() { hand.press(false); hand.sneak(false); }
    @Override public Map<String,Object> tick() {
        if (holding) {
            held++;
            boolean enough = held>=(c.depth>0 ? c.depth : PATIENCE);
            if (hand.using() && !enough) { hand.press(true); return null; }
            hand.press(false);
            holding = false;
            waited = 0;
            return null;
        }
        if (over || done>=c.count) return ++waited<SETTLE ? null : report();
        hand.sneak(c.kind.equals("sneak"));
        // The server has to see the item and the sneaking first.
        if (dressed++<3) { Go.check(hand.hold(c.block),"Missing "+c.block); return null; }
        if (done>0 && waited++<GAP) return null;
        // Losing health while the item is used means that the item costs it, or something bites.
        if (hand.health()<=SAFE && (bleeds(c.block) || hand.health()<health)) return stop("Stopped at "+hand.health()+" health");
        if (!hand.hold(c.block)) return stop("Used up");
        boolean hit = true;
        if (c.placed) hit = hand.block(c.x,c.y,c.z,c.side);
        else if (!c.note.isEmpty()) hit = hand.creature(c.note);
        else hand.air();
        if (!hit) {
            Go.check(done>0,c.placed ? "Block must be visible and within reach" : "No "+c.note+" within reach");
            return stop("The target is gone");
        }
        done++;
        waited = held = 0;
        // Some things have to be held. The button goes down at once, or the game lets go. With nothing to hold it would click again.
        holding = hand.using();
        if (holding) hand.press(true);
        return null;
    }
    private Map<String,Object> stop(String why) { this.why = why; over = true; waited = 0; return null; }
    private Map<String,Object> report() {
        Map<String,Integer> after = hand.bag(), gone = new TreeMap<>(Gain.of(after,before));
        Map<String,Object> row = Flight.row("used",c.block,"clicks",done,"got",Gain.of(before,after),"spent",gone,"health",hand.health());
        if (!why.isEmpty()) row.put("note",why);
        return row;
    }
}
