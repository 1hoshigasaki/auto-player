package dev.autoplayer;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Dig clay off the bed of a river or lake. Baritone never breaks a block that touches water, and most clay does. */
final class Scoop {
    private final Minecraft mc;
    private final Block block;
    private final Item item;
    private final int goal, before;
    private final Set<BlockPos> bad = new HashSet<>();
    private final Set<Integer> lost = new HashSet<>();
    private List<BlockPos> way;
    private BlockPos target;
    private ItemEntity drop;
    private int step, ticks, spent;
    private boolean breathing;

    Scoop(Minecraft mc,Block block,int count) {
        this.mc = mc;
        this.block = block;
        item = block==Blocks.CLAY ? Items.CLAY_BALL : block.asItem();
        goal = count*(block==Blocks.CLAY ? 4 : 1);
        before = held();
    }
    private int held() { return mc.player.getInventory().countItem(item); }

    /** Returns a message when finished. */
    String tick(LocalPlayer p) {
        int gain = held()-before;
        if (gain>=goal || ++ticks>4800) return "Scooped "+gain+" from the water";
        if (breathing) {
            Dive.keys(mc,false,true,false);
            Dive.dig(false);
            breathing = p.isUnderWater() || p.getAirSupply()<290;
            way = null;
            return p.getAirSupply()<20 ? "Out of air after "+gain : null;
        }
        if (p.getAirSupply()<110) {
            breathing = true;
            return null;
        }
        if (way==null && !plan(p)) return "Scooped "+gain+" from the water";
        if (++spent>240) {
            if (drop!=null) lost.add(drop.getId()); else bad.add(target);
            way = null;
            return null;
        }
        if (drop!=null ? !drop.isAlive() : !mc.level.getBlockState(target).is(block)) {
            Dive.dig(false);
            way = null;
            return null;
        }
        while (step<way.size() && Dive.near(p,way.get(step))) step++;
        if (step<way.size()) {
            Dive.move(mc,p,way.get(step));
            return null;
        }
        if (drop!=null) {
            Dive.keys(mc,false,false,false);
            if (spent>100) spent = 240;
            return null;
        }
        var grip = Tools.plain(p,mc.level.getBlockState(target));
        if (grip.slot()>=0) p.getInventory().selected = grip.slot();
        Dive.look(p,target);
        Dive.keys(mc,false,false,false);  // Standing on the ground digs five times as fast as floating.
        Dive.dig(mc.hitResult instanceof BlockHitResult hit && hit.getType()==HitResult.Type.BLOCK
                && (hit.getBlockPos().equals(target) || Dive.clears(mc.level,hit.getBlockPos())));
        return null;
    }

    /** What floats around goes first, then the nearest block that can be reached. */
    private boolean plan(LocalPlayer p) {
        step = 0;
        var last = drop==null ? target : null;  // Going up for air must not restart its clock.
        drop = null;
        var feet = p.blockPosition();
        var drops = mc.level.getEntitiesOfClass(ItemEntity.class,p.getBoundingBox().inflate(9),
                e -> e.isAlive() && e.getItem().is(item) && !lost.contains(e.getId()));
        drops.sort(Comparator.comparingDouble(p::distanceToSqr));
        for (var e : drops.subList(0,Math.min(3,drops.size()))) {
            way = Dive.path(mc.level,feet,e.blockPosition());
            if (way!=null) {
                drop = e;
                spent = 0;
                return true;
            }
            lost.add(e.getId());
        }
        var found = new ArrayList<BlockPos>();
        for (var cell : BlockPos.betweenClosed(feet.offset(-14,-10,-14),feet.offset(14,4,14)))
            if (mc.level.getBlockState(cell).is(block) && !mc.level.getFluidState(cell.above()).isEmpty() && !bad.contains(cell)) found.add(cell.immutable());
        found.sort(Comparator.comparingDouble(feet::distSqr));
        for (var cell : found.subList(0,Math.min(6,found.size()))) {
            way = Dive.path(mc.level,feet,cell);
            if (way!=null) {
                if (!cell.equals(last)) spent = 0;
                target = cell;
                return true;
            }
            bad.add(cell);
        }
        return false;
    }
    void stop() {
        Dive.dig(false);
        Dive.keys(mc,false,false,false);
    }
}
