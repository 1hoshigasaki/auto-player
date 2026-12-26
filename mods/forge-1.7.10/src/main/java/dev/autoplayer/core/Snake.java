package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Set;

/**
 * Plans rows of 3 by 3 tunnels side by side through one layer of a vein. The end of a row leads into the next one,
 * so the player goes back and forth like a snake and never walks a finished row again.
 */
public final class Snake {
    static final int LONGEST = 64, FEWEST = 4;
    /** Seconds do not matter here, only which plan is better. A slice with nine blocks counts 1. */
    private static final double SETUP = 8, TRAVEL = 1.5, CLIMB = 4;

    /** Slice s and lateral l in one layer. Along x or along z. */
    private static final class Sheet {
        final Lane.Rock rock;
        final int x, y, z, reach, span;
        final boolean east;
        final int[][] column;
        final byte[] safe;
        Sheet(Lane.Rock rock,int x,int y,int z,int reach,boolean east,int[][] column) {
            this.rock = rock;
            this.x = x;
            this.y = y;
            this.z = z;
            this.reach = reach;
            this.east = east;
            this.column = column;
            span = 2*reach+1;
            safe = new byte[span*span*2];
        }
        int px(int s,int l) { return x-reach+(east ? s : l); }
        int pz(int s,int l) { return z-reach+(east ? l : s); }
        /** Ore in the 3 by 3 slice. */
        int ores(int s,int l) {
            int n = 0;
            for (int side=Math.max(0,l-1);side<=Math.min(span-1,l+1);side++) n += east ? column[s][side] : column[side][s];
            return n;
        }
        boolean safe(int s,int l,boolean across) {
            if (s<0 || l<0 || s>=span || l>=span) return false;
            int at = (s*span+l)*2+(across ? 1 : 0);
            if (safe[at]==0) {
                boolean alongX = east!=across;
                safe[at] = (byte) (Lane.safe(rock,px(s,l),y,pz(s,l),alongX ? 1 : 0,alongX ? 0 : 1) ? 1 : 2);
            }
            return safe[at]==1;
        }
    }

    static String key(int x,int y,int z) { return x+"/"+y+"/"+z; }

    /** The rows with the most ore for the time, near the player at x, y, z. Empty when only scattered ore is left. */
    public static List<Lane> plan(Lane.Rock rock,int x,int y,int z,int reach,int height,int wanted,Set<String> banned) {
        int span = 2*reach+1;
        List<Lane> best = Collections.emptyList();
        double[] most = {0};
        // Count every ore once, then slide a window of three layers over it.
        int[][][] layer = new int[2*height+3][][];
        for (int up=0;up<layer.length;up++) {
            int[][] found = null;
            for (int i=0;i<span;i++) for (int j=0;j<span;j++) if (rock.ore(x-reach+i,y-height+up,z-reach+j)) {
                if (found==null) found = new int[span][span];
                found[i][j] = 1;
            }
            layer[up] = found;
        }
        for (int up=-height;up<=height;up++) {
            int[][] column = new int[span][span];
            int total = 0;
            for (int k=0;k<3;k++) {
                int[][] one = layer[up+height+k];
                if (one!=null) for (int i=0;i<span;i++) for (int j=0;j<span;j++) { column[i][j] += one[i][j]; total += one[i][j]; }
            }
            if (total<Math.min(FEWEST,wanted)) continue;
            for (int axis=0;axis<2;axis++) {
                Sheet sheet = new Sheet(rock,x,y+up,z,reach,axis==0,column);
                for (int phase=0;phase<3;phase++) {
                    List<Lane> found = rows(sheet,phase,wanted,banned,x,y,z,most);
                    if (found!=null) best = found;
                }
            }
        }
        return best;
    }

    private static List<Lane> rows(Sheet sheet,int phase,int wanted,Set<String> banned,int px,int py,int pz,double[] most) {
        int rows = (sheet.span-phase)/3;
        int[] first = new int[rows], last = new int[rows], total = new int[rows];
        for (int r=0;r<rows;r++) {
            first[r] = -1;
            for (int s=0;s<sheet.span;s++) {
                int n = sheet.ores(s,phase+1+3*r);
                if (n==0) continue;
                if (first[r]<0) first[r] = s;
                last[r] = s;
                total[r] += n;
            }
        }
        List<Lane> best = null;
        for (int r=0;r<rows;r++) if (total[r]>0) for (int down=-1;down<=1;down+=2) {
            // Start at a border of the vein. Rows in the middle are only a start when nothing lies behind them, or the vein is long.
            int behind = r-down;
            if (behind>=0 && behind<rows && total[behind]>=FEWEST && total[r]<wanted) continue;
            for (int way=-1;way<=1;way+=2) {
                List<Lane> plan = walk(sheet,phase,r,down,way,first,last,total,wanted,banned,px,py,pz,most);
                if (plan!=null) best = plan;
            }
        }
        return best;
    }

    private static List<Lane> walk(Sheet sheet,int phase,int row,int down,int way,int[] first,int[] last,int[] total,int wanted,Set<String> banned,
                                   int px,int py,int pz,double[] most) {
        int s = way>0 ? first[row]-1 : last[row]+1, l = phase+1+3*row;
        if (!sheet.safe(s,l,false)) return null;
        int sx = sheet.px(s,l), sz = sheet.pz(s,l);
        if (banned.contains(key(sx,sheet.y,sz))) return null;
        double cost = SETUP+TRAVEL*(Math.abs(sx-px)+Math.abs(sz-pz))+CLIMB*Math.abs(sheet.y-py);
        List<Lane> legs = new ArrayList<>(), best = null;
        int got = 0;
        for (int r=row;;r+=down,way=-way) {
            int next = r+down;
            boolean more = next>=0 && next<first.length && total[next]>0;
            // Go on to where the next row begins, so the turn is at its far end and nothing is left behind.
            int far = way>0 ? last[r] : first[r];
            int turn = !more ? far : way>0 ? Math.max(far,last[next]) : Math.min(far,first[next]);
            int from = s, ores = 0, useful = s, gained = 0;
            while (s!=turn && (turn-s)*way>0 && Math.abs(s-from)<LONGEST && sheet.safe(s+way,l,false)) {
                s += way;
                int n = sheet.ores(s,l);
                ores += n;
                if (n>0) { useful = s; gained = ores; }
                if (got+ores>=wanted) break;
            }
            // This row may be the last. Then it ends at its last ore.
            if (useful!=from && got+gained>=Math.min(FEWEST,wanted)) {
                double value = Math.min(got+gained,wanted)/(cost+Math.abs(useful-from));
                if (value>most[0]) {
                    most[0] = value;
                    best = new ArrayList<>(legs);
                    best.add(leg(sheet,from,l,useful,l,gained));
                }
            }
            if (s!=from) legs.add(leg(sheet,from,l,s,l,ores));
            got += ores;
            cost += Math.abs(s-from);
            if (s!=turn || !more || got>=wanted) return best;
            for (int k=1;k<=3;k++) if (!sheet.safe(s,l+down*k,true)) return best;
            legs.add(leg(sheet,s,l,s,l+3*down,0));
            cost += 3;
            l += 3*down;
        }
    }
    private static Lane leg(Sheet sheet,int s,int l,int s2,int l2,int ores) {
        int x = sheet.px(s,l), z = sheet.pz(s,l), x2 = sheet.px(s2,l2), z2 = sheet.pz(s2,l2);
        return new Lane(x,sheet.y,z,Integer.signum(x2-x),Integer.signum(z2-z),Math.abs(x2-x)+Math.abs(z2-z),ores);
    }
}
