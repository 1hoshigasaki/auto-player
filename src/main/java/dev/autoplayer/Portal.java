package dev.autoplayer;

import net.minecraft.commands.arguments.EntityAnchorArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.Workshop.*;

/** Everything for a way to the Nether, through normal item use: lava in buckets, obsidian from it, and a lit frame. */
final class Portal {
    static final int WIDE = 4, HIGH = 5;

    static Map<String,Object> run(ServerPlayer p,Command c) {
        var pos = new BlockPos(c.x(),c.y(),c.z());
        return switch (c.action()) {
            case "lava" -> lava(p);
            case "cast" -> cast(p,pos);
            default -> ignite(p,pos);
        };
    }

    /** Fill one held bucket from still lava in sight. */
    private static Map<String,Object> lava(ServerPlayer p) {
        find(p,Items.BUCKET);
        var source = source(p,Blocks.LAVA);
        int before = p.getInventory().countItem(Items.LAVA_BUCKET);
        use(p,Items.BUCKET,source.getCenter());
        check(p.getInventory().countItem(Items.LAVA_BUCKET)==before+1,"Bucket did not fill");
        return Map.of("filled","minecraft:lava_bucket","pos",xyz(source));
    }
    private static BlockPos source(ServerPlayer p,Block fluid) {
        var level = p.serverLevel();
        return BlockPos.withinManhattanStream(p.blockPosition(),4,3,4).map(BlockPos::immutable)
                .filter(q -> level.hasChunkAt(q) && level.getBlockState(q).is(fluid) && level.getFluidState(q).isSource()
                        && p.canReach(q,0) && level.clip(new ClipContext(p.getEyePosition(),q.getCenter(),ClipContext.Block.OUTLINE,
                                ClipContext.Fluid.SOURCE_ONLY,p)).getBlockPos().equals(q))
                .findFirst().orElseThrow(() -> new IllegalArgumentException("No visible lava or water source within reach"));
    }
    private static void use(ServerPlayer p,Item item,Vec3 at) {
        equip(p,item);
        p.lookAt(EntityAnchorArgument.Anchor.EYES,at);
        p.gameMode.useItem(p,p.serverLevel(),p.getMainHandItem(),InteractionHand.MAIN_HAND);
    }

    /** Water beside the spot, lava on it, and the water back in the bucket. All in one tick, so nothing flows. */
    private static Map<String,Object> cast(ServerPlayer p,BlockPos pos) {
        var level = p.serverLevel();
        find(p,Items.WATER_BUCKET);
        find(p,Items.LAVA_BUCKET);
        check(open(p,pos),"No open ground in sight for the lava");
        var wet = Direction.Plane.HORIZONTAL.stream().map(pos::relative).filter(q -> open(p,q)
                        && new AABB(pos).clip(p.getEyePosition(),surface(q)).isEmpty()).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("No open ground beside it for the water that stays in sight"));
        use(p,Items.WATER_BUCKET,floor(wet));
        check(level.getBlockState(wet).is(Blocks.WATER),"Water did not go where it should");
        try {
            use(p,Items.LAVA_BUCKET,floor(pos));
            check(level.getBlockState(pos).is(Blocks.OBSIDIAN),"The lava did not turn into obsidian");
        } finally { use(p,Items.BUCKET,surface(wet)); }
        check(!level.getBlockState(wet).is(Blocks.WATER),"The water is still there");
        return Map.of("cast","minecraft:obsidian","pos",xyz(pos));
    }
    /** Just under the top of still water. The new block beside it must not hide this. */
    private static Vec3 surface(BlockPos pos) { return Vec3.atBottomCenterOf(pos).add(0,.8,0); }
    /** Just inside the block below, so that the look ends on its top face. */
    private static Vec3 floor(BlockPos pos) { return Vec3.atBottomCenterOf(pos).add(0,-.01,0); }
    private static boolean open(ServerPlayer p,BlockPos pos) {
        var level = p.serverLevel();
        if (!level.hasChunkAt(pos) || !level.mayInteract(p,pos) || !level.getBlockState(pos).isAir() || !ground(level,pos)
                || !p.canReach(pos.below(),0) || p.getBoundingBox().intersects(new AABB(pos))) return false;
        var hit = level.clip(new ClipContext(p.getEyePosition(),floor(pos),ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,p));
        return hit.getType()==HitResult.Type.BLOCK && hit.getBlockPos().equals(pos.below()) && hit.getDirection()==Direction.UP;
    }

    private static Map<String,Object> ignite(ServerPlayer p,BlockPos pos) {
        var level = p.serverLevel();
        if (level.getBlockState(pos).is(Blocks.NETHER_PORTAL)) return Map.of("lit",true,"pos",xyz(pos));
        check(level.getBlockState(pos.below()).is(Blocks.OBSIDIAN) && level.getBlockState(pos).isAir(),"Only inside an obsidian frame");
        check(reachable(p,pos.below()),"The frame must be visible and within reach");
        equip(p,Items.FLINT_AND_STEEL);
        var top = Vec3.atBottomCenterOf(pos);
        p.lookAt(EntityAnchorArgument.Anchor.EYES,top);
        p.gameMode.useItemOn(p,level,p.getMainHandItem(),InteractionHand.MAIN_HAND,new BlockHitResult(top,Direction.UP,pos.below(),false));
        check(level.getBlockState(pos).is(Blocks.NETHER_PORTAL),"The frame did not light. Check that it is complete");
        return Map.of("lit",true,"pos",xyz(pos));
    }

    /** Client side. Flat open ground for a frame with two rows to work from in front. The corner is its lowest left block. */
    static Map<String,Object> spot(Level world,BlockPos origin) {
        for (var cursor : BlockPos.withinManhattan(origin,20,4,20)) {
            var stand = cursor.immutable();
            if (!world.hasChunkAt(stand)) continue;
            next: for (var facing : Direction.Plane.HORIZONTAL) {
                var right = facing.getClockWise();
                for (int depth=0;depth<=3;depth++) for (int lat=-1;lat<WIDE-1;lat++) {
                    var base = stand.relative(facing,depth).relative(right,lat);
                    if (!world.hasChunkAt(base) || !ground(world,base)) continue next;
                    for (int y=0;y<(depth==2 ? HIGH : 2);y++) if (!world.getBlockState(base.above(y)).isAir()) continue next;
                }
                return Map.of("stand",xyz(stand),"corner",xyz(stand.relative(facing,2).relative(right,-1)),"right",right.getName(),
                        "cast",xyz(stand.relative(facing,1)));
            }
        }
        throw new IllegalArgumentException("No flat open ground for a portal here");
    }

    /** Client side. The nearest place two steps from still lava on the surface, with a clear view of it. */
    static List<Integer> pool(Level world,BlockPos origin) {
        BlockPos best = null;
        for (int dx=-64;dx<=64;dx++) for (int dz=-64;dz<=64;dz++) {
            int x=origin.getX()+dx, z=origin.getZ()+dz;
            if (!world.hasChunk(x>>4,z>>4)) continue;
            var lava = new BlockPos(x,world.getHeight(Heightmap.Types.WORLD_SURFACE,x,z)-1,z);
            if (!world.getBlockState(lava).is(Blocks.LAVA) || !world.getFluidState(lava).isSource()) continue;
            for (var side : Direction.Plane.HORIZONTAL) {
                var edge = lava.relative(side).above();
                var stand = edge.relative(side);
                if (world.hasChunkAt(stand) && dry(world,edge) && dry(world,stand)
                        && (best==null || stand.distSqr(origin)<best.distSqr(origin))) best = stand;
            }
        }
        return best==null ? null : xyz(best);
    }
    private static boolean dry(Level world,BlockPos pos) {
        return ground(world,pos) && clear(world,pos) && clear(world,pos.above()) && world.getFluidState(pos.below()).isEmpty();
    }
}
