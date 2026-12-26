package dev.autoplayer.core;

import java.util.HashSet;
import java.util.Set;

/** Walks to what lies around. Never digs or builds for it. */
final class Gather implements Job {
    private static final int MOST = 300;
    private final World world;
    private final Body body;
    private final Set<String> seen = new HashSet<>();
    private Go go;
    private int ticks;

    Gather(World world,Body body) { this.world = world; this.body = body; }
    @Override public String name() { return "Pick up drops"; }
    @Override public String tick() {
        ticks++;
        if (go!=null) {
            if (go.tick()==null) return null;
            go = null;
        }
        body.rest();
        body.keys(false,body.wet(),false);
        if (ticks<20) return null;  // Drops need a moment to appear and to be allowed into the bag.
        int[] drop = ticks<MOST ? body.drop() : null;
        if (drop==null || !seen.add(Snake.key(drop[0],drop[1],drop[2]))) return "Picked up";
        go = new Go(world,body,Goal.near(drop[0],drop[1],drop[2],1),false,false,200,"");
        return null;
    }
}
