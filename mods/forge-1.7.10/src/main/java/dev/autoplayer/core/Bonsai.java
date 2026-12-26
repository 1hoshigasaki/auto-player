package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * A field of bonsais around a crop manager. In GTNH 2.9.3 a bonsai is no pot but a crop: a sapling on a crop stick on dirt.
 * The row through the manager stays free, to walk to it and to bring power. Under one half of that row hoppers lead from the manager to a chest at the edge.
 */
final class Bonsai implements Job {
    static final int MOST = 9;
    static final String STICKS = "cropsnh:cropSticks:0", HOPPER = "minecraft:hopper:0", CHEST = "minecraft:chest:0";
    /** LV is 28001. Read in CropsNH 2.0.143, as is the reach: 3 blocks and 2 more for each tier. */
    private static final int FIRST = 28000, TIERS = 12;

    static int reach(int tier) { return 3+2*tier; }
    /** Tier of the best manager in the bag, or 0. */
    static int tier(Body body) {
        for (int t=TIERS;t>0;t--) if (body.held(Junk.MACHINES+(FIRST+t))>0) return t;
        return 0;
    }

    private final World world;
    private final Body body;
    private final int x, y, z, radius, side, dx, dz, limit;
    private final String item;
    private final boolean outlet, manager;
    /** Parts to put down first: x, y, z and what. */
    private final List<int[]> parts = new ArrayList<>();
    private final List<String> what = new ArrayList<>();
    /** Cells to plant: x, z and how far it is to ground that stays free. */
    private final List<int[]> cells = new ArrayList<>();
    private Go go;
    private Pick pick;
    private int[] aim;
    private int ticks, stand, tried, waited, planted, fails;

    Bonsai(World world,Body body,int x,int y,int z,int radius,String side,String item) {
        this.side = Arrays.asList("north","south","west","east").indexOf(side);
        Go.check(this.side>=0,"The output row goes north, south, west or east");
        Go.check(radius>=2 && radius<=MOST,"A field reaches 2 to "+MOST+" blocks from the manager");
        Go.check(Math.hypot(x-body.x(),z-body.z())<=64,"Too far away");
        int tier = tier(body);
        Go.check(tier==0 || radius<=reach(tier),"This manager reaches only "+reach(tier)+" blocks");
        this.world = world;
        this.body = body;
        this.x = x;
        this.y = y;
        this.z = z;
        this.radius = radius;
        this.item = item;
        dx = World.DX[this.side];
        dz = World.DZ[this.side];
        Go.check(sapling()!=null,"No sapling in the bag");
        boolean there = world.machine(x,y,z);
        int hoppers = 0;
        for (int k=0;k<=radius;k++) if (world.name(x+dx*k,y-1,z+dz*k).equals(HOPPER)) hoppers++;
        boolean chest = world.machine(x+dx*(radius+1),y-1,z+dz*(radius+1));
        // With the manager in place nobody gets at the cell below it any more.
        outlet = hoppers==radius+1 && chest
                || hoppers+body.held(HOPPER)>=radius+1 && (chest || body.held(CHEST)>0) && (!there || world.name(x,y-1,z).equals(HOPPER));
        manager = there || tier>0;
        if (outlet) for (int k=radius+1;k>=0;k--) part(x+dx*k,y-1,z+dz*k,k>radius ? CHEST : HOPPER);
        if (!there && tier>0) part(x,y,z,Junk.MACHINES+(FIRST+tier));
        survey(there);
        limit = 2400+200*cells.size();
    }
    private void part(int a,int b,int c,String id) {
        if (id.equals(HOPPER) ? world.name(a,b,c).equals(HOPPER) : world.machine(a,b,c)) return;
        parts.add(new int[]{a,b,c});
        what.add(id);
    }
    private boolean lane(int a,int c) { return dx!=0 ? c==z : a==x; }
    private void survey(boolean there) {
        Ground ground = new Ground(world,false);
        List<int[]> free = new ArrayList<>();
        int bad = 0, n = radius+1;
        for (int a=x-n;a<=x+n;a++) for (int c=z-n;c<=z+n;c++) {
            boolean rim = Math.max(Math.abs(a-x),Math.abs(c-z))==n;
            Go.check(world.loaded(a,y,c),"The field is not loaded");
            if (rim || lane(a,c)) {
                if (ground.stands(a,y,c)) free.add(new int[]{a,c});
                else if (!rim && !(a==x && c==z && there)) bad++;
            } else if (world.sticks(a,y,c)==2) continue;
            else if (!world.soil(a,y-1,c) || world.sticks(a,y,c)==0 && (world.solid(a,y,c) || world.liquid(a,y,c) || world.sapling(a,y,c) || world.crop(a,y,c)>0)) bad++;
            else cells.add(new int[]{a,c,0});
        }
        Go.check(bad==0,bad+" cells of the field are not free dirt. Lay a platform of dirt first");
        for (int[] c : cells) {
            c[2] = Integer.MAX_VALUE;
            for (int[] f : free) c[2] = Math.min(c[2],Math.abs(f[0]-c[0])+Math.abs(f[1]-c[1]));
        }
        Go.check(!cells.isEmpty() || !parts.isEmpty(),"This field is planted already");
    }
    @Override public String name() { return "Bonsai field · "+planted+" planted, "+cells.size()+" left"; }
    private String sapling() { return item.isEmpty() ? body.sapling() : body.held(item)>0 ? item : null; }

    @Override public String tick() {
        if (++ticks>limit) return finish("Out of time. ");
        if (pick!=null) {
            if (pick.tick()==null) return null;
            boolean dug = pick.done;
            pick = null;
            return dug ? null : finish("Could not dig the row for the hoppers. ");
        }
        if (go!=null) { if (go.tick()!=null) go = null; return null; }
        return parts.isEmpty() ? field() : build();
    }
    private String finish(String why) {
        body.rest();
        body.keys(false,false,false);
        return why+"Planted "+planted+" bonsais. "+(cells.isEmpty() ? "The field is full" : cells.size()+" cells are left")
                +(manager ? "" : ". The manager is missing")+(outlet ? parts.isEmpty() ? ". Output in the chest at "+(x+dx*(radius+1))+" / "+(y-1)+" / "+(z+dz*(radius+1)) : "" : ". No output row");
    }

    // ---- Chest, hoppers from the edge inwards, manager
    private String build() {
        int[] c = parts.get(0);
        String id = what.get(0);
        if (id.equals(HOPPER) ? world.name(c[0],c[1],c[2]).equals(HOPPER) : world.machine(c[0],c[1],c[2])) { next(); return null; }
        if (world.solid(c[0],c[1],c[2])) {
            if (c[1]>=y || !world.breakable(c[0],c[1],c[2])) return finish("The row for the hoppers is not free. ");
            pick = new Pick(world,body,c[0],c[1],c[2],false,false,false,() -> world.solid(c[0],c[1],c[2]));
            return null;
        }
        // From here the face of the part before it shows through the open hole.
        int k = (c[0]-x)*dx+(c[2]-z)*dz-2+stand;
        int[] here = Go.cell(world,body);
        if (here[0]!=x+dx*k || here[2]!=z+dz*k || here[1]!=y) {
            if (++tried>3) return finish("Could not reach the row for the hoppers. ");
            go = new Go(world,body,Goal.block(x+dx*k,y,z+dz*k),false,false,1200,"");
            waited = 0;
            return null;
        }
        body.keys(false,false,true);  // Without sneaking the click would open the chest.
        if (++waited<8 || waited%8!=0) return null;
        // A hopper leads into the block it was put against.
        int face = id.equals(HOPPER) ? side : Aim.side(world,world::solid,body.x(),body.y(),body.z(),c[0],c[1],c[2]);
        if (face>=0 && Aim.shows(world,body.x(),body.y(),body.z(),c[0],c[1],c[2],face)) body.lay(c[0],c[1],c[2],face,id);
        if (waited<80) return null;
        waited = tried = 0;
        return ++stand<2 ? null : finish("Could not place "+id+". ");
    }
    private void next() { parts.remove(0); what.remove(0); stand = tried = waited = 0; }

    // ---- The field, the deepest cells first, so that nobody has to walk through what is planted
    private String field() {
        int before = cells.size();
        cells.removeIf(c -> world.sticks(c[0],y,c[1])==2);
        if (cells.size()<before) { planted += before-cells.size(); aim = null; }
        if (cells.isEmpty() || fails>6) return finish(fails>6 ? "Some cells cannot be planted. " : "");
        if (aim==null) {
            for (int[] c : cells) if (aim==null || c[2]>aim[2] || c[2]==aim[2] && away(c)<away(aim)) aim = c;
            waited = tried = 0;
        }
        final int[] c = aim;
        boolean set = world.sticks(c[0],y,c[1])==1;
        String sapling = sapling();
        if (sapling==null) return finish("No saplings left. ");
        if (!set && body.held(STICKS)<1) return finish("No crop sticks left. ");
        body.keys(false,false,false);
        if (waited>60 || tried>3) { fails++; c[2] = 0; aim = null; return null; }
        if (Aim.side(world,(a,b,d) -> b==y-1 && world.solid(a,b,d),body.x(),body.y(),body.z(),c[0],y,c[1])!=4) {
            go = new Go(world,body,Goal.touch(c[0],y-1,c[1],++tried>1 ? 2.6 : 3.4),false,false,1200,"");
            return null;
        }
        // The answer of the server takes a moment, and so does letting go of the sneak key. Both mistakes would make a cross instead.
        if (waited++%10!=5) return null;
        if (set) body.apply(c[0],y,c[1],sapling);
        else body.lay(c[0],y,c[1],4,STICKS);
        return null;
    }
    private double away(int[] c) { return Math.abs(c[0]+.5-body.x())+Math.abs(c[1]+.5-body.z()); }
}
