package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * A* for a player. A node is the cell of the feet. Costs are ticks, so digging and bridging only win when a way round is longer.
 * Works in slices, because it runs on the game thread. Ends with the whole way, the best part of a way, or nothing.
 */
final class Finder {
    enum Move { START, WALK, DIAGONAL, UP, FALL, LEAP, CLIMB, SINK, SWIM, BRIDGE, PILLAR }
    static final class Step {
        final int x, y, z;
        final Move move;
        Step(int x,int y,int z,Move move) { this.x = x; this.y = y; this.z = z; this.move = move; }
        @Override public String toString() { return move+" "+x+"/"+y+"/"+z; }
    }
    static final class Options {
        boolean dig, place;
        /**
         * Leans towards the goal. Through rock every block costs far more than a walk, so the honest estimate would look at a whole
         * ball of rock before it gets anywhere. The way may then be longer than the best one.
         */
        boolean hurry;
        /** Blocks in the bag for bridges and pillars. */
        int blocks;
        /** Ticks since the last breath. */
        double held;
        /** Ticks that a way may lead under water. */
        double breath = BREATH;
        int nodes = 40000;
        long nanos = 1_500_000_000L;
        /** Places where earlier parts of the way ended. Looking around the same corner twice helps nobody. */
        List<int[]> seen = Collections.emptyList();
        Options dig(boolean on) { dig = on; return this; }
        Options place(int blocks) { place = blocks>0; this.blocks = blocks; return this; }
    }
    enum State { WORKING, WHOLE, PART, NOTHING }
    private static final double STRAIGHT = Goal.WALK, SLANTED = STRAIGHT*Math.sqrt(2), PLACE = 14, JUMP = 4, RISK = 25, BREATH = 170;
    private static final int[][] FLAT = {{0,-1},{0,1},{-1,0},{1,0}}, SLANT = {{1,1},{1,-1},{-1,1},{-1,-1}};
    private static final Move[] MOVES = Move.values();

    private final Ground ground;
    private final Goal goal;
    private final Options options;
    private final Ground.Table index = new Ground.Table(1<<12);
    private int[] xs = new int[1024], ys = new int[1024], zs = new int[1024], from = new int[1024], used = new int[1024];
    private float[] breath = new float[1024];
    private double[] cost = new double[1024];
    private byte[] move = new byte[1024];
    private boolean[] done = new boolean[1024];
    private int count, expanded;
    private int[] heap = new int[1024];
    private double[] rank = new double[1024];
    private int waiting;
    private int best = 0, end = -1;
    /** Best cell at the end of the loaded ground. */
    private int edge = -1;
    private double nearest = Double.MAX_VALUE, outlook = Double.MAX_VALUE;
    private long spent;
    private State state = State.WORKING;

    Finder(World world,Goal goal,Options options,int x,int y,int z) {
        ground = new Ground(world,true);
        this.goal = goal;
        this.options = options;
        reach(-1,x,y,z,Move.START,0,0,options.held);
    }
    State state() { return state; }
    int expanded() { return expanded; }
    double cost() { return end<0 ? cost[best] : cost[end]; }
    /** Why there is no whole way. */
    boolean border() { return ground.border; }

    /** Works for this long, then pauses. */
    State work(long nanos) {
        long begin = System.nanoTime(), now = begin;
        while (state==State.WORKING) {
            if (waiting==0) { state = ground.border ? part() : State.NOTHING; break; }
            int at = take();
            if (done[at]) continue;
            done[at] = true;
            double left = goal.left(xs[at],ys[at],zs[at]);
            if (goal.reached(xs[at],ys[at],zs[at])) { end = at; state = State.WHOLE; break; }
            // A little of the way so far counts too, or a detour of an hour would win by one block.
            // It must not end under water either.
            if (breath[at]==0 && left+.05*cost[at]<nearest) { nearest = left+.05*cost[at]; best = at; }
            boolean before = ground.border;
            ground.border = false;
            expand(at);
            if (ground.border && breath[at]==0) {
                double worth = left+cost[at];
                for (int[] old : options.seen) if (Math.abs(old[0]-xs[at])+Math.abs(old[2]-zs[at])<24) worth += 400;
                if (worth<outlook) { outlook = worth; edge = at; }
            }
            ground.border |= before;
            if (++expanded>=options.nodes) { state = part(); break; }
            if ((expanded&15)==0) {
                now = System.nanoTime();
                if (spent+now-begin>=options.nanos) { state = part(); break; }
                if (now-begin>=nanos) break;
            }
        }
        spent += System.nanoTime()-begin;
        return state;
    }
    private State part() {
        double begin = goal.left(xs[0],ys[0],zs[0]);
        if (best!=0 && begin-goal.left(xs[best],ys[best],zs[best])>=2*STRAIGHT) return State.PART;
        // A dead end. Walk to where the known ground ends and look from there.
        if (edge<=0) return State.NOTHING;
        best = edge;
        return State.PART;
    }
    /** The way without its start. */
    List<Step> path() {
        List<Step> way = new ArrayList<>();
        if (state!=State.WHOLE && state!=State.PART) return way;
        for (int at = state==State.WHOLE ? end : best;from[at]>=0;at = from[at]) way.add(new Step(xs[at],ys[at],zs[at],MOVES[move[at]]));
        Collections.reverse(way);
        return way;
    }

    private void grow() {
        int n = xs.length*2;
        xs = Arrays.copyOf(xs,n); ys = Arrays.copyOf(ys,n); zs = Arrays.copyOf(zs,n);
        from = Arrays.copyOf(from,n); used = Arrays.copyOf(used,n); breath = Arrays.copyOf(breath,n);
        cost = Arrays.copyOf(cost,n); move = Arrays.copyOf(move,n); done = Arrays.copyOf(done,n);
    }
    private void reach(int parent,int x,int y,int z,Move how,double total,int blocks,double held) {
        if (total>=Ground.NEVER) return;
        long key = Ground.key(x,y,z);
        int at = index.get(key);
        if (at<0) {
            if (count==xs.length) grow();
            at = count++;
            index.put(key,at);
            xs[at] = x; ys[at] = y; zs[at] = z;
        } else if (done[at] || total>=cost[at]-1e-9) return;
        from[at] = parent;
        cost[at] = total;
        move[at] = (byte) how.ordinal();
        used[at] = blocks;
        breath[at] = (float) held;
        double left = goal.left(x,y,z);
        push(at,total+(options.hurry ? 2.2*left+16*goal.depth(y) : left));
    }
    private void push(int at,double f) {
        if (waiting==heap.length) { heap = Arrays.copyOf(heap,waiting*2); rank = Arrays.copyOf(rank,waiting*2); }
        int i = waiting++;
        while (i>0 && rank[(i-1)/2]>f) { heap[i] = heap[(i-1)/2]; rank[i] = rank[(i-1)/2]; i = (i-1)/2; }
        heap[i] = at;
        rank[i] = f;
    }
    private int take() {
        int top = heap[0], last = heap[--waiting];
        double f = rank[waiting];
        int i = 0;
        for (int c;(c = 2*i+1)<waiting;i = c) {
            if (c+1<waiting && rank[c+1]<rank[c]) c++;
            if (rank[c]>=f) break;
            heap[i] = heap[c];
            rank[i] = rank[c];
        }
        heap[i] = last;
        rank[i] = f;
        return top;
    }

    /** Fire, lava or a cactus right beside the cell. */
    private double risk(int x,int y,int z) {
        double sum = 0;
        for (int[] d : FLAT) for (int up=-1;up<=1;up++) if (ground.hurts(x+d[0],y+up,z+d[1])) sum += RISK;
        return sum;
    }
    private void go(int at,int x,int y,int z,Move how,double price,int blocks) {
        if (price>=Ground.NEVER) return;
        double held = ground.water(x,y+1,z) ? breath[at]+price : 0;
        // Whoever is short of air already may use up what is left.
        if (held>(options.held>BREATH/2 ? 290 : options.breath)) return;
        reach(at,x,y,z,how,cost[at]+price+risk(x,y,z),used[at]+blocks,held);
    }

    private void expand(int at) {
        int x = xs[at], y = ys[at], z = zs[at];
        Move came = MOVES[move[at]];
        boolean built = came==Move.BRIDGE || came==Move.PILLAR;
        boolean wet = ground.water(x,y,z), rungs = ground.climb(x,y,z);
        // Something under the feet to jump from. The start counts, because the player stands there.
        boolean firm = built || ground.floor(x,y-1,z) || ground.low(x,y,z);
        double drag = wet ? 2.2 : 1;
        double head = ground.clear(x,y+2,z,options.dig);
        // Sand right above the own head would bury the player.
        if ((ground.look(x,y+2,z)&Ground.FALLS)!=0 || head>0 && (ground.look(x,y+3,z)&Ground.FALLS)!=0) head = Ground.NEVER;

        for (int side=0;side<4;side++) {
            int a = x+FLAT[side][0], b = z+FLAT[side][1];
            double upper = ground.clear(a,y+1,b,options.dig);
            boolean flat = ground.low(a,y,b);
            double enter = upper+(flat ? ground.clear(a,y+2,b,options.dig) : ground.clear(a,y,b,options.dig));
            boolean lands = flat || ground.floor(a,y-1,b);
            if (enter<Ground.NEVER) {
                boolean pool = ground.water(a,y,b);
                if (lands || pool || ground.climb(a,y,b)) go(at,a,y,b,pool ? Move.SWIM : Move.WALK,STRAIGHT*(pool ? 2.2 : drag)+enter,0);
                else if (options.place && firm && !rungs && !wet && used[at]<options.blocks && ground.fits(a,y-1,b))
                    go(at,a,y,b,Move.BRIDGE,STRAIGHT*3+PLACE+enter,1);
            }
            // Down into the next column. Stairs of one block may be dug, a real fall has to be open.
            if (enter<Ground.NEVER && !flat && !ground.water(a,y,b)) fall(at,a,y,b,enter);
            // Up by one.
            if (head<Ground.NEVER && ground.floor(a,y,b) && (firm || wet || rungs && ground.world.wall(x,y,z)==side)) {
                double price = STRAIGHT*drag+JUMP+head+ground.clear(a,y+2,b,options.dig)+ground.clear(a,y+1,b,options.dig)+(wet ? 6 : 0);
                go(at,a,y+1,b,Move.UP,price,0);
            }
            if (firm && !wet && !rungs) leap(at,x,y,z,FLAT[side][0],FLAT[side][1]);
        }
        if (firm && !wet) for (int[] d : SLANT) {
            int a = x+d[0], b = z+d[1];
            if (ground.floor(a,y-1,b) && open(a,y,b) && open(x,y,b) && open(a,y,z)) go(at,a,y,b,Move.DIAGONAL,SLANTED,0);
        }
        // Ladders and vines.
        if (rungs && ground.climb(x,y+1,z) && ground.world.wall(x,y,z)>=0 && ground.fits(x,y+2,z)) go(at,x,y+1,z,Move.CLIMB,8.5,0);
        if (ground.climb(x,y-1,z) && ground.fits(x,y-1,z) || rungs && !wet && ground.fits(x,y-1,z) && ground.floor(x,y-2,z)) go(at,x,y-1,z,Move.SINK,6.7,0);
        if (wet) {
            if (ground.water(x,y+1,z) && ground.fits(x,y+2,z)) go(at,x,y+1,z,Move.SWIM,10,0);
            if (ground.water(x,y-1,z) && ground.fits(x,y-1,z)) go(at,x,y-1,z,Move.SWIM,12,0);
        }
        if (options.place && firm && !wet && !rungs && used[at]<options.blocks && head<Ground.NEVER && ground.fits(x,y,z))
            go(at,x,y+1,z,Move.PILLAR,PLACE+6+head,1);
    }
    private boolean open(int x,int y,int z) { return ground.fits(x,y,z) && ground.fits(x,y+1,z); }

    private void fall(int at,int a,int y,int b,double enter) {
        for (int deep=1;deep<=20;deep++) {
            int c = y-deep;
            double price = STRAIGHT*1.2+enter+2*deep;
            if (ground.low(a,c,b)) {
                if (deep<=3) go(at,a,c,b,Move.FALL,price,0);
                return;
            }
            if (!ground.fits(a,c,b)) {
                // Dig a stair down. Only one step, so there is always a way back up.
                if (deep>1 || !options.dig || !ground.floor(a,c-1,b)) return;
                go(at,a,c,b,Move.FALL,price+ground.clear(a,c,b,true),0);
                return;
            }
            if (ground.water(a,c,b)) {
                // One layer of water does not stop a long fall.
                if (deep<=3 || ground.water(a,c-1,b)) go(at,a,c,b,Move.FALL,price,0);
                return;
            }
            if (ground.climb(a,c,b) || ground.floor(a,c-1,b)) {
                if (deep<=3) go(at,a,c,b,Move.FALL,price,0);
                return;
            }
        }
    }
    /** Over a gap of one block, without running. */
    private void leap(int at,int x,int y,int z,int dx,int dz) {
        int a = x+dx, b = z+dz, a2 = a+dx, b2 = b+dz;
        if (!open(a,y,b) || ground.floor(a,y-1,b) || !ground.fits(a,y+2,b) || !ground.fits(x,y+2,z)
                || !ground.floor(a2,y-1,b2) || !open(a2,y,b2) || !ground.fits(a2,y+2,b2) || ground.water(a,y,b) || ground.climb(a,y,b)) return;
        // Whoever slips must not land in lava or fall far.
        int deep = 1;
        while (deep<=3 && ground.fits(a,y-deep,b) && !ground.water(a,y-deep,b)) deep++;
        if (deep>3 && !ground.floor(a,y-4,b) || ground.hurts(a,y-deep,b)) return;
        go(at,a2,y,b2,Move.LEAP,2*STRAIGHT+JUMP+3,0);
    }

    /** Cells that must be free before this step, in the order to dig them. */
    static int[][] room(Ground ground,int x,int y,int z,Step to) {
        switch (to.move) {
            case UP: return new int[][]{{x,y+2,z},{to.x,to.y+1,to.z},{to.x,to.y,to.z}};
            case FALL: {
                int[][] cells = new int[y+2-to.y][];
                boolean low = ground.low(to.x,to.y,to.z);
                for (int i=0;i<cells.length;i++) cells[i] = new int[]{to.x,y+1-i,to.z};
                return low ? Arrays.copyOf(cells,cells.length-1) : cells;
            }
            case CLIMB: case PILLAR: return new int[][]{{x,y+2,z}};
            case SINK: return new int[][]{{to.x,to.y,to.z}};
            case LEAP: return new int[][]{{(x+to.x)/2,y+1,(z+to.z)/2},{(x+to.x)/2,y,(z+to.z)/2},{to.x,to.y+1,to.z},{to.x,to.y,to.z}};
            case SWIM: case WALK: case DIAGONAL: case BRIDGE: case START: default:
                if (to.x==x && to.z==z) return new int[][]{{x,to.y>y ? to.y+1 : to.y,z}};
                return ground.low(to.x,to.y,to.z) ? new int[][]{{to.x,to.y+2,to.z},{to.x,to.y+1,to.z}} : new int[][]{{to.x,to.y+1,to.z},{to.x,to.y,to.z}};
        }
    }
}
