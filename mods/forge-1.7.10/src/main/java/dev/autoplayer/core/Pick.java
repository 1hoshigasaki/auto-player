package dev.autoplayer.core;

import java.util.function.BooleanSupplier;

/** Goes to one block and digs it out. */
final class Pick implements Job {
    private final World world;
    private final Body body;
    private final int x, y, z;
    private final boolean dig, place, soak;
    private final BooleanSupplier there;
    private Go go;
    private int waited, blind;
    private boolean close;
    boolean done;

    /** Soak means that water may come in, because the block lies under water anyway. Lava never may. */
    Pick(World world,Body body,int x,int y,int z,boolean dig,boolean place,boolean soak,BooleanSupplier there) {
        this.world = world;
        this.body = body;
        this.x = x;
        this.y = y;
        this.z = z;
        this.dig = dig;
        this.place = place;
        this.soak = soak;
        this.there = there;
        go = way(4);
    }
    @Override public String name() { return "Dig at "+x+" / "+y+" / "+z; }
    private Go way(double reach) { return new Go(world,body,Goal.touch(x,y,z,reach),dig,place,1200,""); }
    static boolean lava(World world,int x,int y,int z) {
        for (int[] d : new int[][]{{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},{0,0,1},{0,0,-1}}) {
            int a = x+d[0], b = y+d[1], c = z+d[2];
            if (!world.loaded(a,b,c) || world.liquid(a,b,c) && world.hazard(a,b,c)) return true;
        }
        return false;
    }
    @Override public String tick() {
        if (!there.getAsBoolean()) {
            body.rest();
            done = true;
            return "Done";
        }
        if (go!=null) {
            if (go.tick()==null) return null;
            if (!go.arrived) return "Could not reach it";
            go = null;
        }
        if (soak ? lava(world,x,y,z) : new Ground(world,false).floods(x,y,z)) { body.rest(); return "Water or lava would come in"; }
        body.keys(false,body.wet() && body.y()<y,body.climbing());
        if (body.dig(x,y,z,false)) blind = 0;
        else if (++blind>10) {
            if (close) return "Something is in the way";
            close = true;
            blind = 0;
            go = way(1.9);
        }
        if (++waited>300+30*world.effort(x,y,z)) { body.rest(); return "The block does not break"; }
        return null;
    }
}
