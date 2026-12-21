package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.IBaritone;
import baritone.api.Settings;
import baritone.api.pathing.goals.GoalBlock;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.block.Block;
import net.minecraftforge.registries.ForgeRegistries;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;

/** Only controls one Baritone job at a time. All Baritone calls run on the game thread. */
final class Pilot {
    private record Mining(UUID player, String dimension, Block target, AtomicInteger broken, Drops drops) {}
    private volatile Mining mining;
    private Command job;
    private final List<Runnable> restore = new ArrayList<>();
    private final Consumer<String> log;
    private int ticks;
    private BlockPos start;
    private int pickupTicks;
    private BlockPos lastDrop;

    Pilot(Consumer<String> log) { this.log = log; }
    private IBaritone bot() { return BaritoneAPI.getProvider().getPrimaryBaritone(); }
    boolean active() { return job != null; }
    private boolean busy() {
        var b = bot();
        return b.getPathingBehavior().isPathing() || b.getPathingBehavior().getInProgress().isPresent()
                || b.getMineProcess().isActive() || b.getCustomGoalProcess().isActive()
                || b.getPathingControlManager().mostRecentInControl().isPresent();
    }
    private void set(Settings.Setting<Boolean> option, boolean value) {
        boolean old = option.value;
        restore.add(() -> option.value = old);
        option.value = value;
    }

    void begin(Command command, Minecraft mc, String dimension) {
        if (active() || busy()) throw new IllegalArgumentException("Baritone is busy. Stop the current task first.");
        BlockPos pos = mc.player.blockPosition();
        boolean walk = command.action().equals("walk");
        Block block = null;
        if (walk) {
            BlockPos goal = new BlockPos(command.x(),command.y(),command.z());
            if (mc.level.isOutsideBuildHeight(goal) || !mc.level.getWorldBorder().isWithinBounds(goal)
                    || pos.distSqr(goal)>256*256) throw new IllegalArgumentException("Choose a destination within 256 blocks and world bounds");
            if (pos.equals(goal)) { log.accept("Already at the destination"); return; }
        } else {
            var key = ResourceLocation.tryParse(command.block());
            if (key == null || !ForgeRegistries.BLOCKS.containsKey(key))
                throw new IllegalArgumentException("Unknown block ID");
            block = ForgeRegistries.BLOCKS.getValue(key);
            if (block == null || block.defaultBlockState().isAir() || block.defaultDestroyTime() < 0 ||
                    !block.defaultBlockState().getFluidState().isEmpty())
                throw new IllegalArgumentException("Choose a mineable solid block");
        }
        job = command;
        start = pos;
        ticks = 0;
        var s = BaritoneAPI.getSettings();
        set(s.allowBreak,!walk);
        set(s.allowPlace,false);
        set(s.allowParkour,false);
        set(s.allowParkourPlace,false);
        set(s.allowWaterBucketFall,false);
        set(s.allowInventory,false);
        if (walk) {
            var goal = new GoalBlock(command.x(),command.y(),command.z());
            bot().getCustomGoalProcess().setGoalAndPath(goal);
            log.accept("Walking to "+command.x()+" / "+command.y()+" / "+command.z());
        } else {
            mining = new Mining(mc.player.getUUID(),dimension,block,new AtomicInteger(),new Drops(mc.player));
            // Count target block breaks, not items in the bag. Many ores drop a different item.
            bot().getMineProcess().mine(0,block);
            log.accept("Mining "+command.count()+" × "+command.block());
        }
    }

    void onBreak(UUID player, String dimension, Block block, BlockPos pos) {
        Mining m = mining;
        if (m != null && m.target == block && m.player.equals(player) && m.dimension.equals(dimension)) {
            m.drops.record(pos);
            m.broken.incrementAndGet();
        }
    }
    void tick(LocalPlayer player) {
        if (!active()) return;
        BlockPos pos = player.blockPosition();
        ticks++;
        if (ticks >= 2400 || pos.distSqr(start)>320*320) {
            stop("Travel or time limit reached",false);
        } else if (mining != null && mining.broken.get() >= job.count()) {
            collect(player);
        } else if (mining == null && pos.equals(new BlockPos(job.x(),job.y(),job.z()))) {
            stop("Destination reached",false);
        } else if (ticks > 20 && !busy()) {
            stop("Baritone stopped before reaching the target",false);
        }
    }

    private void collect(LocalPlayer player) {
        if (++pickupTicks == 1) {
            bot().getPathingBehavior().cancelEverything();
            bot().getInputOverrideHandler().clearAllKeys();
            // The original value is already in restore from begin().
            BaritoneAPI.getSettings().allowBreak.value = false;
            log.accept("Mining target reached · checking drops");
        }
        // Give the integrated server time to spawn the drop, apply pickup delay and sync slots.
        if (pickupTicks % 10 != 0) return;
        BlockPos drop = mining.drops.nearest(player);
        if (pickupTicks >= 200 || (pickupTicks >= 30 && drop == null)) {
            stop(mining.drops.report(player),false);
        } else if (drop != null && !drop.equals(lastDrop) && !player.blockPosition().equals(drop)) {
            lastDrop = drop;
            bot().getCustomGoalProcess().setGoalAndPath(new GoalBlock(drop));
        }
    }
    void stop(String reason,boolean manual) {
        if (!active() && !manual) return;
        try {
            var b = bot();
            b.getPathingBehavior().cancelEverything();
            b.getInputOverrideHandler().clearAllKeys();
        } finally {
            mining = null;
            pickupTicks = 0;
            lastDrop = null;
            job = null;
            restore.forEach(Runnable::run);
            restore.clear();
            log.accept(reason);
        }
    }

    Map<String,Object> status() {
        var path = bot().getPathingBehavior();
        String state = path.isPathing() ? "Moving" : path.getInProgress().isPresent() ? "Calculating" :
                busy() ? "Working" : "Idle";
        String task = !active() ? "" : pickupTicks > 0 ? "Collecting nearby drops"
                : mining == null ? "Walk to "+job.x()+" / "+job.y()+" / "+job.z()
                : "Mine "+job.block()+" · "+mining.broken.get()+" / "+job.count();
        return Map.of("active",active(),"state",state,"task",task,"ticks",active()?ticks:0);
    }
}
