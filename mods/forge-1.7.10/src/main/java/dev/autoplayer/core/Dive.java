package dev.autoplayer.core;

/** Swims to a grave, digs it open, picks up what comes out, and swims back to where it started. */
final class Dive implements Diver {
    private static final double IN = 110;
    private final World world;
    private final Body body;
    private final int[] from, goal;
    private Go go;
    private int used, ticks, still, held;
    private boolean back;
    private String result = "";

    Dive(World world,Body body,int[] from,int x,int y,int z) {
        this.world = world;
        this.body = body;
        this.from = from;
        Go.check(Math.hypot(x-from[0],z-from[2])<=48 && Math.abs(y-from[1])<=48,"Too far for a dive");
        goal = grave(x,y,z);
        held = total();
        go = new Go(world,body,world.grave(goal[0],goal[1],goal[2]) ? Goal.touch(goal[0],goal[1],goal[2],3.5) : Goal.near(goal[0],goal[1],goal[2],1),false,false,1200,"").breath(IN);
    }
    /** The mod moves the grave to the nearest free floor. */
    private int[] grave(int x,int y,int z) {
        int[] best = {x,y,z};
        int least = Integer.MAX_VALUE;
        for (int a=-3;a<=3;a++) for (int c=-3;c<=3;c++) for (int b=-3;b<=3;b++)
            if (a*a+b*b+c*c<least && world.loaded(x+a,y+c,z+b) && world.grave(x+a,y+c,z+b)) { least = a*a+b*b+c*c; best = new int[]{x+a,y+c,z+b}; }
        return best;
    }
    private int total() { int n = 0; for (int v : body.bag().values()) n += v; return n; }
    @Override public String name() { return "Dive to a grave"; }
    private String turn(String why) {
        result = why;
        back = true;
        go = new Go(world,body,Goal.block(from[0],from[1],from[2]),false,false,1200,"");
        body.rest();
        return null;
    }
    @Override public String tick() {
        ticks++;
        if (go!=null) {
            if (!back && body.air()<150) return turn("Turned back for air");
            String said = go.tick();
            if (said==null) return null;
            boolean there = go.arrived;
            go = null;
            if (back) return there ? result : result+". The way back ended early. "+said;
            if (!there) return turn("No open way to the grave. "+said);
            used = 300-body.air();
        }
        // The way back takes as much air as the way in.
        if (body.air()<used+50) return turn(total()>held ? "Grave recovered" : "The grave did not open in time");
        body.keys(false,body.wet() && body.y()<goal[1],false);
        if (world.grave(goal[0],goal[1],goal[2])) {
            if (!body.dig(goal[0],goal[1],goal[2],false) && ++still>40) return turn("The grave is out of reach");
            return null;
        }
        body.rest();
        if (++still<30) return null;  // What did not fit into the bag lies here.
        return turn(total()>held ? "Grave recovered" : "No grave at "+goal[0]+", "+goal[1]+", "+goal[2]);
    }
}
