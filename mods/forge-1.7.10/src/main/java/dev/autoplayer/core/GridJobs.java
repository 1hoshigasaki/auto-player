package dev.autoplayer.core;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Crafting CPUs, orders and totals of a network. */
public final class GridJobs {
    public static final int PAGE = 500, OPEN = 200, MISSING = 64;

    /** One crafting CPU, as far as an order cares. Adds: it works on the same product already and takes more of it. */
    public static final class Cpu {
        final boolean busy, adds;
        final long bytes, used;
        public Cpu(boolean busy,boolean adds,long bytes,long used) { this.busy = busy; this.adds = adds; this.bytes = bytes; this.used = used; }
        boolean takes(long need) { return busy ? adds && bytes-used>=need : bytes>=need; }
    }
    /** AE2 only says no here. The words are those of 1.20.1, the scripts look for them. */
    public static String refusal(List<Cpu> cpus,long need) {
        if (cpus.isEmpty()) return "NO_CPU_FOUND";
        for (Cpu cpu : cpus) if (cpu.takes(need)) return "MISSING_INGREDIENT";  // There was room, so the goods went away meanwhile.
        return "NO_SUITABLE_CPU_FOUND";
    }
    /** A job may only go when no machine owes it anything. One that a person has paused stays. */
    public static boolean idle(boolean busy,int waiting,boolean paused) { return busy && waiting==0 && !paused; }

    public static long missing(long planned,long there) { return Math.max(0,planned-Math.max(0,there)); }
    /** Goods that differ only in their NBT share a name. */
    public static void add(Map<String,Object> all,String id,long count,int most) {
        if (count<=0 || !all.containsKey(id) && all.size()>=most) return;
        all.put(id,plus(all.containsKey(id) ? (Long) all.get(id) : 0,count));
    }
    /** Some cells hold the largest number there is. Two of them must not turn negative. */
    public static long plus(long a,long b) {
        long sum = a+b;
        return a>0 && b>0 && sum<0 ? Long.MAX_VALUE : sum;
    }
    /** Used bytes, all bytes, used types, all types. */
    public static long[] room(List<long[]> cells) {
        long[] all = new long[4];
        for (long[] cell : cells) for (int i=0;i<4;i++) all[i] = plus(all[i],cell[i]);
        return all;
    }
    /** Channels that leave the controller: what each cable at one of its faces carries. */
    public static int channels(List<Integer> faces) {
        int all = 0;
        for (int n : faces) all += n;
        return all;
    }

    /** Pages count from 1. */
    public static boolean shown(int index,int page) { return index>=(page-1)*PAGE && index<page*PAGE; }
    public static Map<String,Object> row(Object... pairs) {
        Map<String,Object> m = new LinkedHashMap<>();
        for (int i=0;i<pairs.length;i+=2) m.put((String) pairs[i],pairs[i+1]);
        return m;
    }
}
