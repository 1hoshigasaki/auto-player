package dev.autoplayer.core;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Cuts grown trees and ripe crops around a place and plants again. Only trunks with soil below and leaves around are trees, so no house is cut. */
final class Harvest implements Job {
    static final int MOST = 32;
    private static final int LEAVES = 4, SIZE = 200;
    private final World world;
    private final Body body;
    private final int x, y, z, radius, limit;
    private final String item;
    private final Set<String> banned = new HashSet<>();
    /** Roots of the tree that is being cut, and the rest of its logs. */
    private List<int[]> roots = new ArrayList<>(), logs = new ArrayList<>();
    private final List<int[]> bare = new ArrayList<>();
    private int[] aim;
    private String seed;
    private Pick pick;
    private Go go;
    private Down down;
    private Gather gather;
    private int ticks, waited, trees, crops, planted, fails;
    private boolean cutting;

    Harvest(World world,Body body,int x,int y,int z,int radius,String item) {
        Go.check(radius>=1 && radius<=MOST,"Harvest within 1 to "+MOST+" blocks");
        Go.check(Math.hypot(x-body.x(),z-body.z())<=128,"Too far away");
        this.world = world;
        this.body = body;
        this.x = x;
        this.y = y;
        this.z = z;
        this.radius = radius;
        this.item = item;
        limit = 4800+60*radius*radius;
    }
    @Override public String name() { return "Harvest · "+trees+" trees, "+crops+" crops"; }
    private static String key(int[] c) { return Snake.key(c[0],c[1],c[2]); }
    private double away(int[] c) { return Math.abs(c[0]+.5-body.x())+Math.abs(c[2]+.5-body.z())+2*Math.abs(c[1]-body.y()); }

    @Override public String tick() {
        if (++ticks>limit || fails>20 || body.free()<2) return finish();
        if (gather!=null) return finish();
        if (pick!=null) return dig();
        if (down!=null) { if (down.tick()!=null) down = null; return null; }
        if (cutting) return cut();
        if (aim!=null) return crop();
        if (!bare.isEmpty()) return plant();
        if (next()) return null;
        return finish();
    }
    private String finish() {
        if (gather==null) { gather = new Gather(world,body); pick = null; go = null; body.rest(); }
        if (gather.tick()==null) return null;
        body.keys(false,false,false);
        return "Harvested "+trees+" trees and "+crops+" crops. Planted "+planted+(body.free()<2 ? ". The bag is full" : "");
    }

    /** The nearest ripe crop or tree. */
    private boolean next() {
        int[] best = null;
        List<int[]> tree = null;
        double least = Double.MAX_VALUE;
        for (int a=x-radius;a<=x+radius;a++) for (int b=z-radius;b<=z+radius;b++) for (int c=Math.max(1,y-6);c<=y+8;c++) {
            int[] at = {a,c,b};
            if (away(at)>=least || banned.contains(key(at)) || !world.loaded(a,c,b)) continue;
            if (world.crop(a,c,b)==2) { least = away(at); best = at; tree = null; }
            else if (world.log(a,c,b) && world.soil(a,c-1,b)) {
                List<int[]> all = tree(world,at);
                if (all==null) { banned.add(key(at)); continue; }
                least = away(at);
                best = at;
                tree = all;
            }
        }
        if (best==null) return false;
        if (tree==null) { aim = best; seed = world.seed(best[0],best[1],best[2]); waited = 0; return true; }
        seed = null;
        logs = tree;
        roots = new ArrayList<>();
        for (int[] c : logs) if (world.soil(c[0],c[1]-1,c[2])) roots.add(c);
        logs.sort((p,q) -> p[1]!=q[1] ? p[1]-q[1] : p[0]!=q[0] ? p[0]-q[0] : p[2]-q[2]);
        cutting = true;
        return true;
    }
    /** All logs of this tree, or null when it has no leaves or is far too large for one. */
    static List<int[]> tree(World world,int[] root) {
        List<int[]> all = new ArrayList<>();
        Set<String> seen = new HashSet<>(), leaves = new HashSet<>();
        Deque<int[]> open = new ArrayDeque<>();
        open.add(root);
        seen.add(key(root));
        while (!open.isEmpty()) {
            int[] c = open.poll();
            all.add(c);
            if (all.size()>SIZE) return null;
            for (int a=-1;a<=1;a++) for (int u=-1;u<=1;u++) for (int b=-1;b<=1;b++) {
                int[] n = {c[0]+a,c[1]+u,c[2]+b};
                if (Math.abs(n[0]-root[0])>6 || Math.abs(n[2]-root[2])>6 || n[1]<root[1]) continue;
                if (world.log(n[0],n[1],n[2])) { if (seen.add(key(n))) open.add(n); }
                else if (world.plant(n[0],n[1],n[2]) && world.solid(n[0],n[1],n[2])) leaves.add(key(n));
            }
        }
        return leaves.size()<LEAVES ? null : all;
    }

    // ---- Trees, from the bottom up
    private String cut() {
        while (!logs.isEmpty() && !world.log(logs.get(0)[0],logs.get(0)[1],logs.get(0)[2])) logs.remove(0);  // Some axes take the whole tree.
        if (!logs.isEmpty()) {
            final int[] c = logs.get(0);
            pick = new Pick(world,body,c[0],c[1],c[2],true,true,false,() -> world.log(c[0],c[1],c[2]));
            return null;
        }
        cutting = false;
        trees++;
        bare.addAll(roots);
        int[] here = Go.cell(world,body);
        // It may stand on a pillar now, where the trunk was.
        int open = 0;
        for (int side=0;side<4;side++) if (!world.solid(here[0]+World.DX[side],here[1]-1,here[2]+World.DZ[side])) open++;
        if (open==4 && here[1]>roots.get(0)[1]) down = new Down(world,body,here[0],here[2],roots.get(0)[1]);
        return null;
    }
    private String dig() {
        String said = pick.tick();
        if (said==null) return null;
        if (!pick.done) {
            fails++;
            int[] c = cutting ? logs.remove(0) : aim;
            banned.add(key(c));
            if (!cutting) { aim = null; seed = null; }
        } else if (cutting) logs.remove(0);
        else { bare.add(aim); crops++; aim = null; }
        pick = null;
        return null;
    }
    private String plant() {
        int[] c = bare.get(0);
        String what = seed!=null ? seed : item.isEmpty() ? body.sapling() : item;
        boolean room = !world.solid(c[0],c[1],c[2]) && !world.liquid(c[0],c[1],c[2]) && world.crop(c[0],c[1],c[2])==0 && !world.sapling(c[0],c[1],c[2]);
        if (!room || what==null || body.held(what)<1 || waited>200) return planted(c);
        if (go==null) go = new Go(world,body,Goal.touch(c[0],c[1]-1,c[2],3.5),true,false,600,"");
        if (!go.arrived) {
            if (go.tick()==null) return null;
            if (!go.arrived) { fails++; return planted(c); }
        }
        body.keys(false,false,false);
        if (waited++%5!=0) return null;
        if (Aim.side(world,(a,u,b) -> u==c[1]-1 && world.solid(a,u,b),body.x(),body.y(),body.z(),c[0],c[1],c[2])!=4) {
            // Too close, or a neighbour hides the ground. One step back and forth helps.
            if (waited>40) { fails++; return planted(c); }
            go = new Go(world,body,Goal.touch(c[0],c[1]-1,c[2],2.6),true,false,600,"");
            return null;
        }
        if (body.lay(c[0],c[1],c[2],4,what)) planted++;
        return null;
    }
    private String planted(int[] c) {
        bare.remove(0);
        if (bare.isEmpty()) seed = null;
        go = null;
        waited = 0;
        return null;
    }

    // ---- Crops
    private String crop() {
        final int[] c = aim;
        if (world.crop(c[0],c[1],c[2])!=2) { crops++; aim = null; go = null; seed = null; return null; }
        if (seed!=null) { pick = new Pick(world,body,c[0],c[1],c[2],false,false,false,() -> world.crop(c[0],c[1],c[2])>0); return null; }
        if (go==null) go = new Go(world,body,Goal.touch(c[0],c[1],c[2],3.8),false,false,900,"");
        boolean there = go.arrived;
        if (!there) {
            if (go.tick()==null) return null;
            there = go.arrived;
        }
        body.keys(false,false,false);
        if (!there || waited>60) { fails++; banned.add(key(c)); aim = null; go = null; return null; }
        if (waited++%10==0) body.use(c[0],c[1],c[2]);
        return null;
    }
}
