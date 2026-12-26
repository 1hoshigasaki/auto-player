package dev.autoplayer;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.FallingBlock;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.Workshop.check;

/**
 * Where a pump can stand above a pool inside the rock: a ladder shaft beside it, then a short dry tunnel over the pool.
 * The pool never rises above its own level, so nothing floods. Reads loaded client chunks only.
 */
final class Well {
    /** Tunnel cells before the pump, for the player and a drum, and behind it, for what powers it. */
    static final int BEFORE = 3, BEHIND = 2, GAP = 3;
    private static final int RANGE = 24;
    private record Pool(BlockPos top,int depth) {}

    static Map<String,Object> find(Level world,Block fluid,int x,int z) {
        var pools = new ArrayList<Pool>();
        int amount = 0;
        var cell = new BlockPos.MutableBlockPos();
        for (int dx=-RANGE;dx<=RANGE;dx++) for (int dz=-RANGE;dz<=RANGE;dz++) {
            if (!world.hasChunk((x+dx)>>4,(z+dz)>>4)) continue;
            BlockPos top = null;
            int depth = 0;
            for (int y=world.getHeight(net.minecraft.world.level.levelgen.Heightmap.Types.WORLD_SURFACE,x+dx,z+dz);y>=world.getMinBuildHeight();y--) {
                var state = world.getBlockState(cell.set(x+dx,y,z+dz));
                if (!state.is(fluid) || !state.getFluidState().isSource()) continue;
                amount++;
                if (top==null) top = cell.immutable();
                if (top.getY()-y==depth) depth++;
            }
            if (top!=null) pools.add(new Pool(top,depth));
        }
        check(!pools.isEmpty(),"No such pool in sight here");
        pools.sort(Comparator.comparingInt(Pool::depth).reversed());
        for (var pool : pools) for (var way : Direction.Plane.HORIZONTAL) {
            var pump = pool.top().above(GAP);
            if (!dry(world,pump,way)) continue;
            var bottom = pump.relative(way,-BEFORE);
            var top = Shaft.column(world,bottom,way);
            if (top!=null) return Map.of("top",Workshop.xyz(top),"bottom",Workshop.xyz(bottom),"pump",Workshop.xyz(pump),
                    "side",way.getName(),"depth",pool.depth(),"amount",amount);
        }
        throw new IllegalArgumentException("No dry way to that pool");
    }

    /** Solid rock all along, nothing wet beside it, and rock to dig out between the pump and the pool. */
    private static boolean dry(Level world,BlockPos pump,Direction way) {
        for (int i=-BEFORE;i<=BEHIND;i++) for (int h=0;h<2;h++) {
            var at = pump.relative(way,i).above(h);
            if (!sound(world,at)) return false;
            if (h==0 && !Shaft.solid(world,at.below())) return false;
            if (h==1 && world.getBlockState(at.above()).getBlock() instanceof FallingBlock) return false;
        }
        for (int h=1;h<GAP;h++) if (!Shaft.solid(world,pump.below(h))) return false;
        for (int h=1;h<GAP;h++) for (var side : Direction.Plane.HORIZONTAL)
            if (!world.getFluidState(pump.below(h).relative(side)).isEmpty()) return false;
        return true;
    }
    private static boolean sound(Level world,BlockPos at) {
        if (!world.hasChunkAt(at) || !Shaft.solid(world,at)) return false;
        for (var side : Direction.values()) if (!world.getFluidState(at.relative(side)).isEmpty()) return false;
        return true;
    }
}
