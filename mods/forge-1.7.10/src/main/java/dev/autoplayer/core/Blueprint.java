package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

/**
 * An exact list of blocks, such as an altar, a ritual or a multiblock. Lays them from the bottom up and never digs.
 * A block that hangs in the air waits until a neighbour is there. For high places it climbs on a post of its own blocks beside them, and takes the post away again.
 */
final class Blueprint implements Job {
    private static final int WAIT = 40, GAP = 5;
    private final World world;
    private final Body body;
    private final Command c;
    private final List<Command.Cell> left = new ArrayList<>();
    /** Cells that failed since the last block was laid. */
    private final Set<Command.Cell> hopeless = new HashSet<>();
    private final int total, limit;
    /** Cells out of reach from the ground, and those that a post did not help with. */
    private final Set<Command.Cell> high = new HashSet<>(), lost = new HashSet<>();
    private Command.Cell aim;
    private Go go;
    /** The post: x, its foot, z and the height to stand at. */
    private int[] post;
    private Walker lift;
    private boolean down;
    private int ticks, waited, tried, laid;

    Blueprint(World world,Body body,Command c) {
        this.world = world;
        this.body = body;
        this.c = c;
        Go.check(Math.hypot(c.x-body.x(),c.z-body.z())<=64,"Too far away");
        Map<String,Integer> need = new TreeMap<>();
        int wrong = 0;
        for (Command.Cell b : c.cells) {
            Go.check(world.loaded(c.x+b.x,c.y+b.y,c.z+b.z) && c.y+b.y>0 && c.y+b.y<world.layers(),"The place is not loaded");
            if (right(b)) continue;
            if (taken(b)) wrong++;
            left.add(b);
            need.merge(b.id,1,Integer::sum);
        }
        Go.check(wrong==0,wrong+" places hold something else. Look with compare and clear them first");
        StringBuilder missing = new StringBuilder();
        for (Map.Entry<String,Integer> e : need.entrySet()) {
            int short_ = e.getValue()-body.held(e.getKey());
            if (short_>0) missing.append(missing.length()==0 ? "" : ", ").append(short_).append(" × ").append(e.getKey());
        }
        Go.check(missing.length()==0,"Missing "+missing);
        total = left.size();
        limit = 1200+200*total;
    }
    /** All GregTech machines are one block with their kind out of sight, so there any number is right. */
    private static boolean same(String there,String id) {
        int first = id.indexOf(':'), last = id.lastIndexOf(':');
        String plain = first==last ? id : id.substring(0,last);
        return there.equals(id) || (first==last || (plain+":").equals(Junk.MACHINES)) && there.startsWith(plain+":");
    }
    private static boolean right(World world,Command c,Command.Cell b) { return same(world.name(c.x+b.x,c.y+b.y,c.z+b.z),b.id); }
    private boolean right(Command.Cell b) { return right(world,c,b); }
    private static boolean taken(World world,int x,int y,int z) { return world.solid(x,y,z) || world.machine(x,y,z) || world.sapling(x,y,z) || world.crop(x,y,z)>0; }
    private boolean taken(Command.Cell b) { return taken(world,c.x+b.x,c.y+b.y,c.z+b.z); }

    /** What is still to do, without touching anything. */
    static Map<String,Object> compare(World world,Command c) {
        int right = 0;
        List<Object> missing = new ArrayList<>(), wrong = new ArrayList<>();
        for (Command.Cell b : c.cells) {
            int x = c.x+b.x, y = c.y+b.y, z = c.z+b.z;
            Go.check(world.loaded(x,y,z),"The place is not loaded");
            if (right(world,c,b)) right++;
            else if (taken(world,x,y,z)) wrong.add(Flight.row("pos",new int[]{x,y,z},"block",world.name(x,y,z),"want",b.id));
            else missing.add(Flight.row("pos",new int[]{x,y,z},"want",b.id));
        }
        return Flight.row("right",right,"missing",missing,"wrong",wrong);
    }

    @Override public String name() { return "Build a pattern · "+laid+" of "+total; }
    private String finish(String why) {
        body.rest();
        body.keys(false,false,false);
        if (left.isEmpty()) return why+"Laid "+laid+" blocks. The pattern is complete";
        Command.Cell b = left.get(0);
        return why+"Laid "+laid+" blocks. "+left.size()+" are left, such as "+b.id+" at "+(c.x+b.x)+" / "+(c.y+b.y)+" / "+(c.z+b.z);
    }
    @Override public String tick() {
        if (++ticks>limit) return finish("Out of time. ");
        if (go!=null) {
            if (go.tick()!=null) { go = null; waited = 0; }
            return null;
        }
        int before = left.size();
        left.removeIf(this::right);
        if (left.size()<before) { laid += before-left.size(); hopeless.clear(); aim = null; }
        if (post!=null) return onPost();
        if (left.isEmpty()) return finish("");
        if (aim==null && !choose()) return finish("No standing place for the rest. ");
        final int x = c.x+aim.x, y = c.y+aim.y, z = c.z+aim.z;
        if (high.contains(aim)) {
            if ((post = post(x,y,z))==null) { lost.add(aim); aim = null; return null; }
            down = false;
            go = new Go(world,body,Goal.block(post[0],post[1],post[2]),false,false,1200,"");
            return null;
        }
        int side = Aim.side(world,world::solid,body.x(),body.y(),body.z(),x,y,z);
        if (side<0 || !body.ground()) {
            if (!body.ground() && ++waited<WAIT) return null;
            body.keys(false,false,false);
            if (++tried>3) { high.add(aim); aim = null; return null; }
            go = new Go(world,body,stand(x,y,z,tried),false,false,1200,"");
            return null;
        }
        return put(x,y,z,side);
    }
    private String put(int x,int y,int z,int side) {
        // Sneaking, so that a click on a chest or a machine lays the block instead of opening it. The server has to see it first.
        body.keys(false,false,true);
        if (body.held(aim.id)<1) return finish("No "+aim.id+" left. ");
        if (++waited>WAIT) { hopeless.add(aim); aim = null; return null; }
        if (waited%GAP==GAP-1) body.lay(x,y,z,side,aim.id);
        return null;
    }
    // ---- The post
    private boolean planned(int x,int z,int from,int to) {
        for (Command.Cell b : c.cells) if (c.x+b.x==x && c.z+b.z==z && c.y+b.y>=from && c.y+b.y<=to) return true;
        return false;
    }
    private int[] post(int x,int y,int z) {
        Ground ground = new Ground(world,false);
        int[] best = null;
        double least = 0;
        for (int a=x-2;a<=x+2;a++) for (int d=z-2;d<=z+2;d++) for (int foot=y-2;foot>=Math.max(1,y-14);foot--) {
            if (!ground.stands(a,foot,d)) continue;
            boolean free = body.blocks()>=y-1-foot && !planned(a,d,foot,y+1);
            for (int up=foot;up<=y+1;up++) free &= !taken(world,a,up,d) && !world.liquid(a,up,d);
            double far = Math.hypot(a-x,d-z);
            if (free && Aim.side(world,world::solid,a+.5,y-1,d+.5,x,y,z)>=0 && (best==null || far<least)) { best = new int[]{a,foot,d,y-1}; least = far; }
            break;  // Whatever stands below this would have to go through the floor.
        }
        return best;
    }
    private String onPost() {
        int[] at = Go.cell(world,body);
        if (lift!=null) {
            if (lift.tick()==Walker.Now.GOING) return null;
            lift = null;
            if (at[0]!=post[0] || at[2]!=post[2]) { lost.add(aim); aim = null; post = null; return null; }
            waited = 0;
            return null;
        }
        if (!down && at[1]<post[3]) {
            if (at[0]!=post[0] || at[1]!=post[1] || at[2]!=post[2]) { lost.add(aim); aim = null; post = null; return null; }
            List<Finder.Step> way = new ArrayList<>();
            for (int up=post[1]+1;up<=post[3];up++) way.add(new Finder.Step(post[0],up,post[2],Finder.Move.PILLAR));
            lift = new Walker(world,body,way,post[0],post[1],post[2],true,null,null);
            return null;
        }
        if (!down) {
            if (aim!=null) {
                int side = Aim.side(world,world::solid,body.x(),body.y(),body.z(),c.x+aim.x,c.y+aim.y,c.z+aim.z);
                if (side>=0) { String said = put(c.x+aim.x,c.y+aim.y,c.z+aim.z,side); if (said==null || body.held(aim==null ? "" : aim.id)>0) return null; }
                if (aim!=null) lost.add(aim);
            }
            // Everything else that is in reach from up here.
            aim = null;
            for (Command.Cell b : left) if (!lost.contains(b) && !hopeless.contains(b) && Aim.side(world,world::solid,body.x(),body.y(),body.z(),c.x+b.x,c.y+b.y,c.z+b.z)>=0) { aim = b; break; }
            waited = 0;
            if (aim==null) { down = true; body.keys(false,false,false); }
            return null;
        }
        if (!body.ground()) return null;
        if (at[1]<=post[1] || !world.solid(post[0],at[1]-1,post[2])) { body.rest(); post = null; waited = 0; return null; }
        if (++waited>400) return finish("The post does not break. ");
        body.dig(post[0],at[1]-1,post[2],false);
        return null;
    }

    /** A cell from which this one can be laid, looked up with the same rule as the click itself. Later tries leave more room for where the walk really ends. */
    private Goal stand(int x,int y,int z,int tried) {
        double less = .15*(tried-1);
        return new Goal() {
            public boolean reached(int a,int b,int d) {
                double up = y+.5-b-Aim.EYE, far = Aim.REACH+.6-less;
                return (a-x)*(a-x)+up*up+(d-z)*(d-z)<=far*far && Aim.side(world,world::solid,a+.5,b,d+.5,x,y,z)>=0;
            }
            public double left(int a,int b,int d) { return Math.max(0,Goal.flat(x-a,z-d)+Goal.tall(y-b)-(Goal.WALK+Goal.UP)*7); }
            @Override public int depth(int b) { return Math.max(0,Math.abs(y-b)-6); }
        };
    }
    /** The lowest first, and of those the farthest, so that nobody walls himself in or stands in the next place. */
    private boolean choose() {
        double most = 0;
        for (Command.Cell b : left) {
            if (hopeless.contains(b) || lost.contains(b) || !held(c.x+b.x,c.y+b.y,c.z+b.z)) continue;
            double score = -1000*b.y+Math.hypot(c.x+b.x+.5-body.x(),c.z+b.z+.5-body.z());
            if (aim==null || score>most) { aim = b; most = score; }
        }
        waited = tried = 0;
        return aim!=null;
    }
    private boolean held(int x,int y,int z) {
        if (world.solid(x,y-1,z)) return true;
        for (int s : Arrays.asList(0,1,2,3)) if (world.solid(x+World.DX[s],y,z+World.DZ[s])) return true;
        return false;
    }
}
