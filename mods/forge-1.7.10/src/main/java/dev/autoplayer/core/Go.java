package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Goes somewhere. Plans, walks, and plans again when the ground was not loaded yet or something changed. */
final class Go implements Job {
    static void check(boolean ok,String why) { if (!ok) throw new IllegalArgumentException(why); }
    private static final long SLICE = 4_000_000L;
    private final World world;
    private final Body body;
    private final Goal goal;
    private final boolean dig, place;
    private final int limit;
    private final String name;
    private Finder finder;
    private Walker walker;
    private int ticks, losses, still, pauses;
    private double nearest = Double.MAX_VALUE, sx, sy, sz;
    private boolean part;
    private final List<int[]> seen = new ArrayList<>();
    private World.Kind watch;
    private final Set<String> taken = new HashSet<>();
    private double breath;
    boolean arrived;
    int expanded;

    Go(World world,Body body,Goal goal,boolean dig,boolean place,int limit,String name) {
        this.world = world;
        this.body = body;
        this.goal = goal;
        this.dig = dig;
        this.place = place;
        this.limit = limit;
        this.name = name;
    }
    /** For a dive that has to come back as well. */
    Go breath(double ticks) { breath = ticks; return this; }
    /** Counts blocks of this kind that go on the way. */
    Go watch(World.Kind kind) { watch = kind; return this; }
    int taken() {
        int n = 0;
        for (String key : taken) {
            String[] c = key.split("/");
            if (!watch.at(Integer.parseInt(c[0]),Integer.parseInt(c[1]),Integer.parseInt(c[2]))) n++;
        }
        return n;
    }
    @Override public String name() { return name; }
    boolean planning() { return finder!=null; }

    /** The cell that holds the player. At an edge the middle of the body hangs over nothing. */
    static int[] cell(World world,Body body) {
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        Ground ground = new Ground(world,false);
        if (!body.ground() || ground.stands(x,y,z)) return new int[]{x,y,z};
        int[] best = {x,y,z};
        double least = Double.MAX_VALUE;
        for (int dx=-1;dx<=1;dx++) for (int dz=-1;dz<=1;dz++) {
            double gap = Math.hypot(x+dx+.5-body.x(),z+dz+.5-body.z());
            if (Math.abs(x+dx+.5-body.x())<.81 && Math.abs(z+dz+.5-body.z())<.81 && gap<least && ground.stands(x+dx,y,z+dz)) {
                least = gap;
                best = new int[]{x+dx,y,z+dz};
            }
        }
        return best;
    }

    @Override public String tick() {
        ticks++;
        if (Math.hypot(body.x()-sx,body.z()-sz)>1.5 || Math.abs(body.y()-sy)>1.5) {
            sx = body.x();
            sy = body.y();
            sz = body.z();
            still = 0;
        } else still++;
        if (ticks>limit) return "Travel or time limit reached";
        if (still>900) return stuck();
        if (walker!=null) {
            Walker.Now now = walker.tick();
            if (now==Walker.Now.GOING) return null;
            if (now==Walker.Now.THERE) {
                if (!part) {
                    arrived = true;
                    return "Destination reached";
                }
                int[] c = cell(world,body);
                double left = goal.left(c[0],c[1],c[2]);
                // Each part of a way has to bring it closer. Otherwise it would run back and forth between two dead ends.
                if (left>=nearest-Goal.WALK && ++losses>12) return stuck();
                seen.add(c);
                nearest = Math.min(nearest,left);
            } else if (++losses>8) return stuck()+". "+walker.trouble;
            walker = null;
            pauses = 5;
        }
        if (finder==null) {
            body.rest();
            body.keys(false,body.wet(),body.climbing());
            // Let a fall or a slide end first, so the way starts where the player stands.
            if (pauses-->0 || !body.ground() && !body.wet() && !body.climbing()) return null;
            int[] c = cell(world,body);
            Finder.Options options = new Finder.Options().dig(dig).place(place ? body.blocks() : 0);
            options.seen = seen;
            options.held = body.wet() ? 300-body.air() : 0;
            options.hurry = dig;
            if (breath>0) options.breath = breath;
            if (seen.isEmpty()) seen.add(c);
            finder = new Finder(world,goal,options,c[0],c[1],c[2]);
            start = c;
        }
        body.keys(false,body.wet(),body.climbing());
        Finder.State state = finder.work(SLICE);
        if (state==Finder.State.WORKING) return null;
        expanded += finder.expanded();
        if (state==Finder.State.NOTHING) return "No way found from "+start[0]+", "+start[1]+", "+start[2]+(finder.border() ? ". The ground ahead is not loaded" : "");
        part = state==Finder.State.PART;
        walker = new Walker(world,body,finder.path(),start[0],start[1],start[2],dig,watch,taken);
        finder = null;
        return null;
    }
    private int[] start;
    private String stuck() {
        int[] c = cell(world,body);
        return "Stuck for "+Math.max(1,still/20)+" seconds at "+c[0]+", "+c[1]+", "+c[2];
    }
}
