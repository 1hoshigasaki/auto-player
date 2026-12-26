package dev.autoplayer.core;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * A one block wide shaft with a ladder. One block out, one ladder in, so the player never drops more than a block.
 * The whole column is checked first, and every block again right before it goes.
 */
final class Shaft implements Job {
    private static final int REACH = 6;
    private final World world;
    private final Body body;
    private final int x, z, top, bottom, wall;
    private int level, waited, ticks;

    Shaft(World world,Body body,int bottom) {
        this.world = world;
        this.body = body;
        this.bottom = bottom;
        x = (int) Math.floor(body.x());
        z = (int) Math.floor(body.z());
        top = level = (int) Math.floor(body.y()+.2);
        Go.check(level>bottom,"The shaft must go down");
        int side = -1;
        for (int s=0;s<4 && side<0;s++) if (clearTo(world,x,top,z,bottom,s)<=bottom) side = s;
        wall = side;
        Go.check(wall>=0,"This column has a cave, fluid, machine or loose wall");
        Go.check(body.ladders()>=level-bottom,"Need "+(level-bottom)+" ladders");
    }
    @Override public String name() { return "Shaft down to "+bottom; }

    private static boolean rock(World world,int x,int y,int z) {
        return world.loaded(x,y,z) && world.solid(x,y,z) && world.breakable(x,y,z) && !world.liquid(x,y,z);
    }
    /** Lowest standing height that is safe to dig to with ladders on this side. */
    private static int clearTo(World world,int x,int top,int z,int bottom,int side) {
        int y = top;
        while (y>bottom) {
            int c = y-1;
            if (c<2 || !rock(world,x,c,z) || !rock(world,x,c-1,z) || world.falls(x,c-1,z)) break;
            int a = x+World.DX[side], b = z+World.DZ[side];
            if (!rock(world,a,c,b) || world.falls(a,c,b) || world.height(a,c,b)!=1) break;
            boolean dry = world.loaded(x,c-2,z) && !world.liquid(x,c-2,z);
            for (int s=0;s<4;s++) for (int d=0;d<2;d++) {
                int nx = x+World.DX[s], nz = z+World.DZ[s];
                dry &= world.loaded(nx,c-d,nz) && !world.liquid(nx,c-d,nz) && !world.hazard(nx,c-d,nz);
            }
            if (!dry) break;
            y--;
        }
        return y;
    }
    private static boolean taken(World world,int x,int y,int z) {
        for (int a=-3;a<=3;a++) for (int c=-2;c<=2;c++) for (int b=-3;b<=3;b++)
            if (world.climbable(x+a,y+c,z+b) || world.solid(x+a,y+c,z+b) && !world.breakable(x+a,y+c,z+b) && !world.plant(x+a,y+c,z+b)) return true;
        return false;
    }
    /** Best column near a point, going no deeper than asked. Reads loaded blocks only. */
    static Map<String,Object> probe(World world,int x,int y,int z) {
        int[] best = null;
        int most = 0, gap = 0;
        for (int dx=-REACH;dx<=REACH;dx++) for (int dz=-REACH;dz<=REACH;dz++) {
            int a = x+dx, b = z+dz, top = world.layers()-1;
            if (!world.loaded(a,y,b)) continue;
            while (top>1 && !world.solid(a,top-1,b) && !world.liquid(a,top-1,b)) top--;
            if (!rock(world,a,top-1,b) || world.height(a,top-1,b)!=1 || world.plant(a,top-1,b) || taken(world,a,top,b)) continue;
            for (int side=0;side<4;side++) {
                int depth = top-clearTo(world,a,top,b,y,side), far = dx*dx+dz*dz;
                if (depth>most || depth==most && best!=null && far<gap) { best = new int[]{a,top,b}; most = depth; gap = far; }
            }
        }
        Go.check(best!=null,"No safe place for a shaft here");
        Map<String,Object> found = new LinkedHashMap<>();
        found.put("top",best);
        found.put("bottom",new int[]{best[0],best[1]-most,best[2]});
        return found;
    }

    private String end(String why) {
        body.rest();
        body.keys(false,false,false);
        return why;
    }
    @Override public String tick() {
        int feet = (int) Math.floor(body.y()+.2);
        if ((int) Math.floor(body.x())!=x || (int) Math.floor(body.z())!=z) return end("Left the shaft column at "+feet);
        if (++waited>400) return end("Shaft is stuck at "+level);
        ticks++;
        if (feet>level || !body.ground() && !body.climbing()) {
            body.rest();
            body.keys(false,false,false);
            return null;  // Still on the way down.
        }
        if (feet<level) {
            if (feet<level-2 || feet<bottom) return end("Fell to "+feet);
            level = feet;
            waited = 0;
        }
        double gap = Math.hypot(x+.5-body.x(),z+.5-body.z());
        if (gap>.15 && level==top) {
            body.rest();
            body.look(x+.5,level+1.62,z+.5);
            body.keys(true,false,true);
            return null;
        }
        body.keys(false,false,false);
        for (int y=Math.min(top-1,level+2);y>=level;y--) if (!world.climbable(x,y,z)) {
            body.rest();
            if (body.ladders()<1) return end("Out of ladders at "+level);
            if (ticks%5==0) body.ladder(x,y,z,wall);  // Give the server time to answer the last attempt.
            return null;
        }
        if (level<=bottom) return end("Shaft finished at "+level);
        if (!world.solid(x,level-1,z)) {
            body.rest();
            level--;
            waited = 0;
            return null;
        }
        if (clearTo(world,x,level,z,level-1,wall)>=level) return end("The next block is no longer safe at "+level);
        body.dig(x,level-1,z,false);
        return null;
    }
}
