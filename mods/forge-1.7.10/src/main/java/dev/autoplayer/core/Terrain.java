package dev.autoplayer.core;

import java.util.LinkedHashMap;
import java.util.Map;

/** Finds flat dry ground for a raised floor. The rule is the same as in the 1.20.1 bridge. */
final class Terrain {
    static final int HEADROOM = 6, DROP = 10, NONE = Integer.MIN_VALUE, REACH = 40;

    /**
     * One block above everything in the square, so nothing is dug and water stays below. NONE when the square holds a building,
     * is too steep, or has no dry ground beside it from which to step up.
     */
    static int level(int[][] tops,boolean[][] wet,int i,int j,int size) {
        int low = Integer.MAX_VALUE, y = NONE;
        for (int x=i;x<i+size;x++) for (int z=j;z<j+size;z++) {
            int top = tops[x][z];
            if (top==NONE) return NONE;
            low = Math.min(low,top);
            y = Math.max(y,wet[x][z] ? top+2 : top+1);  // The top of a pond is one block under its surface.
        }
        return y>low+DROP || !step(tops,wet,i,j,size,y) ? NONE : y;
    }
    private static boolean step(int[][] tops,boolean[][] wet,int i,int j,int size,int y) {
        for (int a=0;a<size;a++) for (int[] c : new int[][]{{i+a,j-1},{i+a,j+size},{i-1,j+a},{i+size,j+a}}) {
            if (c[0]<0 || c[1]<0 || c[0]>=tops.length || c[1]>=tops.length || wet[c[0]][c[1]]) continue;
            int top = tops[c[0]][c[1]];
            if (top==y-1 || top==y) return true;
        }
        return false;
    }

    private static int top(World world,int x,int y,int z) {
        int at = Math.min(world.layers()-1,y+24), low = Math.max(1,y-24);
        if (!world.loaded(x,y,z) || world.solid(x,at,z) && !world.plant(x,at,z)) return NONE;
        for (;at>low;at--) {
            if (world.liquid(x,at,z)) return world.hazard(x,at,z) ? NONE : at-1;
            if (world.solid(x,at,z) && !world.plant(x,at,z)) return world.breakable(x,at,z) && world.height(x,at,z)==1 ? at : NONE;
        }
        return NONE;
    }
    /** True when water beside the square would run onto the floor. */
    private static boolean floods(World world,int x,int y,int z,int size) {
        for (int a=-1;a<=size;a++) for (int up=1;up<=HEADROOM;up++)
            if (world.liquid(x+a,y+up,z-1) || world.liquid(x+a,y+up,z+size) || world.liquid(x-1,y+up,z+a) || world.liquid(x+size,y+up,z+a)) return true;
        return false;
    }

    /** The best square near x, z. Reads loaded blocks only. Empty when there is none. */
    static Map<String,Object> plot(World world,int x,int y,int z,int size) {
        Go.check(size>=5 && size<=24,"Choose a side from 5 to 24");
        int span = 2*REACH+size;
        int[][] tops = new int[span][span];
        boolean[][] wet = new boolean[span][span];
        for (int i=0;i<span;i++) for (int j=0;j<span;j++) {
            tops[i][j] = top(world,x-REACH+i,y,z-REACH+j);
            wet[i][j] = tops[i][j]!=NONE && world.liquid(x-REACH+i,tops[i][j]+1,z-REACH+j);
        }
        double least = Double.MAX_VALUE;
        Map<String,Object> best = new LinkedHashMap<>();
        for (int i=0;i+size<=span;i++) for (int j=0;j+size<=span;j++) {
            int floor = level(tops,wet,i,j,size);
            if (floor==NONE || Math.abs(floor-y)>12) continue;
            int drop = 0;
            for (int a=i;a<i+size;a++) for (int b=j;b<j+size;b++) drop += floor-tops[a][b];
            double cost = size*size+drop/4.0+2*Math.hypot(i+size/2.0-REACH,j+size/2.0-REACH);
            if (cost>=least || floods(world,x-REACH+i,floor,z-REACH+j,size)) continue;
            least = cost;
            best.put("corner",new int[]{x-REACH+i,floor,z-REACH+j});
            best.put("place",size*size);
            best.put("dig",0);
            best.put("size",size);
        }
        return best;
    }
}
