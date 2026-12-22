package dev.autoplayer;

/** Picks the height of a raised floor. Plain numbers, so it can be tested without the game. */
final class Terrain {
    /** Clears trees up to six blocks above the floor and spans dips up to ten deep. */
    static final int HEADROOM = 6, DROP = 10, NONE = Integer.MIN_VALUE;

    /** Floor height with the blocks to lay and to dig away for it. */
    record Levelling(int y,int place,int dig,int drop) {
        /** A floor high above the ground is hard to walk onto, so keep it low. */
        double cost() { return place+dig+drop/4.0; }
    }

    /**
     * One block above everything in the square, so nothing is dug and water stays below. Null when the square holds a building,
     * is too steep, or has no dry ground beside it from which to step up.
     */
    static Levelling level(int[][] tops,boolean[][] wet,int i,int j,int size) {
        int low=Integer.MAX_VALUE, y=NONE;
        for (int x=i;x<i+size;x++) for (int z=j;z<j+size;z++) {
            int top=tops[x][z];
            if (top==NONE) return null;
            low=Math.min(low,top);
            y=Math.max(y,wet[x][z] ? top+2 : top+1);  // The top of a pond is one block under its surface.
        }
        if (y>low+DROP || !step(tops,wet,i,j,size,y)) return null;
        int drop=0;
        for (int x=i;x<i+size;x++) for (int z=j;z<j+size;z++) drop+=y-tops[x][z];
        return new Levelling(y,size*size,0,drop);
    }
    private static boolean step(int[][] tops,boolean[][] wet,int i,int j,int size,int y) {
        for (int a=0;a<size;a++) for (int[] c : new int[][]{{i+a,j-1},{i+a,j+size},{i-1,j+a},{i+size,j+a}}) {
            if (c[0]<0 || c[1]<0 || c[0]>=tops.length || c[1]>=tops.length || wet[c[0]][c[1]]) continue;
            int top=tops[c[0]][c[1]];
            if (top==y-1 || top==y) return true;
        }
        return false;
    }
}
