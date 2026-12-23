package dev.autoplayer;

import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.*;
import net.minecraft.world.item.*;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.*;
import static dev.autoplayer.Workshop.*;

/** What the player's own client has loaded. Client only, so a server never touches this class. */
final class Survey {
    private static final Set<String> SURFACE = Set.of("minecraft:clay","minecraft:sand","minecraft:gravel",
            "minecraft:oak_log","minecraft:sugar_cane","gtceu:rubber_log",
            "gtceu:oil","gtceu:oil_light","gtceu:oil_medium","gtceu:oil_heavy");

    /** Read section palettes from loaded client chunks only. No exact ore locations or extra chunk loads. */
    static Map<String,Object> read(ClientLevel world, BlockPos origin) {
        Map<String,Integer> distances = new TreeMap<>();
        Map<String,Integer> amounts = new TreeMap<>();
        Map<String,Double> costs = new HashMap<>();
        Map<String,Integer> tools = new TreeMap<>();
        Map<String,List<Integer>> spots = new TreeMap<>();
        var picks=List.of(Items.WOODEN_PICKAXE,Items.STONE_PICKAXE,Items.IRON_PICKAXE,Items.DIAMOND_PICKAXE);
        for (int dx=-6;dx<=6;dx++) for (int dz=-6;dz<=6;dz++) {
            var chunk=world.getChunkSource().getChunkNow((origin.getX()>>4)+dx,(origin.getZ()>>4)+dz);
            if (chunk==null) continue;
            var sections=chunk.getSections();
            for (int i=0;i<sections.length;i++) {
                if (sections[i].hasOnlyAir()) continue;
                int range=Math.max(Math.abs(dx),Math.abs(dz))+
                        Math.abs(world.getSectionYFromSectionIndex(i)-(origin.getY()>>4));
                // The middle of a 16 block cube. Close enough to aim a shaft, too coarse to find a block.
                var middle=List.of(chunk.getPos().getMiddleBlockX(),world.getSectionYFromSectionIndex(i)*16+8,
                        chunk.getPos().getMiddleBlockZ());
                var section=sections[i];
                section.getStates().getAll(state -> {
                    var key=ForgeRegistries.BLOCKS.getKey(state.getBlock());
                    if (key==null) return;
                    String id=key.toString();
                    if (!key.getPath().endsWith("_ore") && !SURFACE.contains(id)) return;
                    int[] found = {0};
                    // A palette can list a block that is long gone, and one ore is not a vein.
                    section.getStates().count((other,n) -> { if (other.is(state.getBlock())) found[0]+=n; });
                    if (found[0]==0) return;
                    // Seconds per ore for a trip. A rich vein further away beats scattered blocks nearby.
                    // Baritone never breaks a block that touches water, so clay on a lake bed is out of reach.
                    if (SURFACE.contains(id) && state.getFluidState().isEmpty()) {
                        found[0]=dry(section,state.getBlock());
                        if (found[0]==0) return;
                    }
                    double cost = (40+12*range)/(double) Math.min(64,found[0]);
                    if (cost<costs.getOrDefault(id,Double.MAX_VALUE)) {
                        costs.put(id,cost);
                        distances.put(id,range);
                        amounts.put(id,found[0]);
                        spots.put(id,middle);
                    }
                    if (tools.containsKey(id)) return;
                    if (SURFACE.contains(id)) {
                        tools.put(id,0);
                        return;
                    }
                    int tier=0;
                    while (tier<picks.size() && !new ItemStack(picks.get(tier)).isCorrectToolForDrops(state)) tier++;
                    tools.put(id,tier+1);
                });
            }
        }
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("ores",distances);
        result.put("tiers",tools);
        result.put("spots",spots);
        result.put("amounts",amounts);
        var shore = shore(world,origin);
        if (shore!=null) result.put("water",xyz(shore));
        var lava = Portal.pool(world,origin);
        if (lava!=null) result.put("lava",lava);
        var river = river(world,origin);
        if (river!=null) result.put("river",river);
        var site = site(world,origin);
        if (site!=null) result.put("site",site);
        var quad = quad(world,origin);
        if (quad!=null) result.put("quad",quad);
        return result;
    }

    /** Blocks without water on top or beside them. Neighbours in the next section are unknown and count as dry. */
    private static int dry(net.minecraft.world.level.chunk.LevelChunkSection section,net.minecraft.world.level.block.Block block) {
        int open=0;
        for (int x=0;x<16;x++) for (int z=0;z<16;z++) next: for (int y=0;y<16;y++) {
            if (!section.getBlockState(x,y,z).is(block)) continue;
            for (var side : Direction.values()) {
                int a=x+side.getStepX(), b=y+side.getStepY(), c=z+side.getStepZ();
                if (side==Direction.DOWN || a<0 || a>15 || b>15 || c<0 || c>15) continue;
                if (!section.getFluidState(a,b,c).isEmpty()) continue next;
            }
            open++;
        }
        return open;
    }

    /** Clay on the bed of shallow open water. Baritone cannot dig it, but the scoop can. */
    private static Map<String,Object> river(ClientLevel world,BlockPos origin) {
        Map<String,Object> best = null;
        double least = Double.MAX_VALUE;
        for (int dx=-6;dx<=6;dx++) for (int dz=-6;dz<=6;dz++) {
            var chunk=world.getChunkSource().getChunkNow((origin.getX()>>4)+dx,(origin.getZ()>>4)+dz);
            if (chunk==null) continue;
            int found = 0;
            BlockPos first = null;
            for (int x=0;x<16;x++) for (int z=0;z<16;z++) {
                int top = chunk.getHeight(Heightmap.Types.WORLD_SURFACE,x,z);
                var cell = new BlockPos(chunk.getPos().getBlockX(x),top,chunk.getPos().getBlockZ(z));
                if (!chunk.getFluidState(cell).isSource() || !chunk.getFluidState(cell).is(net.minecraft.tags.FluidTags.WATER)) continue;
                int depth = 0;
                while (depth<8 && !chunk.getFluidState(cell).isEmpty()) {
                    cell = cell.below();
                    depth++;
                }
                if (depth>6 || !chunk.getBlockState(cell).is(Blocks.CLAY)) continue;
                found++;
                if (first==null) first = cell;
            }
            double cost = (40+12*Math.max(Math.abs(dx),Math.abs(dz)))/(double) Math.min(32,Math.max(1,found));
            if (found<4 || cost>=least) continue;
            least = cost;
            best = Map.of("pos",xyz(first),"amount",found);
        }
        return best;
    }

    private static boolean standable(Level world,BlockPos pos) {
        return ground(world,pos) && clear(world,pos) && clear(world,pos.above());
    }

    /** Nearest dry standing block beside water that is open to the sky. */
    private static BlockPos shore(Level world,BlockPos origin) {
        BlockPos best = null;
        for (int dx=-64;dx<=64;dx++) for (int dz=-64;dz<=64;dz++) {
            int x=origin.getX()+dx, z=origin.getZ()+dz;
            if (!world.hasChunk(x>>4,z>>4)) continue;
            // Level reports the first free height above the surface.
            var water = new BlockPos(x,world.getHeight(Heightmap.Types.WORLD_SURFACE,x,z)-1,z);
            if (!world.getBlockState(water).is(Blocks.WATER) || !world.getFluidState(water).isSource()) continue;
            for (var side : Direction.Plane.HORIZONTAL) {
                var stand = water.relative(side).above();
                if (world.hasChunkAt(stand) && standable(world,stand) &&
                        (best==null || stand.distSqr(origin)<best.distSqr(origin))) best = stand;
            }
        }
        return best;
    }

    /** Flat space for a 3 by 3 by 4 multiblock, with two standing blocks in front of it. */
    private static Map<String,Object> site(Level world,BlockPos origin) {
        for (var cursor : BlockPos.withinManhattan(origin,20,4,20)) {
            var stand = cursor.immutable();
            if (!world.hasChunkAt(stand) || !standable(world,stand)) continue;
            for (var facing : Direction.Plane.HORIZONTAL) {
                var back = stand.relative(facing.getOpposite());
                if (standable(world,back) && room(world,stand,facing))
                    return Map.of("stand",xyz(stand),"back",xyz(back),"facing",facing.getName());
            }
        }
        return null;
    }

    /** Flat space for four blast furnaces that share walls: 5 by 5, with standing blocks in front of and behind both pairs. */
    private static Map<String,Object> quad(Level world,BlockPos origin) {
        for (var cursor : BlockPos.withinManhattan(origin,16,3,16)) {
            var stand = cursor.immutable();
            if (!world.hasChunkAt(stand) || !standable(world,stand)) continue;
            for (var facing : Direction.Plane.HORIZONTAL)
                if (quad(world,stand,facing))
                    return Map.of("stand",xyz(stand),"back",xyz(stand.relative(facing.getOpposite())),"facing",facing.getName());
        }
        return null;
    }

    private static boolean quad(Level world,BlockPos stand,Direction facing) {
        for (int depth=-1;depth<=7;depth++) for (int lat=-1;lat<=3;lat++) {
            var base = stand.relative(facing,depth).relative(facing.getClockWise(),lat);
            if (!world.hasChunkAt(base)) return false;
            if (depth<1 || depth>5) {
                if (lat>=0 && lat<=2 && !standable(world,base)) return false;
                continue;
            }
            if (!ground(world,base)) return false;
            for (int y=0;y<4;y++) {
                boolean hollow = depth%2==0 && lat%2==0 && y>0;
                if (hollow ? !world.getBlockState(base.above(y)).isAir() : !clear(world,base.above(y))) return false;
            }
        }
        return true;
    }

    /** Only scan a larger factory floor on request. Include walkways on the sides and a free exhaust. */
    static Map<String,Object> yard(ClientLevel world,BlockPos origin) {
        for (var cursor : BlockPos.withinManhattan(origin,16,3,16)) {
            var stand=cursor.immutable();
            if (!world.hasChunkAt(stand) || !standable(world,stand)) continue;
            directions: for (var facing : Direction.Plane.HORIZONTAL) {
                for (int depth=0;depth<=5;depth++) for (int lat=-3;lat<=3;lat++) {
                    var base=stand.relative(facing,depth).relative(facing.getClockWise(),lat);
                    if (!world.hasChunkAt(base) || !standable(world,base)) continue directions;
                    if (depth>=1 && depth<=3 && Math.abs(lat)<=1)
                        for (int y=0;y<5;y++) if (!world.getBlockState(base.above(y)).isAir()) continue directions;
                }
                return Map.of("stand",xyz(stand),"facing",facing.getName());
            }
        }
        return Map.of();
    }

    private static boolean room(Level world,BlockPos stand,Direction facing) {
        for (int depth=1;depth<=3;depth++) for (int lat=-1;lat<=1;lat++) {
            var base = stand.relative(facing,depth).relative(facing.getClockWise(),lat);
            if (!world.hasChunkAt(base) || !ground(world,base)) return false;
            for (int y=0;y<4;y++) {
                var pos = base.above(y);
                boolean hollow = depth==2 && lat==0 && y>0;
                if (hollow ? !world.getBlockState(pos).isAir() : !clear(world,pos)) return false;
            }
        }
        return true;
    }
}
