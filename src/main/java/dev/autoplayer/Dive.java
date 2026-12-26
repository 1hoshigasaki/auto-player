package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.utils.input.Input;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import static dev.autoplayer.Workshop.check;

/** Swim or walk through open cells to a grave, sneak on it to get the items back, and return the same way. Digs only sand, dirt and the like. */
final class Dive {
    private static final int RANGE = 24;
    private final Minecraft mc;
    private final BlockPos goal;
    private List<BlockPos> way;
    private int step, ticks, sneaking;
    private boolean back;
    private String result = "";

    Dive(Minecraft mc,BlockPos from,BlockPos goal) {
        this.mc = mc;
        this.goal = goal;
        // The mod moves the grave to the nearest free floor.
        var grave = grave();
        way = path(mc.level,from,grave==null ? goal : grave.blockPosition());
        check(way!=null,"No open way to the grave from here");
    }
    /** Cost of a cell for the body, or -1 when something hard is in the way. */
    private static int cost(Level level,BlockPos cell) {
        int cost = 1;
        for (var part : List.of(cell,cell.above())) {
            if (level.getFluidState(part).is(FluidTags.LAVA)) return -1;
            if (soft(level,part)) cost += level.getFluidState(part.above()).isEmpty() ? 40 : 400;  // Far slower with the head under water.
            else if (!level.getBlockState(part).getCollisionShape(level,part).isEmpty()) return -1;
        }
        return cost;
    }
    /** Sand, dirt and such. Quick to dig by hand, even under water. */
    static boolean soft(Level level,BlockPos cell) {
        var state = level.getBlockState(cell);
        float speed = state.getDestroySpeed(level,cell);
        return !state.getCollisionShape(level,cell).isEmpty() && !state.hasBlockEntity() && speed>=0 && speed<=.7f  // Mangrove roots take .7.
                && !state.requiresCorrectToolForDrops();
    }
    /** Soft blocks, and seagrass and other plants that only hide what is behind them. */
    static boolean clears(Level level,BlockPos cell) {
        var state = level.getBlockState(cell);
        return soft(level,cell) || !state.isAir() && state.getCollisionShape(level,cell).isEmpty() && state.getDestroySpeed(level,cell)==0;
    }
    private record Reach(BlockPos at,int cost) {}
    static List<BlockPos> path(Level level,BlockPos from,BlockPos goal) {
        if (!from.closerThan(goal,RANGE*2)) return null;
        Map<BlockPos,BlockPos> seen = new HashMap<>();
        Map<BlockPos,Integer> costs = new HashMap<>();
        var queue = new PriorityQueue<Reach>(Comparator.comparingInt(Reach::cost));
        queue.add(new Reach(from,0));
        costs.put(from,0);
        while (!queue.isEmpty() && costs.size()<150000) {
            var top = queue.poll();
            var at = top.at();
            if (top.cost()>costs.get(at)) continue;
            int dx = Math.abs(at.getX()-goal.getX()), dy = at.getY()-goal.getY(), dz = Math.abs(at.getZ()-goal.getZ());
            if (dx+dz<=1 && dy==0 || dx+dz==0 && dy==1) {
                var way = new ArrayList<BlockPos>();
                for (var p=at;!p.equals(from);p=seen.get(p)) way.add(p);
                way.add(from);
                Collections.reverse(way);
                return way;
            }
            for (var side : Direction.values()) {
                var next = at.relative(side);
                // Going up needs water or a floor to jump from.
                if (side==Direction.UP && level.getFluidState(at).isEmpty()
                        && level.getBlockState(at.below()).getCollisionShape(level,at.below()).isEmpty()) continue;
                if (Math.abs(next.getX()-goal.getX())>RANGE || Math.abs(next.getZ()-goal.getZ())>RANGE
                        || Math.abs(next.getY()-goal.getY())>RANGE) continue;
                int more = cost(level,next);
                if (more<0 || costs.getOrDefault(next,Integer.MAX_VALUE)<=top.cost()+more) continue;
                costs.put(next,top.cost()+more);
                seen.put(next,at);
                queue.add(new Reach(next,top.cost()+more));
            }
        }
        return null;
    }
    private Entity grave() {
        for (var e : mc.level.getEntities((Entity) null,new AABB(goal).inflate(3),Entity::isAlive)) {
            var id = ForgeRegistries.ENTITY_TYPES.getKey(e.getType());
            if (id!=null && id.getPath().contains("grave")) return e;
        }
        return null;
    }
    private void turn(String why) {
        result = why;
        // Without the cell that it was still digging at. It went on there until the air was gone.
        int last = step<way.size() && near(mc.player,way.get(step)) ? step+1 : step;
        way = new ArrayList<>(way.subList(0,Math.max(1,Math.min(last,way.size()))));
        Collections.reverse(way);
        step = 0;
        back = true;
    }

    /** Returns a message when finished, successfully or not. */
    String tick(LocalPlayer p) {
        if (++ticks>1600) return back ? result : "Dive timed out at "+p.blockPosition().toShortString();
        if (!back && (p.getAirSupply()<40+8*step || p.getHealth()<14)) turn("Turned back for air at "+p.blockPosition().toShortString());
        while (step<way.size() && near(p,way.get(step))) step++;
        if (step>=way.size()) {
            if (back) return result;
            step = way.size()-1;
            keys(mc,false,false,true);
            var grave = grave();
            if (grave==null) turn(sneaking>0 ? "Grave recovered" : "No grave at "+goal.toShortString());
            else if (++sneaking>60) turn("The grave did not open");
            return null;
        }
        move(mc,p,way.get(step));
        return null;
    }
    /** One tick towards the next cell. Digs soft blocks that fill it. */
    static void move(Minecraft mc,LocalPlayer p,BlockPos next) {
        double dx = next.getX()+.5-p.getX(), dz = next.getZ()+.5-p.getZ(), dy = next.getY()-p.getY();
        for (var part : List.of(next.above(),next)) {
            if (!soft(mc.level,part)) continue;
            look(p,part);
            var grip = Tools.plain(p,mc.level.getBlockState(part));
            if (grip.slot()>=0) p.getInventory().selected = grip.slot();
            keys(mc,false,p.isInWater() && p.getY()<next.getY()-.3,false);  // Or it sinks away from what it digs at. Afloat it digs five times slower than on the ground.
            // Something soft in front of it has to go as well.
            dig(mc.hitResult instanceof BlockHitResult hit && hit.getType()==HitResult.Type.BLOCK && clears(mc.level,hit.getBlockPos()));
            return;
        }
        dig(false);
        boolean off = Math.max(Math.abs(dx),Math.abs(dz))>.2;
        if (off) p.setYRot((float) Math.toDegrees(Math.atan2(-dx,dz)));
        p.setXRot(0);
        keys(mc,off,dy>.1 || dy>-.1 && p.isInWater(),dy<-.3 && p.isInWater() && !p.onGround() && !off);  // Sneaking would hold it at the edge.
    }
    static void look(LocalPlayer p,BlockPos cell) {
        var aim = net.minecraft.world.phys.Vec3.atCenterOf(cell).subtract(p.getEyePosition());
        p.setYRot((float) Math.toDegrees(Math.atan2(-aim.x,aim.z)));
        p.setXRot((float) -Math.toDegrees(Math.atan2(aim.y,Math.hypot(aim.x,aim.z))));
    }
    static boolean near(LocalPlayer p,BlockPos cell) {
        return Math.abs(cell.getX()+.5-p.getX())<.4 && Math.abs(cell.getZ()+.5-p.getZ())<.4 && Math.abs(cell.getY()-p.getY())<.6;
    }
    static void keys(Minecraft mc,boolean ahead,boolean up,boolean down) {
        mc.options.keyUp.setDown(ahead);
        mc.options.keyJump.setDown(up);
        mc.options.keyShift.setDown(down);
    }
    static void dig(boolean on) {
        BaritoneAPI.getProvider().getPrimaryBaritone().getInputOverrideHandler().setInputForceState(Input.CLICK_LEFT,on);
    }
    void stop() {
        dig(false);
        keys(mc,false,false,false);
    }
}
