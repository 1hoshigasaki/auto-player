package dev.autoplayer.core;

/** Which slots of a device may be used, and which one to take. */
public final class GridSlots {
    /** Import and export bus: one slot, four more with each capacity card. An ore filter card replaces them all. */
    public static int bus(int cards,boolean ore,int size) { return ore ? 0 : Math.min(1+4*Math.max(0,cards),size); }
    /** Storage bus: two rows, one more with each card. */
    public static int storage(int cards,boolean ore,int size) { return ore ? 0 : Math.min(18+9*Math.max(0,cards),size); }
    /** Interface: one row of patterns, one more with each pattern card. */
    public static int patterns(int rows,int wide,int size) { return Math.max(0,Math.min(rows*wide,size)); }

    /** The slot that has it already, else the first free one when it is to go in, else -1. */
    public static int choose(String[] held,int usable,String id,boolean add) {
        for (int i=0;i<held.length;i++) if (id.equals(held[i])) return i;
        for (int i=0;i<held.length && i<usable && add;i++) if (held[i]==null) return i;
        return -1;
    }
}
