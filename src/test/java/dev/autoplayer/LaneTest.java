package dev.autoplayer;

import org.junit.Test;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import static org.junit.Assert.*;

public class LaneTest {
    private final Set<List<Integer>> ore = new HashSet<>(), bad = new HashSet<>(), holes = new HashSet<>();
    private final Lane.Rock rock = new Lane.Rock() {
        public boolean ore(int x,int y,int z) { return ore.contains(List.of(x,y,z)); }
        public boolean bad(int x,int y,int z) { return bad.contains(List.of(x,y,z)); }
        public boolean floor(int x,int y,int z) { return !holes.contains(List.of(x,y,z)) && !bad.contains(List.of(x,y,z)); }
    };
    private Lane best(int wanted) { return Lane.best(rock,0,10,0,32,12,wanted,Set.of()); }

    @Test public void goesStraightThroughTheVein() {
        for (int x=5;x<25;x++) for (int z=-3;z<=3;z++) for (int y=9;y<14;y++) if ((x+2*z+3*y)%4==0) ore.add(List.of(x,y,z));
        var lane = best(40);
        assertEquals(1,lane.dx());
        assertEquals(0,lane.dz());
        assertEquals(4,lane.x());
        assertTrue(lane.ores()>=40);
        assertTrue(lane.length()<=20);
        assertEquals(5,lane.px(1,0));
        assertEquals(0,lane.along(lane.x(),lane.z()));
        assertTrue(Lane.best(rock,0,10,0,32,12,3,Set.of()).length()<=3);
        assertNotEquals(lane.key(),Lane.best(rock,0,10,0,32,12,40,Set.of(lane.key())).key());
    }
    @Test public void stopsBeforeLavaAndHoles() {
        for (int x=5;x<25;x++) ore.add(List.of(x,11,0));
        bad.add(List.of(16,12,2));
        for (int z=-1;z<=1;z++) holes.add(List.of(9,9,z));
        var lane = best(64);
        assertNotNull(lane);
        for (int n=0;n<=lane.length();n++) {
            assertTrue(Math.abs(lane.px(n,0)-16)>1 || Math.abs(lane.pz(n,0)-2)>2 || lane.y()>13 || lane.y()<9);
            assertFalse(holes.contains(List.of(lane.px(n,0),lane.y()-1,lane.pz(n,0))));
        }
    }
    @Test public void leavesScatteredOreAlone() {
        for (int x=-30;x<=30;x+=30) ore.add(List.of(x,10,x));
        assertNull(best(64));
    }

    /** A worker drowned in a flooded tunnel. It dug at the roof for 34 seconds with an open way behind it. */
    @Test public void theWayToAirIsTheOneItCame() {
        // A tunnel two high along x, flooded from 0 to 9, dry before that, with rock all around.
        java.util.function.Predicate<net.minecraft.core.BlockPos> open = p -> p.getZ()==0 && (p.getY()==0 || p.getY()==1) && p.getX()>=-3 && p.getX()<=9;
        var way = Breath.way(new net.minecraft.core.BlockPos(7,0,0),open,p -> open.test(p) && p.getX()<0);
        assertEquals(new net.minecraft.core.BlockPos(-1,0,0),way.get(way.size()-1));
        assertEquals(9,way.size());
        assertNull(Breath.way(new net.minecraft.core.BlockPos(7,0,0),open,p -> false));
    }

    /** Baritone stayed in the lake below a bank of one block, and every way on failed there. */
    @Test public void aBankOfOneBlockIsAWayOut() {
        // Water from x 0 to 9 up to y 2. Ground up to y 2 in the west, up to y 4 in the east.
        java.util.function.Predicate<net.minecraft.core.BlockPos> land = p -> p.getY()<0 || p.getX()<0 && p.getY()<=2 || p.getX()>9 && p.getY()<=4;
        java.util.function.Predicate<net.minecraft.core.BlockPos> wet = p -> p.getX()>=0 && p.getX()<=9 && p.getY()>=0 && p.getY()<=2;
        var open = land.negate();
        var way = Breath.shore(new net.minecraft.core.BlockPos(5,0,0),new net.minecraft.core.BlockPos(30,0,0),true,p -> open.test(p) && Math.abs(p.getZ())<3 && p.getX()>-20,wet,land);
        assertEquals(new net.minecraft.core.BlockPos(-1,3,0),way.get(way.size()-1));  // The east is closer to the goal, but two blocks too high.
        assertEquals(10,way.size());
    }
}
