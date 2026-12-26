package dev.autoplayer.core;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Digs straight tunnels of 3 by 3, one after the other. Takes all nine blocks, or only the way and the ores beside it. */
final class Drive implements Job {
    private static final double REACH = 4.2;
    private static final int STALL = 100;
    private final World world;
    private final Body body;
    private final Ground ground;
    private final List<Lane> lanes;
    private final boolean full;
    private final Set<String> skipped = new HashSet<>(), seen = new HashSet<>();
    private final Set<String> open = new HashSet<>();
    private int leg, slice = -1, waited, off, dug, blind;
    private int[] aim;
    boolean finished;
    /** Ores that were seen in the tunnel and are gone now. */
    int broken;
    int limit = Integer.MAX_VALUE;

    Drive(World world,Body body,World.Kind ores,List<Lane> lanes,boolean full) {
        this.world = world;
        this.body = body;
        this.lanes = lanes;
        this.full = full;
        ground = new Ground(world,false).ores(ores);
    }
    @Override public String name() { return "Tunnel "+(leg+1)+" of "+lanes.size(); }
    private String end(String why) {
        body.rest();
        body.keys(false,false,false);
        return why;
    }
    private static String key(int[] c) { return Snake.key(c[0],c[1],c[2]); }

    @Override public String tick() {
        count();
        if (broken>=limit) { finished = true; return end("Enough ore"); }
        if (leg>=lanes.size()) { finished = true; return end("Tunnel finished"); }
        Lane lane = lanes.get(leg);
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        int at = lane.along(x,z);
        if (y!=lane.y || Math.abs(lane.aside(x,z))>1 || at<-1) {
            body.rest();
            body.keys(false,false,false);
            return ++off>30 ? end("Left the tunnel at "+x+", "+y+", "+z) : null;
        }
        off = 0;
        if (at>slice) { slice = at; waited = 0; }
        if (++waited>STALL) return end("No progress in the tunnel at "+x+", "+y+", "+z);
        int[] next = null;
        for (int n=Math.max(0,at);n<=Math.min(at+2,lane.length) && next==null;n++) {
            // Look again before every slice. The last one may have opened a cave or a spring.
            if (n>at && !Lane.safe(ground,lane.px(n,0),lane.y,lane.pz(n,0),lane.dx,lane.dz)) {
                if (n==at+1) return end("The next slice is not safe at "+lane.px(n,0)+", "+lane.y+", "+lane.pz(n,0));
                break;
            }
            next = work(lane,n,n>at);
        }
        if (next==null) {
            body.rest();
            if (at>=lane.length) {
                // Stop in the middle, so the next tunnel starts straight.
                double gap = Math.hypot(lane.px(lane.length,0)+.5-body.x(),lane.pz(lane.length,0)+.5-body.z());
                if (gap<.3) { leg++; slice = -1; waited = 0; }
                else forward(lane,lane.length);
            } else forward(lane,at+1);
            return null;
        }
        if (aim==null || !key(aim).equals(key(next))) { aim = next; dug = blind = 0; }
        double gap = Math.sqrt(Math.pow(next[0]+.5-body.x(),2)+Math.pow(next[1]+.5-body.y()-1.62,2)+Math.pow(next[2]+.5-body.z(),2));
        if (gap>REACH || Math.abs(lane.aside(x,z))>0) {
            body.rest();
            forward(lane,Math.min(at+1,lane.length));
            return null;
        }
        body.keys(false,false,false);
        if (body.dig(next[0],next[1],next[2],full || body.wide())) waited = 0;
        else blind++;
        // A block that will not break, or that cannot be seen from here.
        if (blind>20 || ++dug>200+3*world.effort(next[0],next[1],next[2])) {
            if (lane.aside(next[0],next[2])==0 && next[1]<lane.y+2) return end("A block in the way does not break");
            skipped.add(key(next));
            aim = null;
        }
        return null;
    }
    private void forward(Lane lane,int n) {
        body.look(lane.px(n,0)+.5,lane.y+1.62,lane.pz(n,0)+.5);
        body.keys(true,false,false);
    }
    private void count() { open.removeIf(k -> {
        String[] c = k.split("/");
        if (ground.ore(Integer.parseInt(c[0]),Integer.parseInt(c[1]),Integer.parseInt(c[2]))) return false;
        broken++;
        return true;
    }); }

    /** The block to hit in this slice. The one at eye height goes first, because a hammer there takes all nine. */
    private int[] work(Lane lane,int n,boolean path) {
        for (int up=0;up<3;up++) for (int side=-1;side<=1;side++) {
            int[] c = {lane.px(n,side),lane.y+up,lane.pz(n,side)};
            if (ground.ore(c[0],c[1],c[2]) && seen.add(key(c))) open.add(key(c));
        }
        if (path) for (int up=1;up>=0;up--) {
            int[] c = {lane.px(n,0),lane.y+up,lane.pz(n,0)};
            if (world.solid(c[0],c[1],c[2])) return c;
        }
        for (int up=2;up>=0;up--) for (int side : new int[]{0,-1,1}) {
            int[] c = {lane.px(n,side),lane.y+up,lane.pz(n,side)};
            if ((full ? world.solid(c[0],c[1],c[2]) : ground.ore(c[0],c[1],c[2])) && !skipped.contains(key(c))) return c;
        }
        return null;
    }
}
