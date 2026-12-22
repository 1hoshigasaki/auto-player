package dev.autoplayer;

import baritone.api.schematic.AbstractSchematic;
import net.minecraft.core.BlockPos;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.BushBlock;
import net.minecraft.world.level.block.SugarCaneBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.*;

/** A square floor of any plain rock with clear air above it. Client only. */
final class Floor extends AbstractSchematic {
    static final int LEAST = 5, MOST = 24, HEADROOM = Terrain.HEADROOM, RANGE = 40;
    /** What may be laid. Nothing that falls, burns or is worth keeping. */
    static final List<Block> FILL = List.of(Blocks.COBBLESTONE,Blocks.COBBLED_DEEPSLATE,Blocks.ANDESITE,Blocks.DIORITE,
            Blocks.GRANITE,Blocks.TUFF,Blocks.STONE,Blocks.DEEPSLATE,Blocks.DIRT);
    static List<Item> items() { return FILL.stream().map(Block::asItem).filter(i -> i instanceof BlockItem).toList(); }

    Floor(int size) { super(size,1+HEADROOM,size); }

    @Override
    public BlockState desiredState(int x,int y,int z,BlockState now,List<BlockState> held) {
        if (y>0) return now.isAir() ? now : Blocks.AIR.defaultBlockState();
        if (laid(now)) return now;
        // Take whatever rock is in the bag.
        for (var state : held) if (state!=null && FILL.contains(state.getBlock())) return state;
        return Blocks.COBBLESTONE.defaultBlockState();
    }
    /** Any firm natural ground will do. Digging it out to lay stone can let water in, and Baritone cannot build in water. */
    private static boolean laid(BlockState state) { return FILL.contains(state.getBlock()) || ground(state); }

    /** Plants and trees may go. Anything somebody built may not. */
    private static boolean wild(BlockState state) { return loose(state) || ground(state); }
    private static boolean loose(BlockState state) {
        return state.isAir() || state.getFluidState().isEmpty() && (state.canBeReplaced() || state.is(BlockTags.LEAVES)
                || state.is(BlockTags.LOGS) || state.is(BlockTags.FLOWERS) || state.getBlock() instanceof BushBlock
                || state.getBlock() instanceof SugarCaneBlock || path(state).endsWith("_indicator"));  // GregTech surface rocks.
    }
    private static boolean ground(BlockState state) { return Pilot.natural().contains(state.getBlock()); }
    private static String path(BlockState state) {
        var key=ForgeRegistries.BLOCKS.getKey(state.getBlock());
        return key==null ? "" : key.getPath();
    }

    /** How much is still to do, or a refusal when something other than nature is in the way. */
    static Map<String,Object> gaps(Level world,BlockPos corner,int size) {
        check(size);
        int missing=0, above=0;
        for (int x=0;x<size;x++) for (int z=0;z<size;z++) for (int y=0;y<=HEADROOM;y++) {
            var pos=corner.offset(x,y,z);
            if (!world.hasChunkAt(pos)) throw new IllegalArgumentException("The platform area is not loaded");
            var state=world.getBlockState(pos);
            if (y==0 ? laid(state) : state.isAir()) continue;
            if (y==0) missing++;
            else above++;
        }
        return Map.of("missing",missing,"above",above);
    }
    static void verify(Level world,BlockPos corner,int size) {
        check(size);
        for (int x=0;x<size;x++) for (int z=0;z<size;z++) for (int y=0;y<=HEADROOM;y++) {
            var pos=corner.offset(x,y,z);
            if (!world.hasChunkAt(pos)) throw new IllegalArgumentException("The platform area is not loaded");
            var state=world.getBlockState(pos);
            if (state.hasBlockEntity() || !wild(state) && !(y==0 && laid(state)))
                throw new IllegalArgumentException("Something is built at "+pos.toShortString());
        }
    }
    private static void check(int size) {
        if (size<LEAST || size>MOST) throw new IllegalArgumentException("Platform size must be "+LEAST+" to "+MOST);
    }

    /**
     * The best spot near the player for a floor just above the ground, with somewhere to step up. It may span dips and ponds.
     */
    static Map<String,Object> plot(Level world,BlockPos origin,int size) {
        check(size);
        int span=2*RANGE+size;
        var tops=new int[span][span];
        var wet=new boolean[span][span];
        for (int i=0;i<span;i++) for (int j=0;j<span;j++) {
            int x=origin.getX()-RANGE+i, z=origin.getZ()-RANGE+j;
            tops[i][j]=top(world,x,z);
            wet[i][j]=tops[i][j]!=Terrain.NONE && !world.getFluidState(new BlockPos(x,tops[i][j]+1,z)).isEmpty();
        }
        Site best=null;
        double least=Double.MAX_VALUE;
        for (int i=0;i+size<=span;i++) for (int j=0;j+size<=span;j++) {
            var level=Terrain.level(tops,wet,i,j,size);
            if (level==null || Math.abs(level.y()-origin.getY())>12) continue;
            double score=level.cost()+2*Math.hypot(i+size/2.0-RANGE,j+size/2.0-RANGE);
            if (score>=least) continue;
            if (floods(world,new BlockPos(origin.getX()-RANGE+i,level.y(),origin.getZ()-RANGE+j),size)) continue;
            least=score;
            best=new Site(i,j,level);
        }
        if (best==null) return Map.of();
        return Map.of("corner",List.of(origin.getX()-RANGE+best.i(),best.level().y(),origin.getZ()-RANGE+best.j()),
                "place",best.level().place(),"dig",best.level().dig(),"size",size);
    }
    private record Site(int i,int j,Terrain.Levelling level) {}
    /** True when water beside the square would run onto the floor. */
    private static boolean floods(Level world,BlockPos corner,int size) {
        for (int a=-1;a<=size;a++) for (int y=1;y<=HEADROOM;y++)
            for (var side : new BlockPos[]{corner.offset(a,y,-1),corner.offset(a,y,size),corner.offset(-1,y,a),corner.offset(size,y,a)})
                if (!world.getFluidState(side).isEmpty()) return true;
        return false;
    }

    /** Height of natural ground under any tree. For water, one below its surface. NONE for buildings and columns that are not loaded. */
    private static int top(Level world,int x,int z) {
        if (!world.hasChunk(x>>4,z>>4)) return Terrain.NONE;
        var pos=new BlockPos.MutableBlockPos(x,world.getHeight(Heightmap.Types.MOTION_BLOCKING,x,z)-1,z);
        for (int i=0;i<32;i++) {
            var state=world.getBlockState(pos);
            if (state.getFluidState().is(FluidTags.WATER)) return pos.getY()-1;
            if (!state.getFluidState().isEmpty()) return Terrain.NONE;
            if (!loose(state)) return ground(state) ? pos.getY() : Terrain.NONE;
            pos.move(0,-1,0);
        }
        return Terrain.NONE;
    }
}
