package dev.autoplayer.core;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * An area of blocks in one layer. A floor needs clear air above it, a roof only room to walk on it.
 * Without a depth it is a square from its lowest corner, or a strip two wide that starts at a cell and runs to one side, as in the 1.20.1 bridge.
 * A square towards down is dirt for trees.
 */
final class Floor {
    static final int HEADROOM = 6, WALK = 2, WIDE = 2;
    private final World world;
    final int x, y, z, width, depth;
    final boolean soil, roof;
    /** What to lay. Empty for any plain rock or dirt. */
    final String item;
    private final World.Kind kind;
    private final int dx, dz;

    private Floor(World world,int x,int y,int z,int width,int depth,int dx,int dz,boolean soil,boolean roof,String item) {
        this.world = world;
        this.x = x;
        this.y = y;
        this.z = z;
        this.width = width;
        this.depth = depth;
        this.dx = dx;
        this.dz = dz;
        this.soil = soil;
        this.roof = roof;
        this.item = item;
        kind = item.isEmpty() || soil ? null : world.kind(item);
    }
    static Floor of(World world,Command c) {
        int n = c.count, m = c.depth, side = java.util.Arrays.asList("north","south","west","east").indexOf(c.side);
        boolean soil = c.side.equals("down"), roof = c.kind.equals("roof");
        Go.check(!soil || !roof && c.block.isEmpty(),"A floor for trees is always dirt");
        Go.check(c.y>0 && c.y+HEADROOM<world.layers(),"Outside the world");
        String item = soil ? "minecraft:dirt:0" : c.block;
        if (side<0) return new Floor(world,c.x,c.y,c.z,n,m==0 ? n : m,0,0,soil,roof,item);
        int wide = m==0 ? WIDE : m, dx = World.DX[side], dz = World.DZ[side];
        return new Floor(world,dx<0 ? c.x-n+1 : c.x,c.y,dz<0 ? c.z-n+1 : c.z,dx!=0 ? n : wide,dx!=0 ? wide : n,dx,dz,false,roof,item);
    }
    boolean strip() { return dx!=0 || dz!=0; }
    int headroom() { return roof ? WALK : HEADROOM; }
    boolean inside(int a,int b) { return a>=x && b>=z && a<x+width && b<z+depth; }

    private boolean loose(int a,int c,int b) { return world.plant(a,c,b); }
    private boolean built(int a,int c,int b) {
        return world.climbable(a,c,b) || world.crop(a,c,b)>0 || world.solid(a,c,b) && !world.breakable(a,c,b) && !loose(a,c,b);
    }
    /** Any firm natural ground will do. Digging it out to lay stone can let water in. A roof also takes whatever stands in its layer. */
    boolean laid(int a,int b) {
        if (soil) return world.soil(a,y,b);
        if (!world.solid(a,y,b) || loose(a,y,b)) return false;
        return roof || world.height(a,y,b)==1 && (world.breakable(a,y,b) || kind!=null && kind.at(a,y,b));
    }
    /** Natural things that have to go first: plants and ground above the layer, and what stands in it but is no floor. */
    boolean hinders(int a,int c,int b) {
        if (c==y) return !laid(a,b) && world.solid(a,c,b) && (loose(a,c,b) || world.breakable(a,c,b));
        return loose(a,c,b) || !world.liquid(a,c,b) && world.breakable(a,c,b);
    }
    /** A block that a new one may be put against. */
    boolean holds(int a,int c,int b) {
        return world.loaded(a,c,b) && world.solid(a,c,b) && world.height(a,c,b)==1 && !loose(a,c,b) && !world.machine(a,c,b);
    }

    void verify() {
        for (int a=x;a<x+width;a++) for (int b=z;b<z+depth;b++) for (int c=y;c<=y+headroom();c++) {
            Go.check(world.loaded(a,c,b),"The platform area is not loaded");
            String at = a+", "+c+", "+b;
            Go.check(c>y && roof || c==y && laid(a,b) || !built(a,c,b),"Something is built at "+at);
            // A log without leaves is part of a house, or a stump that a person should look at.
            Go.check(c>y && roof || !world.log(a,c,b) || Harvest.tree(world,new int[]{a,c,b})!=null,"Logs without leaves at "+at+". Is that a house?");
            Go.check(c==y || !world.liquid(a,c,b),"Water or lava stands at "+at);
        }
    }
    Map<String,Object> report() {
        int missing = 0, above = 0;
        for (int a=x;a<x+width;a++) for (int b=z;b<z+depth;b++) {
            Go.check(world.loaded(a,y,b),"The platform area is not loaded");
            if (!laid(a,b)) missing++;
            for (int c=y+1;c<=y+headroom();c++) if (hinders(a,c,b)) above++;
        }
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("missing",missing);
        row.put("above",above);
        if (strip()) row.put("land",land());
        return row;
    }

    private int top(int a,int b) {
        for (int up=HEADROOM;up>=-2;up--) {
            if (world.liquid(a,y+up,b)) return Integer.MIN_VALUE;
            if (world.solid(a,y+up,b) && !loose(a,y+up,b)) return up;
        }
        return Integer.MIN_VALUE;
    }
    /** Cells until there is dry ground all the way to the far end, one step up or down at most. -1 when no bridge fits. */
    private int land() {
        int length = dx!=0 ? width : depth, across = dx!=0 ? depth : width, n = length;
        int fx = dx<0 ? x+width-1 : x, fz = dz<0 ? z+depth-1 : z, sx = dx!=0 ? 0 : 1, sz = dx!=0 ? 1 : 0;
        while (n>0) {
            boolean dry = true;
            for (int j=0;j<across;j++) dry &= top(fx+dx*(n-1)+sx*j,fz+dz*(n-1)+sz*j)!=Integer.MIN_VALUE;
            if (!dry) break;
            n--;
        }
        if (n==length) return -1;
        for (int j=0;j<across;j++) if (Math.abs(top(fx+dx*n+sx*j,fz+dz*n+sz*j))>1) return -1;
        for (int i=0;i<n;i++) for (int j=0;j<across;j++) for (int up=0;up<=HEADROOM;up++) {
            int a = fx+dx*i+sx*j, b = fz+dz*i+sz*j;
            if (built(a,y+up,b) || world.liquid(a,y+up,b)) return -1;
        }
        return n;
    }
}
