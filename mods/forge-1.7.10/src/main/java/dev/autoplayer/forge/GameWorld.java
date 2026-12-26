/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.World;
import gregtech.api.interfaces.IOreMaterial;
import gregtech.api.util.OptionalBoolean;
import gregtech.common.ores.OreInfo;
import gregtech.common.ores.OreManager;
import net.minecraft.block.Block;
import net.minecraft.block.BlockButton;
import net.minecraft.block.BlockCrops;
import net.minecraft.block.BlockDoor;
import net.minecraft.block.BlockFalling;
import net.minecraft.block.BlockFenceGate;
import net.minecraft.block.BlockSapling;
import net.minecraft.block.BlockTrapDoor;
import net.minecraft.block.material.Material;
import net.minecraft.client.Minecraft;
import net.minecraft.init.Blocks;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.world.chunk.EmptyChunk;
import net.minecraftforge.common.IPlantable;
import net.minecraftforge.common.util.ForgeDirection;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** The client's own world. Nothing here loads a chunk. */
final class GameWorld implements World {
    /** Safe to dig anywhere. Wood, bricks and machines are not in here, so the base stays whole. */
    private static final Set<String> NATURAL = new HashSet<>(Arrays.asList("minecraft:stone","minecraft:cobblestone","minecraft:mossy_cobblestone","minecraft:dirt",
            "minecraft:grass","minecraft:mycelium","minecraft:sand","minecraft:gravel","minecraft:sandstone","minecraft:clay","minecraft:hardened_clay","minecraft:stained_hardened_clay",
            "minecraft:snow","minecraft:snow_layer","minecraft:netherrack","minecraft:soul_sand","minecraft:end_stone","minecraft:leaves","minecraft:leaves2","minecraft:tallgrass",
            "gregtech:gt.blockstones","gregtech:gt.blockgranites"));
    final net.minecraft.world.World world;
    private final Map<String,Boolean> ores = new HashMap<>();
    /** Best speed for a block with the tools in the bag. Read again when the bag changes. */
    private final Map<String,Double> speeds = new HashMap<>();

    GameWorld(net.minecraft.world.World world) { this.world = world; }
    void forget() { speeds.clear(); }

    private Block block(int x,int y,int z) { return world.getBlock(x,y,z); }
    /** chunkExists is always true on a client, so look at the chunk itself. */
    @Override public boolean loaded(int x,int y,int z) { return !(world.getChunkFromBlockCoords(x,z) instanceof EmptyChunk); }
    @Override public boolean solid(int x,int y,int z) { return height(x,y,z)>0; }
    @Override public double height(int x,int y,int z) {
        Block b = block(x,y,z);
        if (b.isAir(world,x,y,z) || b.getMaterial().isLiquid()) return 0;
        if (b.isOpaqueCube()) return 1;
        // Stairs, fences and pipes have several boxes. Some change with their neighbours.
        List<AxisAlignedBB> boxes = new ArrayList<>();
        b.addCollisionBoxesToList(world,x,y,z,AxisAlignedBB.getBoundingBox(x,y,z,x+1,y+2,z+1),boxes,Minecraft.getMinecraft().thePlayer);
        double top = 0;
        for (AxisAlignedBB box : boxes) top = Math.max(top,box.maxY-y);
        return top;
    }
    @Override public boolean liquid(int x,int y,int z) { return block(x,y,z).getMaterial().isLiquid(); }
    @Override public boolean climbable(int x,int y,int z) { return block(x,y,z).isLadder(world,x,y,z,Minecraft.getMinecraft().thePlayer); }
    @Override public int wall(int x,int y,int z) {
        if (block(x,y,z)!=Blocks.ladder) return -1;
        switch (world.getBlockMetadata(x,y,z)) {
            case 2: return SOUTH;
            case 3: return NORTH;
            case 4: return EAST;
            case 5: return WEST;
            default: return -1;
        }
    }
    @Override public boolean hazard(int x,int y,int z) {
        Material m = block(x,y,z).getMaterial();
        if (m==Material.lava || m==Material.fire || m==Material.cactus) return true;
        // Oil and other liquids of the pack may burn or poison. Only plain water is for swimming.
        return m.isLiquid() && block(x,y,z)!=Blocks.water && block(x,y,z)!=Blocks.flowing_water || block(x,y,z)==Blocks.web;
    }
    private boolean ore(Block b,int meta) {
        return ores.computeIfAbsent(Names.of(b,meta),k -> OreManager.isOre(b,meta)==OptionalBoolean.TRUE);
    }
    @Override public boolean breakable(int x,int y,int z) {
        Block b = block(x,y,z);
        int meta = world.getBlockMetadata(x,y,z);
        if (b.getBlockHardness(world,x,y,z)<0) return false;
        if (ore(b,meta)) return true;
        return world.getTileEntity(x,y,z)==null && (NATURAL.contains(String.valueOf(Block.blockRegistry.getNameForObject(b))) || b.isLeaves(world,x,y,z));
    }
    @Override public boolean plant(int x,int y,int z) {
        Block b = block(x,y,z);
        return b.isLeaves(world,x,y,z) || b.isWood(world,x,y,z) || b.getMaterial()==Material.plants || b.getMaterial()==Material.vine;
    }
    @Override public boolean falls(int x,int y,int z) { return block(x,y,z) instanceof BlockFalling; }
    @Override public double effort(int x,int y,int z) {
        Block b = block(x,y,z);
        int meta = world.getBlockMetadata(x,y,z);
        double hard = b.getBlockHardness(world,x,y,z);
        double rate = speeds.computeIfAbsent(Names.of(b,meta),k -> {
            double best = .01;  // Bare hands without a drop: 100 ticks for hardness 1.
            for (ItemStack tool : Minecraft.getMinecraft().thePlayer.inventory.mainInventory) best = Math.max(best,GameBody.rate(tool,b,meta));
            return best;
        });
        return Math.min(400,Math.ceil(hard/rate));
    }
    @Override public String name(int x,int y,int z) { Block b = block(x,y,z); return Names.of(b,b.damageDropped(world.getBlockMetadata(x,y,z))); }
    @Override public boolean log(int x,int y,int z) { return block(x,y,z).isWood(world,x,y,z); }
    @Override public boolean sapling(int x,int y,int z) { return block(x,y,z) instanceof BlockSapling; }
    @Override public boolean soil(int x,int y,int z) { return block(x,y,z).canSustainPlant(world,x,y,z,ForgeDirection.UP,(IPlantable) Blocks.sapling); }
    @Override public boolean sky(int x,int y,int z) { return world.canBlockSeeTheSky(x,y,z); }
    @Override public boolean machine(int x,int y,int z) {
        Block b = block(x,y,z);
        if (b==Blocks.crafting_table || b==Blocks.anvil || b==Blocks.lever || b instanceof BlockButton || b instanceof BlockDoor || b instanceof BlockTrapDoor || b instanceof BlockFenceGate) return true;
        return world.getTileEntity(x,y,z)!=null && !ore(b,world.getBlockMetadata(x,y,z)) && !sticks(world.getTileEntity(x,y,z)) && !grave(x,y,z);
    }
    @Override public boolean grave(int x,int y,int z) { return "OpenBlocks:grave".equals(Block.blockRegistry.getNameForObject(block(x,y,z))); }
    private static boolean sticks(TileEntity te) { return te!=null && te.getClass().getSimpleName().equals("TileEntityCropSticks"); }
    private static boolean asks(TileEntity te,String method) {
        try { return Boolean.TRUE.equals(te.getClass().getMethod(method).invoke(te)); }
        catch (ReflectiveOperationException other) { return false; }
    }
    /** Weeds and crossed sticks count as taken. A sapling would not go in. */
    @Override public int sticks(int x,int y,int z) {
        TileEntity te = world.getTileEntity(x,y,z);
        return !sticks(te) ? 0 : asks(te,"hasCrop") || asks(te,"hasWeed") || asks(te,"isCrossCrop") ? 2 : 1;
    }
    @Override public int crop(int x,int y,int z) {
        Block b = block(x,y,z);
        if (b instanceof BlockCrops) return world.getBlockMetadata(x,y,z)>=7 ? 2 : 1;
        if (b==Blocks.nether_wart) return world.getBlockMetadata(x,y,z)>=3 ? 2 : 1;
        TileEntity te = world.getTileEntity(x,y,z);
        return !sticks(te) ? 0 : asks(te,"hasCrop") && asks(te,"isMature") ? 2 : 1;
    }
    /** Crop sticks of CropsNH keep their plant. Others are dug out and sown again. */
    @Override public String seed(int x,int y,int z) {
        if (sticks(world.getTileEntity(x,y,z))) return null;
        return Names.of(new ItemStack(block(x,y,z).getItem(world,x,y,z)));
    }
    @Override public int layers() { return world.getHeight(); }

    @Override public Kind kind(String id) {
        Block wanted = Block.getBlockFromName(Names.plain(id));
        Names.check(wanted!=null && wanted!=Blocks.air,"Unknown block ID");
        int meta = Names.damage(id);
        Object material = null;
        boolean small = false;
        if (meta>=0) try (OreInfo<IOreMaterial> info = OreManager.getOreInfo(wanted,meta)) {
            if (info!=null) { material = info.material; small = info.isSmall; }
        }
        final Object mineral = material;
        final boolean tiny = small;
        final Map<Long,Boolean> known = new HashMap<>();
        return new Kind() {
            @Override public boolean at(int x,int y,int z) {
                Block b = block(x,y,z);
                if (b==Blocks.air || b==Blocks.stone) return b==wanted;
                int m = world.getBlockMetadata(x,y,z);
                if (mineral==null) return b==wanted && (meta<0 || m==meta);
                return known.computeIfAbsent((long) Block.getIdFromBlock(b)<<32 | m,k -> {
                    try (OreInfo<IOreMaterial> info = OreManager.getOreInfo(b,m)) {
                        return info!=null && info.material==mineral && info.isSmall==tiny;
                    }
                });
            }
            @Override public boolean ore() { return mineral!=null; }
        };
    }
}
