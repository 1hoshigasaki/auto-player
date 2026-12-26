/*
 * Never run in the game.
 * Most GregTech names were read at tag 5.09.54.279 (pack 2.9.3). docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import gregtech.api.interfaces.IOreMaterial;
import gregtech.common.ores.OreInfo;
import gregtech.common.ores.OreManager;
import net.minecraft.block.Block;
import net.minecraft.block.material.Material;
import net.minecraft.item.ItemStack;
import net.minecraft.world.World;
import net.minecraft.world.biome.BiomeGenBase;
import net.minecraft.world.chunk.Chunk;
import net.minecraft.world.chunk.EmptyChunk;
import net.minecraft.world.chunk.storage.ExtendedBlockStorage;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Which ores lie in the loaded chunks. Tells the middle of a cube of 16, never the place of a block. */
final class Survey {
    private static final int REACH = 4, FEW = 4, WIDE = 64;

    static Map<String,Object> read(World world,int px,int py,int pz) {
        Map<String,Object> ores = new TreeMap<>(), amounts = new TreeMap<>(), spots = new TreeMap<>(), names = new TreeMap<>(), tiers = new TreeMap<>();
        Map<String,Double> costs = new HashMap<>();
        Map<Long,String> known = new HashMap<>();
        for (int dx=-REACH;dx<=REACH;dx++) for (int dz=-REACH;dz<=REACH;dz++) {
            Chunk chunk = world.getChunkFromChunkCoords((px>>4)+dx,(pz>>4)+dz);
            if (chunk instanceof EmptyChunk) continue;
            for (ExtendedBlockStorage cube : chunk.getBlockStorageArray()) {
                if (cube==null || cube.isEmpty()) continue;
                Map<String,Integer> found = new HashMap<>();
                for (int i=0;i<4096;i++) {
                    Block b = cube.getBlockByExtId(i&15,i>>8,i>>4&15);
                    if (b.getMaterial()==net.minecraft.block.material.Material.air) continue;
                    int meta = cube.getExtBlockMetadata(i&15,i>>8,i>>4&15);
                    String id = known.computeIfAbsent((long) Block.getIdFromBlock(b)<<32 | meta,k -> {
                        // Small ores lie everywhere and are no vein.
                        try (OreInfo<IOreMaterial> info = OreManager.getOreInfo(b,meta)) { return info==null || info.isSmall ? "" : Names.of(b,meta); }
                    });
                    if (id.isEmpty()) continue;
                    found.merge(id,1,Integer::sum);
                    names.computeIfAbsent(id,k -> Names.shown(new ItemStack(b,1,meta)));
                    tiers.computeIfAbsent(id,k -> Math.max(0,b.getHarvestLevel(meta)));
                }
                int range = Math.max(Math.abs(dx),Math.abs(dz))+Math.abs((cube.getYLocation()>>4)-(py>>4));
                for (Map.Entry<String,Integer> e : found.entrySet()) {
                    if (e.getValue()<FEW) continue;
                    double cost = (40+12*range)/(double) Math.min(64,e.getValue());
                    if (cost>=costs.getOrDefault(e.getKey(),Double.MAX_VALUE)) continue;
                    costs.put(e.getKey(),cost);
                    ores.put(e.getKey(),range);
                    amounts.put(e.getKey(),e.getValue());
                    spots.put(e.getKey(),new int[]{chunk.xPosition*16+8,cube.getYLocation()+8,chunk.zPosition*16+8});
                }
            }
        }
        Map<String,Object> all = new TreeMap<>();
        all.put("ores",ores);
        all.put("amounts",amounts);
        all.put("spots",spots);
        all.put("names",names);
        all.put("tiers",tiers);
        all.put("ground",ground(world,px,pz));
        return all;
    }

    /** What a home needs: a damp biome with rain for the water tanks, flat land, and water near. */
    private static Map<String,Object> ground(World world,int px,int pz) {
        Map<String,Object> all = new TreeMap<>();
        BiomeGenBase here = world.getBiomeGenForCoords(px,pz);
        all.put("biome",here.biomeName);
        all.put("humidity",Math.max(0,Math.min(1,here.rainfall)));
        all.put("temperature",here.temperature);
        all.put("rain",here.canSpawnLightningBolt());
        int same = 0, seen = 0, wet = 0;
        List<Integer> heights = new ArrayList<>();
        for (int x=px-WIDE;x<=px+WIDE;x+=4) for (int z=pz-WIDE;z<=pz+WIDE;z+=4) {
            if (world.getChunkFromBlockCoords(x,z) instanceof EmptyChunk) continue;
            seen++;
            if (world.getBiomeGenForCoords(x,z)==here) same++;
            int y = world.getHeightValue(x,z);
            if (world.getBlock(x,y-1,z).getMaterial()==Material.water) wet++; else heights.add(y);
        }
        Collections.sort(heights);
        all.put("seen",seen);
        all.put("same",seen==0 ? 0 : (double) same/seen);
        all.put("water",seen==0 ? 0 : (double) wet/seen);
        // Nine of ten places lie within so many blocks of height. Trees count, so a forest looks rougher than it is.
        if (!heights.isEmpty()) all.put("rough",heights.get(heights.size()*19/20)-heights.get(heights.size()/20));
        return all;
    }
}
