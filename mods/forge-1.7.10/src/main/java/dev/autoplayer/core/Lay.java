package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Lays a floor or a roof in strips of up to seven, walking along the middle. From the edge one can put a whole row against the last one.
 * Clears plants and ground out of the way first. Where nothing holds the first block, it climbs a pillar beside the area and takes
 * that pillar down again at the end, so nobody is left on a roof.
 */
final class Lay implements Job {
    /** One block in four ticks, as fast as the game repeats a held button. */
    static final int PACE = 4, STRIP = 7, FAR = 96;
    private static final double EDGE = .68;
    private static final class Stand {
        final int x, y, z;
        final double px, pz;
        Stand(int x,int y,int z,double px,double pz) { this.x = x; this.y = y; this.z = z; this.px = px; this.pz = pz; }
        String key() { return x+"/"+y+"/"+z+"/"+px+"/"+pz; }
    }
    private final World world;
    private final Body body;
    private final Ground ground;
    private final Floor floor;
    private final List<int[]> order = new ArrayList<>();
    private final Set<String> banned = new HashSet<>();
    private final Map<String,Integer> tries = new HashMap<>();
    private final int limit;
    private int ticks, idle, wait = PACE, first, missing, waited;
    private List<int[]> rubble = new ArrayList<>();
    private Pick pick;
    private Go go;
    private Stand stand;
    private int[] target;
    /** The pillar: x, height of the feet at its bottom, z. */
    private int[] pillar;
    private Walker tower;
    private boolean rising, dirty = true;
    private int columns;
    private Down down;
    private String last;

    Lay(World world,Body body,Floor floor) {
        this.world = world;
        this.body = body;
        this.floor = floor;
        ground = new Ground(world,false);
        double gx = Math.max(0,Math.max(floor.x-body.x(),body.x()-floor.x-floor.width)), gz = Math.max(0,Math.max(floor.z-body.z(),body.z()-floor.z-floor.depth));
        Go.check(Math.hypot(gx,gz)<=FAR,"Too far from the platform");
        floor.verify();
        limit = 2400+60*floor.width*floor.depth;
        plan();
        if (floor.roof && feet()==floor.y+1) pillar = old();
    }
    @Override public String name() { return word()+" at "+floor.x+" / "+floor.y+" / "+floor.z; }
    private String word() { return floor.roof ? "Roof" : "Platform"; }
    private int feet() { return (int) Math.floor(body.y()+.2); }
    private double away(double x,double z) { return Math.hypot(x-body.x(),z-body.z()); }
    private boolean holds(int x,int y,int z) { return floor.holds(x,y,z); }
    private String key(int[] c) { return c[0]+"/"+c[1]; }

    /** All cells, strip by strip, row by row, the middle of a row first. Begins at the corner next to the player. */
    private void plan() {
        boolean alongX = floor.width>=floor.depth;
        int length = alongX ? floor.width : floor.depth, across = alongX ? floor.depth : floor.width, strips = (across+STRIP-1)/STRIP;
        boolean flip = alongX ? body.x()>floor.x+floor.width/2.0 : body.z()>floor.z+floor.depth/2.0;
        boolean back = alongX ? body.z()>floor.z+floor.depth/2.0 : body.x()>floor.x+floor.width/2.0;
        for (int s=0;s<strips;s++) {
            int from = across*s/strips, wide = across*(s+1)/strips-from, middle = (wide-1)/2;
            boolean turn = flip^s%2==1;
            for (int i=0;i<length;i++) for (int k=0;k<wide;k++) {
                int side = from+middle+(k%2==0 ? -k/2 : (k+1)/2);
                if (side>=from+wide) side = from+wide-1;
                int along = turn ? length-1-i : i, lat = back ? across-1-side : side;
                order.add(alongX ? new int[]{floor.x+along,floor.z+lat} : new int[]{floor.x+lat,floor.z+along});
            }
        }
    }

    private String end(String why) {
        body.rest();
        body.keys(false,false,false);
        return why;
    }
    private void scan() {
        dirty = false;
        missing = 0;
        first = order.size();
        rubble = new ArrayList<>();
        for (int i=0;i<order.size();i++) {
            int[] c = order.get(i);
            if (!floor.laid(c[0],c[1])) { missing++; first = Math.min(first,i); }
            for (int y=floor.y;y<=floor.y+floor.headroom();y++)
                if (floor.hinders(c[0],y,c[1]) && !banned.contains("dig "+Snake.key(c[0],y,c[1]))) rubble.add(new int[]{c[0],y,c[1]});
        }
    }

    @Override public String tick() {
        if (wait>0) wait--;
        if (++ticks>limit) return end("Travel or time limit reached");
        if (last!=null) return leave();
        if (idle++>1200) return end("Stuck for 60 seconds at "+Go.cell(world,body)[0]+", "+feet()+", "+Go.cell(world,body)[2]);
        if (rising) return rise();
        if (dirty || ticks%20==1) scan();
        if (pick!=null || !rubble.isEmpty() && go==null) return clear();
        if (missing==0) return quit(word()+" finished");
        if (body.held(floor.item)<1) return quit(word()+" needs "+missing+" more blocks");
        return lay();
    }

    // ---- What is in the way
    private int[] waste;
    private String clear() {
        if (pick==null) {
            double least = Double.MAX_VALUE;
            waste = null;
            for (int[] c : rubble) {
                double gap = away(c[0]+.5,c[2]+.5)+Math.abs(c[1]-body.y()-1.6);
                if (gap<least && floor.hinders(c[0],c[1],c[2])) { least = gap; waste = c; }
            }
            if (waste==null) { dirty = true; return null; }
            final int[] c = waste;
            boolean hard = tries.getOrDefault("dig "+Snake.key(c[0],c[1],c[2]),0)>0;
            pick = new Pick(world,body,c[0],c[1],c[2],true,hard,false,() -> floor.hinders(c[0],c[1],c[2]));
            stand = null;
        }
        if (pick.tick()==null) return null;
        String key = "dig "+Snake.key(waste[0],waste[1],waste[2]);
        if (pick.done) idle = 0;
        else if (tries.merge(key,1,Integer::sum)>1) banned.add(key);
        pick = null;
        dirty = true;
        return null;
    }

    // ---- Laying
    private int side(int[] c,double px,double feet,double pz) { return Aim.side(world,this::holds,px,feet,pz,c[0],floor.y,c[1]); }
    private boolean held(int[] c) {
        if (holds(c[0],floor.y-1,c[1])) return true;
        for (int s=0;s<4;s++) if (holds(c[0]+World.DX[s],floor.y,c[1]+World.DZ[s])) return true;
        return false;
    }
    private String lay() {
        double feet = body.y();
        while (first<order.size() && floor.laid(order.get(first)[0],order.get(first)[1])) first++;
        // Everything that can be laid from here, in order.
        List<int[]> near = new ArrayList<>();
        if (go==null && body.ground()) for (int i=first,seen=0;i<order.size() && seen<70 && near.size()<12;i++) {
            int[] c = order.get(i);
            if (floor.laid(c[0],c[1]) || banned.contains(key(c))) continue;
            seen++;
            if (away(c[0]+.5,c[1]+.5)<5 && side(c,body.x(),feet,body.z())>=0) near.add(c);
        }
        if (!near.isEmpty() && wait==0) {
            int[] c = near.get(0);
            int side = side(c,body.x(),feet,body.z());
            body.rest();
            body.keys(false,false,edgy(0,0));
            boolean took = body.lay(c[0],floor.y,c[1],side,floor.item);
            wait = PACE;
            if (took) { idle = 0; missing--; }
            // The server may take a block back. After some rounds something else is wrong with this cell.
            if (tries.merge(key(c),1,Integer::sum)>8) banned.add(key(c));
            return null;
        }
        if (go!=null) return travel();
        if (stand==null || target==null || !ground.stands(stand.x,stand.y,stand.z) || floor.laid(target[0],target[1]) || side(target,body.x(),feet,body.z())>=0) {
            stand = null;
            choose();
            waited = 0;
        }
        if (stand==null) {
            body.rest();
            body.keys(false,false,edgy(0,0));
            if (!near.isEmpty() || !body.ground()) return null;
            if (missing>0 && climb()) return null;
            return quit("No place to lay the next block from. "+word()+" needs "+missing+" more blocks");
        }
        for (int[] c : near) if (side(c,stand.px,stand.y,stand.pz)<0) {  // Finish here before going on.
            body.rest();
            body.keys(false,false,edgy(0,0));
            return null;
        }
        if (away(stand.px,stand.pz)<.1 && feet()==stand.y || ++waited>120) { fail(); return null; }  // It does not see the cell after all.
        if (feet()==stand.y && body.ground() && straight()) {
            body.rest();
            double gap = Math.max(.01,away(stand.px,stand.pz));
            body.look(stand.px,stand.y+Aim.EYE,stand.pz);
            body.keys(true,false,edgy((stand.px-body.x())/gap,(stand.pz-body.z())/gap));
            return null;
        }
        int hard = tries.getOrDefault("go "+stand.key(),0);
        go = new Go(world,body,Goal.block(stand.x,stand.y,stand.z),hard>0,hard>0,900,"");
        return null;
    }
    private void fail() {
        banned.add(stand.key());
        stand = null;
    }
    private String travel() {
        if (go.tick()==null) return null;
        boolean there = go.arrived;
        go = null;
        if (there) { waited = 0; return null; }
        // Up to the layer over a pillar, before anything is dug into for it.
        if (stand!=null && stand.y>feet() && climb()) return null;
        if (stand!=null && tries.merge("go "+stand.key(),1,Integer::sum)>(floor.roof ? 0 : 1)) fail();
        return null;
    }
    /** True when the middle of the body is about to leave the laid ground. */
    private boolean edgy(double ux,double uz) {
        int y = feet()-1;
        for (double a=-.35;a<.4;a+=.7) for (double b=-.35;b<.4;b+=.7)
            if (!ground.floor((int) Math.floor(body.x()+a+ux*.35),y,(int) Math.floor(body.z()+b+uz*.35))) return true;
        return false;
    }
    /** Laid ground all the way to the stand, apart from its edge. */
    private boolean straight() {
        double gap = away(stand.px,stand.pz);
        if (gap>24) return false;
        int n = (int) (gap*5)+1, y = stand.y;
        for (int i=0;i<=n;i++) {
            int x = (int) Math.floor(body.x()+(stand.px-body.x())*i/n), z = (int) Math.floor(body.z()+(stand.pz-body.z())*i/n);
            if (!ground.fits(x,y,z) || !ground.fits(x,y+1,z)) return false;
            if (!ground.floor(x,y-1,z) && gap*(n-i)/n>.45 && gap*i/n>.45) return false;
        }
        return true;
    }
    /** The next cell in order that cannot be laid from here, and where to go for it. */
    private void choose() {
        for (int i=first,seen=0;i<order.size() && seen<60;i++) {
            int[] c = order.get(i);
            if (floor.laid(c[0],c[1]) || banned.contains(key(c)) || !held(c) || side(c,body.x(),body.y(),body.z())>=0 && body.ground()) continue;
            seen++;
            stand = post(c);
            if (stand!=null) { target = c; return; }
        }
    }
    private Stand post(int[] c) {
        Stand best = null;
        double least = Double.MAX_VALUE;
        int top = floor.y+1;
        for (int y=top;y>=(floor.roof ? top : top-3);y--) for (int a=c[0]-4;a<=c[0]+4;a++) for (int b=c[1]-4;b<=c[1]+4;b++) {
            if (!ground.stands(a,y,b) || ground.climb(a,y,b) || ground.water(a,y,b)) continue;
            for (int d=-1;d<(y==top ? 4 : 0);d++) {
                double px = a+.5, pz = b+.5;
                if (d>=0) {
                    int nx = a+World.DX[d], nz = b+World.DZ[d];
                    if (ground.floor(nx,y-1,nz) || !ground.fits(nx,y,nz) || !ground.fits(nx,y+1,nz)) continue;
                    px += EDGE*World.DX[d];
                    pz += EDGE*World.DZ[d];
                }
                double cost = away(px,pz)+(y==top ? 0 : 6)+(d>=0 ? .3 : 0);
                if (cost>=least || side(c,px,y,pz)<0) continue;
                Stand s = new Stand(a,y,b,px,pz);
                if (banned.contains(s.key())) continue;
                least = cost;
                best = s;
            }
        }
        return best;
    }

    // ---- The pillar beside the area
    private List<int[]> ring() {
        List<int[]> all = new ArrayList<>();
        for (int a=floor.x;a<floor.x+floor.width;a++) { all.add(new int[]{a,floor.z-1}); all.add(new int[]{a,floor.z+floor.depth}); }
        for (int b=floor.z;b<floor.z+floor.depth;b++) { all.add(new int[]{floor.x-1,b}); all.add(new int[]{floor.x+floor.width,b}); }
        return all;
    }
    private boolean clear(int x,int y,int z) { return world.loaded(x,y,z) && !world.solid(x,y,z) && !world.liquid(x,y,z) && ground.fits(x,y,z) && !world.climbable(x,y,z); }
    /** Starts a pillar to the layer. False when there is no place left for one. */
    private boolean climb() {
        if (pillar!=null || columns>=4) return false;
        int[] best = null;
        double least = Double.MAX_VALUE;
        for (int[] c : ring()) {
            if (away(c[0]+.5,c[1]+.5)>=least || banned.contains("up "+key(c))) continue;
            int y = floor.y+3;
            while (y>floor.y-40 && y>1 && clear(c[0],y,c[1])) y--;
            if (y>=floor.y || !ground.floor(c[0],y,c[1]) || !ground.stands(c[0],y+1,c[1])) continue;
            least = away(c[0]+.5,c[1]+.5);
            best = new int[]{c[0],y+1,c[1]};
        }
        if (best==null) return false;
        if (body.blocks()<floor.y+1-best[1]) { quit("Need "+(floor.y+1-best[1])+" blocks of dirt or cobblestone for the way up"); return true; }
        columns++;
        pillar = best;
        rising = true;
        stand = null;
        go = new Go(world,body,Goal.block(best[0],best[1],best[2]),false,false,1200,"");
        return true;
    }
    private String rise() {
        if (go!=null) {
            if (go.tick()==null) return null;
            boolean there = go.arrived;
            go = null;
            if (!there) {
                banned.add("up "+pillar[0]+"/"+pillar[2]);
                pillar = null;
                rising = false;
                return null;
            }
            List<Finder.Step> way = new ArrayList<>();
            for (int y=pillar[1]+1;y<=floor.y+1;y++) way.add(new Finder.Step(pillar[0],y,pillar[2],Finder.Move.PILLAR));
            tower = new Walker(world,body,way,pillar[0],pillar[1],pillar[2],false,null,null);
        }
        Walker.Now now = tower.tick();
        if (now==Walker.Now.GOING) return null;
        rising = false;
        idle = 0;
        return now==Walker.Now.THERE ? null : quit("Climb ended at "+feet()+". "+tower.trouble);
    }
    /** A pillar that an earlier job left standing. */
    private int[] old() {
        for (int[] c : ring()) {
            int y = floor.y;
            while (y>1 && world.solid(c[0],y,c[1]) && world.breakable(c[0],y,c[1]) && !world.plant(c[0],y,c[1]) && lone(c[0],y,c[1])) y--;
            if (y<floor.y-1 && ground.floor(c[0],y,c[1])) return new int[]{c[0],y+1,c[1]};
        }
        return null;
    }
    private boolean lone(int x,int y,int z) {
        int open = 0;
        for (int s=0;s<4;s++) if (!world.solid(x+World.DX[s],y,z+World.DZ[s])) open++;
        return open>=(y==floor.y ? 2 : 4);
    }
    private String quit(String why) {
        last = why;
        go = null;
        pick = null;
        body.rest();
        body.keys(false,false,edgy(0,0));
        return null;
    }
    private String leave() {
        if (pillar==null) return end(last);
        if (down==null) {
            int feet = feet();
            if (feet<=pillar[1]) return end(last);
            int[] c = Go.cell(world,body);
            if (go==null && !(c[0]==pillar[0] && c[2]==pillar[2])) go = new Go(world,body,Goal.block(pillar[0],floor.y+1,pillar[2]),false,false,1200,"");
            if (go!=null) {
                if (go.tick()==null) return null;
                boolean there = go.arrived;
                go = null;
                if (!there) return end(last+". No way down from here");
            }
            down = new Down(world,body,pillar[0],pillar[2],pillar[1]);
        }
        String said = down.tick();
        return said==null ? null : end(said.equals("Down again") ? last : last+". "+said);
    }
}
