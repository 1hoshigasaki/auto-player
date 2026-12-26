package dev.autoplayer.core;

/** Where a way may end. Costs are ticks. */
interface Goal {
    /** Never more than the real cost, otherwise the way is not the shortest. */
    double WALK = 4.63, UP = 3, DOWN = 1;
    boolean reached(int x,int y,int z);
    double left(int x,int y,int z);
    /** Layers to go up or down. */
    default int depth(int y) { return 0; }

    static double flat(int dx,int dz) {
        int a = Math.abs(dx), b = Math.abs(dz);
        return WALK*(Math.max(a,b)+(Math.sqrt(2)-1)*Math.min(a,b));
    }
    static double tall(int dy) { return dy>0 ? UP*dy : -DOWN*dy; }

    static Goal block(int gx,int gy,int gz) {
        return new Goal() {
            public boolean reached(int x,int y,int z) { return x==gx && y==gy && z==gz; }
            public double left(int x,int y,int z) { return flat(gx-x,gz-z)+tall(gy-y); }
            @Override public int depth(int y) { return Math.abs(gy-y); }
        };
    }
    static Goal column(int gx,int gz) {
        return new Goal() {
            public boolean reached(int x,int y,int z) { return x==gx && z==gz; }
            public double left(int x,int y,int z) { return flat(gx-x,gz-z); }
        };
    }
    static Goal near(int gx,int gy,int gz,double reach) {
        return new Goal() {
            public boolean reached(int x,int y,int z) { return (x-gx)*(x-gx)+(y-gy)*(y-gy)+(z-gz)*(z-gz)<=reach*reach; }
            public double left(int x,int y,int z) { return Math.max(0,flat(gx-x,gz-z)+tall(gy-y)-(WALK+UP)*reach); }
            @Override public int depth(int y) { return (int) Math.max(0,Math.abs(gy-y)-reach); }
        };
    }
    /** Anywhere with the head out of the water. */
    static Goal air(World world) {
        return new Goal() {
            public boolean reached(int x,int y,int z) { return world.loaded(x,y+1,z) && !world.liquid(x,y+1,z); }
            public double left(int x,int y,int z) { return 0; }
        };
    }
    /** The eyes are close enough to dig this block, but the feet do not stand in or right on it. */
    static Goal touch(int gx,int gy,int gz,double reach) {
        return new Goal() {
            public boolean reached(int x,int y,int z) {
                double up = gy+.5-y-1.62;
                return (x-gx)*(x-gx)+up*up+(z-gz)*(z-gz)<=reach*reach && !(x==gx && z==gz && gy<=y);
            }
            public double left(int x,int y,int z) { return Math.max(0,flat(gx-x,gz-z)+tall(gy-y)-(WALK+UP)*(reach+2)); }
            @Override public int depth(int y) { return (int) Math.max(0,Math.abs(gy-y)-reach-2); }
        };
    }
}
