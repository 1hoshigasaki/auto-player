package dev.autoplayer.core;

import java.util.HashSet;
import java.util.Set;

/** Digs a block such as clay from the bed of a river or lake. Goes up for air in between. */
final class Scoop implements Diver {
    private static final int WIDE = 14, LOW = 140;
    private final World world;
    private final Body body;
    private final World.Kind kind;
    private final int count;
    private final Set<String> banned = new HashSet<>();
    private Pick pick;
    private Go air;
    private Gather gather;
    private int[] target;
    private int got, ticks, fails;

    Scoop(World world,Body body,String id,int count) {
        this.world = world;
        this.body = body;
        this.count = count;
        kind = world.kind(id);
    }
    @Override public String name() { return "Scoop · "+got+" / "+count; }
    @Override public String tick() {
        if (air!=null || body.air()<LOW) {
            if (air==null) { air = new Go(world,body,Goal.air(world),false,false,600,""); body.rest(); pick = null; }
            if (body.air()<290 && !body.ground() && !world.liquid((int) Math.floor(body.x()),(int) Math.floor(body.y()+1.62),(int) Math.floor(body.z()))) {
                body.keys(false,true,false);
                return null;
            }
            if (body.air()<290 && air.tick()==null) return null;
            if (body.air()<290) return "Out of air after "+got;
            air = null;
        }
        if (gather!=null) return gather.tick()==null ? null : "Scooped "+got+" from the water";
        if (got>=count || ++ticks>4800 || body.free()<2 || fails>12) { pick = null; gather = new Gather(world,body); return null; }
        if (pick==null) {
            target = nearest();
            if (target==null) { gather = new Gather(world,body); return null; }
            final int[] c = target;
            pick = new Pick(world,body,c[0],c[1],c[2],false,false,true,() -> kind.at(c[0],c[1],c[2]));
        }
        if (pick.tick()==null) return null;
        if (pick.done) { got++; fails = 0; }
        else { banned.add(Snake.key(target[0],target[1],target[2])); fails++; }
        pick = null;
        return null;
    }
    private int[] nearest() {
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        int[] best = null;
        double least = Double.MAX_VALUE;
        for (int a=x-WIDE;a<=x+WIDE;a++) for (int c=y-10;c<=y+4;c++) for (int b=z-WIDE;b<=z+WIDE;b++) {
            double gap = Math.abs(a-x)+Math.abs(b-z)+1.5*Math.abs(c-y);
            if (gap>=least || !world.loaded(a,c,b) || !kind.at(a,c,b) || banned.contains(Snake.key(a,c,b)) || Pick.lava(world,a,c,b)) continue;
            // Only what lies open at the top. Everything else is for mine.
            if (world.solid(a,c+1,b)) continue;
            least = gap;
            best = new int[]{a,c,b};
        }
        return best;
    }
}
