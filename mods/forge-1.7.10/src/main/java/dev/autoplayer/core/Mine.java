package dev.autoplayer.core;

import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.function.Consumer;

/** Mines a number of blocks. Ore goes in rows through the vein, everything else and the scattered rest one by one. */
final class Mine implements Job {
    static final int REACH = 32, HEIGHT = 12;
    private static final int ENOUGH = 8, PICKUP = 300;
    private final World world;
    private final Body body;
    private final World.Kind kind;
    private final int count, limit;
    private final String id;
    private final Consumer<String> log;
    private final Map<String,Integer> before;
    private final Set<String> banned = new HashSet<>(), skipped = new HashSet<>();
    private Go go;
    private Drive drive;
    private List<Lane> rows;
    private int[] target;
    private int broken, ticks, fails, collecting, waited, blind;
    private boolean scattered, close;
    private String last = "";

    Mine(World world,Body body,String id,int count,Consumer<String> log) {
        this.world = world;
        this.body = body;
        this.id = id;
        this.count = count;
        this.log = log;
        kind = world.kind(id);
        before = body.bag();
        scattered = !kind.ore();
        limit = 4800+80*count;
    }
    @Override public String name() { return "Mine "+id+" · "+broken+" / "+count; }
    int broken() { return broken; }

    private boolean tools() {
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()), z = (int) Math.floor(body.z());
        return target==null || body.harvests(target[0],target[1],target[2]);
    }
    @Override public String tick() {
        if (++ticks>limit && collecting==0) { last = "Travel or time limit reached"; collecting = 1; }
        if (collecting==0 && broken+(drive==null ? 0 : drive.broken)>=count) collecting = 1;
        if (collecting==0 && body.free()<2) { log.accept("Mining ends here, the bag is full"); collecting = 1; }
        if (collecting>0) return collect();
        if (!scattered) rows();
        else single();
        return null;
    }

    private void rows() {
        if (rows==null) {
            int[] c = Go.cell(world,body);
            rows = fails>=4 ? java.util.Collections.<Lane>emptyList()
                    : Snake.plan(new Ground(world,true).ores(kind),c[0],c[1],c[2],REACH,HEIGHT,count-broken,banned);
            if (rows.isEmpty()) {
                if (broken>=ENOUGH) { last = "The vein is used up"; collecting = 1; return; }
                log.accept("Mining the scattered rest");
                scattered = true;
                return;
            }
            Lane first = rows.get(0);
            int ores = 0, length = 0;
            for (Lane lane : rows) { ores += lane.ores; length += lane.length; }
            log.accept("Mining "+rows.size()+" tunnels, "+length+" long, with "+ores+" ores from "+first.x+" / "+first.y+" / "+first.z);
            go = new Go(world,body,Goal.block(first.x,first.y,first.z),true,true,2400,"").watch(kind);
        }
        if (go!=null) {
            if (go.tick()==null) return;
            broken += go.taken();
            if (go.taken()>0) fails = 0;
            if (!go.arrived) { ban(); fails++; }
            else {
                drive = new Drive(world,body,kind,rows,body.wide());
                drive.limit = Math.max(1,count-broken);
            }
            go = null;
            return;
        }
        String done = drive.tick();
        if (done==null) return;
        broken += drive.broken;
        if (!drive.finished) { log.accept("Mining goes on elsewhere. "+done); ban(); }
        fails = drive.broken>0 ? 0 : fails+1;
        drive = null;
        rows = null;
    }
    private void ban() {
        banned.add(Snake.key(rows.get(0).x,rows.get(0).y,rows.get(0).z));
        rows = null;
    }

    private int[] nearest() {
        int[] c = Go.cell(world,body), best = null;
        double least = Double.MAX_VALUE;
        Ground ground = new Ground(world,true);
        for (int up=-HEIGHT;up<=HEIGHT+8;up++) for (int i=-REACH;i<=REACH;i++) for (int j=-REACH;j<=REACH;j++) {
            int x = c[0]+i, y = c[1]+up, z = c[2]+j;
            // Height costs more than distance, and digging down for a log is never right.
            double gap = Math.abs(i)+Math.abs(j)+2.0*Math.abs(up);
            if (gap>=least || !world.loaded(x,y,z) || !kind.at(x,y,z) || skipped.contains(Snake.key(x,y,z))
                    || ground.floods(x,y,z) || y>c[1]+4 && world.plant(x,y,z) && !world.solid(x,y-1,z)) continue;
            least = gap;
            best = new int[]{x,y,z};
        }
        return best;
    }
    private void single() {
        if (target!=null && !kind.at(target[0],target[1],target[2])) {
            broken++;
            target = null;
            go = null;
            waited = 0;
            body.rest();
        }
        if (target==null) {
            if (waited-->0) return;
            target = nearest();
            if (target==null) { last = "No more "+id+" within reach"; collecting = 1; return; }
            if (!tools()) { last = "The last mining tool broke"; collecting = 1; return; }
            close = false;
            blind = 0;
            go = new Go(world,body,Goal.touch(target[0],target[1],target[2],4),true,true,1200,"");
        }
        if (go!=null) {
            if (go.tick()==null) return;
            if (!go.arrived) { skip(); return; }
            go = null;
        }
        if (new Ground(world,false).floods(target[0],target[1],target[2])) { skip(); return; }
        body.keys(false,body.wet(),body.climbing());
        if (body.dig(target[0],target[1],target[2],body.wide())) blind = 0;
        else if (++blind>10) {
            if (close) { skip(); return; }
            // Something is in the way. Go right beside it.
            close = true;
            blind = 0;
            go = new Go(world,body,Goal.touch(target[0],target[1],target[2],1.9),true,true,1200,"");
        }
    }
    private void skip() {
        skipped.add(Snake.key(target[0],target[1],target[2]));
        target = null;
        go = null;
        if (++fails>12) { last = "Could not reach any more "+id; collecting = 1; }
    }

    private String collect() {
        if (collecting++==1) {
            if (drive!=null) broken += drive.broken;
            drive = null;
            go = null;
            body.rest();
            body.keys(false,false,false);
        }
        // Drops need a moment to appear and to be allowed into the bag.
        if (collecting<20) return null;
        if (go==null && collecting<PICKUP) {
            int[] drop = body.drop();
            if (drop!=null && !skipped.contains(Snake.key(drop[0],drop[1],drop[2]))) {
                skipped.add(Snake.key(drop[0],drop[1],drop[2]));
                go = new Go(world,body,Goal.near(drop[0],drop[1],drop[2],1),false,false,200,"");
            }
        }
        if (go!=null) {
            if (go.tick()==null) return null;
            go = null;
            if (collecting<PICKUP) return null;
        }
        body.keys(false,false,false);
        return report();
    }
    private String report() {
        Map<String,Integer> gain = new TreeMap<>(body.bag());
        for (Map.Entry<String,Integer> e : before.entrySet()) gain.merge(e.getKey(),-e.getValue(),Integer::sum);
        StringBuilder text = new StringBuilder();
        for (Map.Entry<String,Integer> e : gain.entrySet()) if (e.getValue()>0) text.append(text.length()==0 ? "" : ", ").append(e.getValue()).append(" × ").append(e.getKey());
        return (last.isEmpty() ? "" : last+". ")+(text.length()==0 ? "No inventory gain confirmed" : "Inventory gained "+text);
    }
}
