package dev.autoplayer;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Where trees can grow, and what stands there already. Reads loaded chunks only. */
final class Grove {
    static final int RADIUS = 12, FAR = 40, SPACE = 4, HEAD = 8;

    static Map<String,Object> look(Level world,BlockPos middle,int count) {
        Map<String,Integer> logs = new TreeMap<>(), saplings = new TreeMap<>();
        var taken = new ArrayList<BlockPos>();
        for (var pos : BlockPos.betweenClosed(middle.offset(-RADIUS,-8,-RADIUS),middle.offset(RADIUS,16,RADIUS))) {
            if (!world.hasChunkAt(pos)) continue;
            var state = world.getBlockState(pos);
            boolean log = state.is(BlockTags.LOGS), young = state.is(BlockTags.SAPLINGS);
            if (!log && !young) continue;
            (log ? logs : saplings).merge(String.valueOf(ForgeRegistries.BLOCKS.getKey(state.getBlock())),1,Integer::sum);
            if (young || !world.getBlockState(pos.below()).is(BlockTags.LOGS)) taken.add(pos.immutable());
        }
        var spots = new ArrayList<BlockPos>();
        for (int dx=-FAR;dx<=FAR;dx++) for (int dz=-FAR;dz<=FAR;dz++) {
            int x = middle.getX()+dx, z = middle.getZ()+dz;
            if (!world.hasChunk(x>>4,z>>4)) continue;
            var pos = new BlockPos(x,world.getHeight(Heightmap.Types.WORLD_SURFACE,x,z),z);
            // Clients get no other height map. This one counts grass and flowers.
            for (int i=0;i<2 && Workshop.clear(world,pos.below());i++) pos = pos.below();
            if (Math.abs(pos.getY()-middle.getY())<=8 && free(world,pos)) spots.add(pos);
        }
        var near = Comparator.comparingDouble((BlockPos p) -> flat(p,middle));
        spots.sort(near);
        var here = group(world,spots.stream().filter(p -> flat(p,middle)<=RADIUS*RADIUS).toList(),taken,count);
        // A full patch for a new farm, so the nearest one that has room for all.
        List<BlockPos> best = List.of();
        for (int i=0;i<spots.size() && best.size()<count;i+=5) {
            var first = spots.get(i);
            var found = group(world,spots.stream().filter(p -> flat(p,first)<=RADIUS*RADIUS)
                    .sorted(Comparator.comparingDouble(p -> flat(p,first))).toList(),List.of(),count);
            if (found.size()>best.size()) best = found;
        }
        return Map.of("logs",logs,"saplings",saplings,"taken",taken.stream().map(Workshop::xyz).toList(),"spots",rows(world,here),"site",rows(world,best));
    }
    private static double flat(BlockPos a,BlockPos b) {
        double x = a.getX()-b.getX(), z = a.getZ()-b.getZ();
        return x*x+z*z;
    }
    private static List<BlockPos> group(Level world,List<BlockPos> spots,List<BlockPos> taken,int count) {
        var picked = new ArrayList<BlockPos>();
        for (var p : spots) {
            if (picked.size()>=count) break;
            if (taken.stream().anyMatch(q -> flat(p,q)<SPACE*SPACE) || picked.stream().anyMatch(q -> flat(p,q)<SPACE*SPACE)
                    || stand(world,p)==null || occupied(world,p)) continue;
            picked.add(p);
        }
        return picked;
    }
    private static List<Object> rows(Level world,List<BlockPos> spots) {
        var rows = new ArrayList<Object>();
        for (var p : spots) rows.add(Map.of("pos",Workshop.xyz(p),"stand",Workshop.xyz(stand(world,p))));
        return rows;
    }
    /** Soil under the open sky with room for a trunk. */
    private static boolean free(Level world,BlockPos pos) {
        if (!world.getBlockState(pos.below()).is(BlockTags.DIRT) || !world.canSeeSky(pos)) return false;
        for (int up=0;up<HEAD;up++) if (!Workshop.clear(world,pos.above(up))) return false;
        return true;
    }
    /** Trees must not grow into machines, and the bot must not walk among them to get to work. */
    private static boolean occupied(Level world,BlockPos pos) {
        for (var p : BlockPos.betweenClosed(pos.offset(-5,-3,-5),pos.offset(5,5,5)))
            if (world.getBlockState(p).hasBlockEntity()) return true;
        return false;
    }
    private static BlockPos stand(Level world,BlockPos pos) {
        for (var side : Direction.Plane.HORIZONTAL) {
            var next = pos.relative(side);
            if (Workshop.ground(world,next) && Workshop.clear(world,next) && Workshop.clear(world,next.above())) return next;
        }
        return null;
    }
}
