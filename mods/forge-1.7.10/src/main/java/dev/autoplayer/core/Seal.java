package dev.autoplayer.core;

/** Puts blocks from the bag into all lava within reach, nearest first. The player stands still. */
final class Seal implements Job {
    private final World world;
    private final Body body;
    private int wait, tries, before;
    private final int start;

    Seal(World world,Body body) {
        this.world = world;
        this.body = body;
        start = before = count();
        Go.check(start>0,"No lava within reach");
        Go.check(body.blocks()>0,"Need dirt or cobblestone");
    }
    @Override public String name() { return "Close off lava"; }
    private boolean lava(int x,int y,int z) { return world.loaded(x,y,z) && world.liquid(x,y,z) && world.hazard(x,y,z); }
    private int count() {
        int n = 0, x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        for (int a=-4;a<=4;a++) for (int c=-4;c<=5;c++) for (int b=-4;b<=4;b++) if (lava(x+a,y+c,z+b)) n++;
        return n;
    }
    @Override public String tick() {
        body.rest();
        body.keys(false,false,true);
        if (wait-->0) return null;
        int left = count();
        if (left<before) tries = 0;
        before = left;
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z()), side = -1;
        int[] best = null;
        double least = Double.MAX_VALUE;
        for (int a=x-4;a<=x+4;a++) for (int c=y-4;c<=y+5;c++) for (int b=z-4;b<=z+4;b++) {
            double gap = Math.hypot(Math.hypot(a+.5-body.x(),b+.5-body.z()),c+.5-body.y()-1);
            if (gap>=least || !lava(a,c,b)) continue;
            int s = Aim.side(world,(i,j,k) -> world.solid(i,j,k) && world.height(i,j,k)==1 && !world.machine(i,j,k),body.x(),body.y(),body.z(),a,c,b);
            if (s>=0) { least = gap; best = new int[]{a,c,b}; side = s; }
        }
        if (best==null || body.blocks()<1 || ++tries>10) {
            body.keys(false,false,false);
            return "Closed off "+(start-left)+" of "+start+" lava blocks"+(body.blocks()<1 ? ". Out of blocks" : "");
        }
        body.place(best[0],best[1],best[2],side);
        wait = 4;
        return null;
    }
}
