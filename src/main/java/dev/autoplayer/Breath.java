package dev.autoplayer;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Predicate;

/** Swims to the nearest place with air, mostly back the way it came. Breaking one stone under water takes nine seconds, and the air lasts for one. */
final class Breath implements Escape {
    static final int FAR = 40, SHORE = 60;
    private final Minecraft mc;
    private final List<BlockPos> way;
    private int step, ticks, stuck;

    private Breath(Minecraft mc,List<BlockPos> way) {
        this.mc = mc;
        this.way = way;
    }
    /** Null when no open way leads to air. */
    static Breath find(Minecraft mc,BlockPos from) {
        var level = mc.level;
        Predicate<BlockPos> open = at -> level.hasChunkAt(at) && level.getBlockState(at).getCollisionShape(level,at).isEmpty()
                && !level.getFluidState(at).is(net.minecraft.tags.FluidTags.LAVA);
        var way = way(from,open,at -> level.getFluidState(at).isEmpty());
        return way==null ? null : new Breath(mc,way);
    }
    /** Shortest way for a body two blocks high to a cell where the head is out of the water. */
    static List<BlockPos> way(BlockPos from,Predicate<BlockPos> open,Predicate<BlockPos> dry) {
        Map<BlockPos,BlockPos> seen = new HashMap<>();
        Map<BlockPos,Integer> far = new HashMap<>();
        var queue = new ArrayDeque<BlockPos>();
        queue.add(from);
        far.put(from,0);
        while (!queue.isEmpty()) {
            var at = queue.poll();
            if (dry.test(at.above())) {
                var way = new ArrayList<BlockPos>();
                for (var p=at;p!=null;p=seen.get(p)) way.add(p);
                Collections.reverse(way);
                return way;
            }
            if (far.get(at)>=FAR) continue;
            for (var side : Direction.values()) {
                var next = at.relative(side);
                if (far.containsKey(next) || !open.test(next) || !open.test(next.above())) continue;
                far.put(next,far.get(at)+1);
                seen.put(next,at);
                queue.add(next);
            }
        }
        return null;
    }
    /** To dry ground, for Baritone cannot leave deep water over a bank, not even one block high. Null when there is none. */
    static Breath shore(Minecraft mc,BlockPos from,BlockPos goal,boolean flat) {
        var level = mc.level;
        Predicate<BlockPos> open = at -> level.hasChunkAt(at) && level.getBlockState(at).getCollisionShape(level,at).isEmpty()
                && !level.getFluidState(at).is(net.minecraft.tags.FluidTags.LAVA);
        var way = shore(from,goal,flat,open,at -> !level.getFluidState(at).isEmpty(),
                at -> level.getBlockState(at).isFaceSturdy(level,at,Direction.UP));
        return way==null ? null : new Breath(mc,way);
    }
    static List<BlockPos> shore(BlockPos from,BlockPos goal,boolean flat,Predicate<BlockPos> open,Predicate<BlockPos> wet,Predicate<BlockPos> firm) {
        Map<BlockPos,BlockPos> seen = new HashMap<>();
        Map<BlockPos,Integer> far = new HashMap<>();
        var queue = new ArrayDeque<BlockPos>();
        queue.add(from);
        far.put(from,0);
        BlockPos best = null;
        int least = Integer.MAX_VALUE;
        while (!queue.isEmpty()) {
            var at = queue.poll();
            if (!wet.test(at) && !wet.test(at.above()) && firm.test(at.below())) {
                int cost = far.get(at)+2*(Math.abs(at.getX()-goal.getX())+Math.abs(at.getZ()-goal.getZ())+(flat ? 0 : Math.abs(at.getY()-goal.getY())));
                if (cost<least) {
                    least = cost;
                    best = at;
                }
                continue;
            }
            if (far.get(at)>=SHORE) continue;
            for (var side : Direction.values()) {
                if (!wet.test(at) && (side==Direction.UP || !wet.test(at.below()))) continue;  // No flying.
                var next = at.relative(side);
                if (far.containsKey(next) || !open.test(next) || !open.test(next.above())) continue;
                far.put(next,far.get(at)+1);
                seen.put(next,at);
                queue.add(next);
            }
        }
        if (best==null) return null;
        var way = new ArrayList<BlockPos>();
        for (var p=best;p!=null;p=seen.get(p)) way.add(p);
        Collections.reverse(way);
        return way;
    }
    int length() { return way.size()-1; }

    /** Returns a message when it cannot go on. The caller ends it once there is air again. */
    public String tick(LocalPlayer p) {
        if (++ticks>500) return "No air after "+ticks/20+" seconds of swimming";
        int before = step;
        while (step<way.size()-1 && Dive.near(p,way.get(step))) step++;
        stuck = step==before ? stuck+1 : 0;
        if (stuck>60 && step<way.size()-1) return "Held up under water at "+p.blockPosition().toShortString();
        var next = way.get(step);
        Dive.move(mc,p,next);
        if (!p.isUnderWater() && Dive.near(p,next)) mc.options.keyJump.setDown(p.isInWater());  // Stay on top until there is enough.
        return null;
    }
    public void stop() { Dive.keys(mc,false,false,false); Dive.dig(false); }
}
