package dev.autoplayer;

import java.util.Set;

/**
 * One straight 3 by 3 tunnel through a vein. The player stands on the start cell and digs in one direction.
 * Knows nothing about the game, so it can be tested alone.
 */
record Lane(int x,int y,int z,int dx,int dz,int length,int ores) {
    interface Rock {
        boolean ore(int x,int y,int z);
        /** Fluid, machine, ladder, bedrock or not loaded. */
        boolean bad(int x,int y,int z);
        boolean floor(int x,int y,int z);
    }
    static final int LONGEST = 32, FEWEST = 4;

    /** Slices count from 1. Slice 0 is where the player starts. */
    int px(int slice,int side) { return x+dx*slice+dz*side; }
    int pz(int slice,int side) { return z+dz*slice+dx*side; }
    int along(int px,int pz) { return (px-x)*dx+(pz-z)*dz; }
    int aside(int px,int pz) { return (px-x)*dz+(pz-z)*dx; }
    String key() { return (dx!=0 ? "x"+z : "z"+x)+"/"+y; }

    /** A slice keeps one block of distance to anything that must not be opened or broken. */
    static boolean safe(Rock rock,int x,int y,int z,int dx,int dz) {
        if (!rock.floor(x,y-1,z)) return false;
        for (int ahead=-1;ahead<=1;ahead++) for (int side=-2;side<=2;side++) for (int up=-1;up<=3;up++)
            if (rock.bad(x+dx*ahead+dz*side,y+up,z+dz*ahead+dx*side)) return false;
        return true;
    }
    private static int ores(Rock rock,int x,int y,int z,int dx,int dz) {
        int n = 0;
        for (int side=-1;side<=1;side++) for (int up=0;up<3;up++) if (rock.ore(x+dz*side,y+up,z+dx*side)) n++;
        return n;
    }

    /** The tunnel with the most ore for the time it takes, near the player at x, y, z. Null when only scattered ore is left. */
    static Lane best(Rock rock,int x,int y,int z,int reach,int height,int wanted,Set<String> banned) {
        Lane best = null;
        double most = 0;
        int span = 2*reach+1;
        var count = new int[span];
        var safe = new boolean[span];
        for (int up=-height;up<=height;up++) for (int axis=0;axis<2;axis++) for (int off=-reach;off<=reach;off++) {
            int dx = axis==0 ? 1 : 0, dz = 1-dx, total = 0;
            int left = dx==1 ? x-reach : x+off, back = dz==1 ? z-reach : z+off;
            if (banned.contains(new Lane(left,y+up,back,dx,dz,0,0).key())) continue;
            for (int i=0;i<span;i++) total += count[i] = ores(rock,left+dx*i,y+up,back+dz*i,dx,dz);
            if (total<FEWEST) continue;
            for (int i=0;i<span;i++) safe[i] = safe(rock,left+dx*i,y+up,back+dz*i,dx,dz);
            for (int way=-1;way<=1;way+=2) for (int first=1;first<span-1;first++) {
                int start = first-way;
                if (count[first]==0 || !safe[first] || !safe[start]) continue;
                int sx = left+dx*start, sz = back+dz*start, sum = 0;
                // Getting there is slow, single blocks and stairs. The tunnel itself takes nine at a time.
                double travel = 8+1.5*(Math.abs(sx-x)+Math.abs(sz-z))+4*Math.abs(up);
                for (int n=1;n<=LONGEST;n++) {
                    int at = start+way*n;
                    if (at<0 || at>=span || !safe[at]) break;
                    sum += count[at];
                    if (count[at]==0 || sum<Math.min(FEWEST,wanted)) continue;
                    double value = Math.min(sum,wanted)/(travel+n);
                    if (value>most) {
                        most = value;
                        best = new Lane(sx,y+up,sz,dx*way,dz*way,n,sum);
                    }
                    if (sum>=wanted) break;
                }
            }
        }
        return best;
    }
}
