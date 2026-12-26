package dev.autoplayer.core;

/** Straight down on a pillar, by digging the block underfoot. Every fall is one block. */
final class Down implements Job {
    private final World world;
    private final Body body;
    private final int x, z, bottom;
    private int waited;

    Down(World world,Body body,int x,int z,int bottom) {
        this.world = world;
        this.body = body;
        this.x = x;
        this.z = z;
        this.bottom = bottom;
    }
    @Override public String name() { return "Climb down to "+bottom; }
    private String end(String why) {
        body.rest();
        body.keys(false,false,false);
        return why;
    }
    @Override public String tick() {
        int feet = (int) Math.floor(body.y()+.2);
        if (!body.ground()) { end(""); return null; }
        if (feet<=bottom) return end("Down again");
        double gap = Math.hypot(x+.5-body.x(),z+.5-body.z());
        if (gap>1.5) return end("Left the pillar at "+feet);
        if (gap>.12) {
            body.rest();
            body.look(x+.5,feet+1.62,z+.5);
            body.keys(true,false,true);
            return ++waited>200 ? end("No way down at "+feet) : null;
        }
        body.keys(false,false,false);
        // The one below has to hold.
        if (!world.breakable(x,feet-1,z) || !world.solid(x,feet-2,z) || new Ground(world,false).floods(x,feet-1,z) || ++waited>40000) return end("No way down at "+feet);
        body.dig(x,feet-1,z,false);
        return null;
    }
}
