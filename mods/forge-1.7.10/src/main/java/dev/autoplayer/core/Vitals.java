package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.List;

/** What the numbers of the suit mean. */
public final class Vitals {
    /** Galacticraft takes one unit every 9 ticks, first from one tank, then from the other. */
    static final int SPACING = 9;
    /** The endless tank counts as the largest number. */
    public static int seconds(int first,int second) { return (int) Math.min(Integer.MAX_VALUE,((long) first+second)*SPACING/20); }
    public static int percent(double part,double whole) { return whole<=0 ? 0 : (int) Math.round(100*Math.max(0,Math.min(1,part/whole))); }

    /** Pieces that a trip to a world without air still needs. */
    public static List<String> missing(boolean mask,boolean gear,int first,int second,int seconds) {
        List<String> all = new ArrayList<>();
        if (!mask) all.add("oxygen mask");
        if (!gear) all.add("oxygen gear");
        if (seconds(first,second)<seconds) all.add("a tank with "+seconds+" seconds of air");
        return all;
    }
}
