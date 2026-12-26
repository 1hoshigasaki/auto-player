package dev.autoplayer.core;

import java.util.Arrays;

/** The rules for walking and digging, on top of the world. With a memory for one search, because it asks for the same blocks again and again. */
final class Ground implements Lane.Rock {
    static final int FULL = 1, LOW = 2, SOLID = 4, WATER = 8, HAZARD = 16, CLIMB = 32, BREAK = 64, FALLS = 128, UNKNOWN = 256, LAVA = 512;
    static final double NEVER = 1e9;
    private static final int[][] SIDES = {{0,1,0},{0,-1,0},{1,0,0},{-1,0,0},{0,0,1},{0,0,-1}};
    final World world;
    private final Table memory, prices;
    private static final int CLOSED = 1<<28, EDGE = CLOSED+1;
    private World.Kind ores;
    /** Set when a rule asked for ground that is not loaded. */
    boolean border;

    Ground(World world,boolean remember) {
        this.world = world;
        memory = remember ? new Table(1<<12) : null;
        prices = remember ? new Table(1<<12) : null;
    }
    Ground ores(World.Kind ores) { this.ores = ores; return this; }

    /** From a block position to one number. Good for the whole world of 1.7.10. */
    static long key(int x,int y,int z) { return (x&0x3FFFFFFL)<<36 | (z&0x3FFFFFFL)<<10 | y&0x3FFL; }

    /** Numbers by position, without objects. */
    static final class Table {
        private long[] keys;
        private int[] values;
        int size;
        Table(int room) { keys = new long[room]; values = new int[room]; Arrays.fill(values,-1); }
        private int slot(long key) {
            long h = key*0x9E3779B97F4A7C15L;
            int at = (int) (h>>>40)&keys.length-1;
            while (values[at]>=0 && keys[at]!=key) at = at+1&keys.length-1;
            return at;
        }
        int get(long key) { return values[slot(key)]; }
        void put(long key,int value) {
            int at = slot(key);
            if (values[at]<0) size++;
            keys[at] = key;
            values[at] = value;
            if (size*2<keys.length) return;
            long[] k = keys;
            int[] v = values;
            keys = new long[k.length*2];
            values = new int[k.length*2];
            Arrays.fill(values,-1);
            for (int i=0;i<k.length;i++) if (v[i]>=0) { int s = slot(k[i]); keys[s] = k[i]; values[s] = v[i]; }
        }
    }

    int look(int x,int y,int z) {
        if (memory==null) return read(x,y,z);
        long key = key(x,y,z);
        int known = memory.get(key);
        if (known<0) memory.put(key,known = read(x,y,z));
        return known;
    }
    private int read(int x,int y,int z) {
        if (y<0) return HAZARD;  // The void.
        if (y>=world.layers()) return 0;
        if (!world.loaded(x,y,z)) return UNKNOWN;
        int f = 0;
        if (world.liquid(x,y,z)) f |= world.hazard(x,y,z) ? LAVA|HAZARD : WATER;
        else if (world.hazard(x,y,z)) f |= HAZARD;
        if (world.crop(x,y,z)>0) f |= HAZARD;  // Some crops hurt, and a fall or a run tramples them.
        if (world.climbable(x,y,z)) f |= CLIMB;
        if (world.solid(x,y,z)) {
            double top = world.height(x,y,z);
            f |= SOLID;
            if (top>.5 && top<=1) f |= FULL;
            else if (top<=.5) f |= LOW;
        }
        if (world.breakable(x,y,z)) f |= BREAK;
        if (world.falls(x,y,z)) f |= FALLS;
        return f;
    }
    /** The body fits through. */
    boolean fits(int x,int y,int z) {
        int f = look(x,y,z);
        if ((f&UNKNOWN)!=0) border = true;
        return (f&(SOLID|HAZARD|UNKNOWN))==0;
    }
    @Override public boolean floor(int x,int y,int z) { return (look(x,y,z)&(FULL|HAZARD))==FULL; }
    boolean low(int x,int y,int z) { return (look(x,y,z)&(LOW|HAZARD))==LOW; }
    boolean water(int x,int y,int z) { return (look(x,y,z)&WATER)!=0; }
    boolean climb(int x,int y,int z) { return (look(x,y,z)&CLIMB)!=0; }
    boolean hurts(int x,int y,int z) { return (look(x,y,z)&HAZARD)!=0; }
    @Override public boolean ore(int x,int y,int z) { return ores!=null && world.loaded(x,y,z) && ores.at(x,y,z); }
    @Override public boolean bad(int x,int y,int z) {
        int f = look(x,y,z);
        return (f&(UNKNOWN|WATER|HAZARD|CLIMB))!=0 || (f&SOLID)!=0 && (f&BREAK)==0;
    }

    /** Whether breaking this block would let in a liquid, or opens onto something unknown. */
    boolean floods(int x,int y,int z) {
        for (int[] d : SIDES) {
            int f = look(x+d[0],y+d[1],z+d[2]);
            if ((f&UNKNOWN)!=0) { border = true; return true; }
            if ((f&LAVA)!=0 || (f&WATER)!=0 && d[1]>=0) return true;
        }
        return false;
    }
    /** Ticks to make room here, 0 when there is room, NEVER when it must stay. */
    double clear(int x,int y,int z,boolean dig) {
        if (fits(x,y,z)) return 0;
        if (!dig) return NEVER;
        if (prices==null) return price(x,y,z);
        long key = key(x,y,z);
        int known = prices.get(key);
        if (known<0) {
            boolean before = border;
            border = false;
            double cost = price(x,y,z);
            prices.put(key,known = cost<NEVER ? (int) Math.round(cost*16) : border ? EDGE : CLOSED);
            border |= before;
        } else if (known==EDGE) border = true;
        return known>=CLOSED ? NEVER : known/16.0;
    }
    private double price(int x,int y,int z) {
        int f = look(x,y,z);
        if ((f&(UNKNOWN|HAZARD))!=0 || (f&BREAK)==0 || floods(x,y,z)) return NEVER;
        double cost = 2+world.effort(x,y,z);
        // Sand and gravel come down after it. Up to three blocks are just more work.
        int above = y+1;
        while ((look(x,above,z)&FALLS)!=0) {
            if (above-y>3 || floods(x,above,z)) return NEVER;
            cost += 8+world.effort(x,above,z);
            above++;
        }
        return cost;
    }
    /** Room for a player with the feet in this cell, on something that holds. */
    boolean stands(int x,int y,int z) {
        if (low(x,y,z)) return fits(x,y+1,z) && fits(x,y+2,z);
        return fits(x,y,z) && fits(x,y+1,z) && (floor(x,y-1,z) || climb(x,y,z) || water(x,y,z));
    }
}
