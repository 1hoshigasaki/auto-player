package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Where trees can grow, what stands there already, and where a portal fits. Reads loaded ground only. The answers are those of the 1.20.1 bridge. */
final class Grove {
    static final int RADIUS = 12, FAR = 40, SPACE = 4, HEAD = 8;

    static Map<String,Object> look(World world,int x,int y,int z,int count) {
        Map<String,Integer> logs = new TreeMap<>(), saplings = new TreeMap<>();
        List<int[]> taken = new ArrayList<>(), spots = new ArrayList<>();
        for (int a=x-RADIUS;a<=x+RADIUS;a++) for (int b=z-RADIUS;b<=z+RADIUS;b++) for (int c=Math.max(1,y-8);c<=y+16;c++) {
            if (!world.loaded(a,c,b)) continue;
            boolean log = world.log(a,c,b), young = world.sapling(a,c,b);
            if (!log && !young) continue;
            (log ? logs : saplings).merge(world.name(a,c,b),1,Integer::sum);
            if (young || !world.log(a,c-1,b)) taken.add(new int[]{a,c,b});
        }
        for (int a=x-FAR;a<=x+FAR;a++) for (int b=z-FAR;b<=z+FAR;b++) for (int c=y+8;c>=Math.max(1,y-8);c--)
            if (world.loaded(a,c,b) && free(world,a,c,b)) { spots.add(new int[]{a,c,b}); break; }
        int[] middle = {x,y,z};
        List<int[]> here = group(world,near(spots,middle),taken,count), best = Collections.emptyList();
        spots.sort(Comparator.comparingInt(p -> flat(p,middle)));
        // A full patch for a new farm, so the nearest one that has room for all.
        for (int i=0;i<spots.size() && best.size()<count;i+=5) {
            List<int[]> found = group(world,near(spots,spots.get(i)),Collections.<int[]>emptyList(),count);
            if (found.size()>best.size()) best = found;
        }
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("logs",logs);
        row.put("saplings",saplings);
        row.put("taken",taken);
        row.put("spots",rows(world,here));
        row.put("site",rows(world,best));
        return row;
    }
    private static int flat(int[] a,int[] b) { return (a[0]-b[0])*(a[0]-b[0])+(a[2]-b[2])*(a[2]-b[2]); }
    private static List<int[]> near(List<int[]> spots,int[] middle) {
        List<int[]> all = new ArrayList<>();
        for (int[] p : spots) if (flat(p,middle)<=RADIUS*RADIUS) all.add(p);
        all.sort(Comparator.comparingInt(p -> flat(p,middle)));
        return all;
    }
    private static List<int[]> group(World world,List<int[]> spots,List<int[]> taken,int count) {
        List<int[]> picked = new ArrayList<>();
        next: for (int[] p : spots) {
            if (picked.size()>=count) break;
            for (int[] q : taken) if (flat(p,q)<SPACE*SPACE) continue next;
            for (int[] q : picked) if (flat(p,q)<SPACE*SPACE) continue next;
            if (stand(world,p)!=null && !occupied(world,p)) picked.add(p);
        }
        return picked;
    }
    private static List<Object> rows(World world,List<int[]> spots) {
        List<Object> rows = new ArrayList<>();
        for (int[] p : spots) {
            Map<String,Object> row = new LinkedHashMap<>();
            row.put("pos",p);
            row.put("stand",stand(world,p));
            rows.add(row);
        }
        return rows;
    }
    private static boolean clear(World world,int x,int y,int z) {
        return !world.solid(x,y,z) && !world.liquid(x,y,z) && !world.sapling(x,y,z) && world.crop(x,y,z)==0;
    }
    /** Soil under the open sky with room for a trunk. */
    private static boolean free(World world,int x,int y,int z) {
        if (!world.soil(x,y-1,z) || !world.sky(x,y,z)) return false;
        for (int up=0;up<HEAD;up++) if (!clear(world,x,y+up,z)) return false;
        return true;
    }
    /** Trees must not grow into machines. */
    private static boolean occupied(World world,int[] p) {
        for (int a=-5;a<=5;a++) for (int c=-3;c<=5;c++) for (int b=-5;b<=5;b++) if (world.machine(p[0]+a,p[1]+c,p[2]+b)) return true;
        return false;
    }
    private static int[] stand(World world,int[] p) {
        for (int s=0;s<4;s++) {
            int a = p[0]+World.DX[s], b = p[2]+World.DZ[s];
            if (world.height(a,p[1]-1,b)==1 && clear(world,a,p[1],b) && clear(world,a,p[1]+1,b)) return new int[]{a,p[1],b};
        }
        return null;
    }

    private static final String[] NAMES = {"north","south","west","east"};
    /** Flat open ground for a portal frame with two rows to work from in front. The corner is its lowest left block. */
    static Map<String,Object> gate(World world,int x,int y,int z) {
        List<int[]> cells = new ArrayList<>();
        for (int a=-20;a<=20;a++) for (int b=-20;b<=20;b++) for (int c=-4;c<=4;c++) cells.add(new int[]{x+a,y+c,z+b});
        cells.sort(Comparator.comparingInt(p -> Math.abs(p[0]-x)+Math.abs(p[1]-y)+Math.abs(p[2]-z)));
        for (int[] at : cells) for (int s=0;s<4;s++) {
            int dx = World.DX[s], dz = World.DZ[s], rx = -dz, rz = dx;  // To the right of the way it looks.
            if (!fits(world,at,dx,dz,rx,rz)) continue;
            Map<String,Object> row = new LinkedHashMap<>();
            row.put("stand",at);
            row.put("corner",new int[]{at[0]+2*dx-rx,at[1],at[2]+2*dz-rz});
            for (int r=0;r<4;r++) if (World.DX[r]==rx && World.DZ[r]==rz) row.put("right",NAMES[r]);
            row.put("cast",new int[]{at[0]+dx,at[1],at[2]+dz});
            return row;
        }
        throw new IllegalArgumentException("No flat open ground for a portal here");
    }
    private static boolean fits(World world,int[] at,int dx,int dz,int rx,int rz) {
        for (int deep=0;deep<=3;deep++) for (int lat=-1;lat<3;lat++) {
            int a = at[0]+dx*deep+rx*lat, b = at[2]+dz*deep+rz*lat;
            if (!world.loaded(a,at[1],b) || world.height(a,at[1]-1,b)!=1) return false;
            for (int up=0;up<(deep==2 ? 5 : 2);up++) if (!clear(world,a,at[1]+up,b) || world.plant(a,at[1]+up,b)) return false;
        }
        return true;
    }
}
