package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.IBaritone;
import baritone.api.Settings;
import baritone.api.pathing.goals.GoalBlock;
import baritone.api.pathing.goals.GoalNear;
import baritone.api.pathing.goals.GoalXZ;
import com.gregtechceu.gtceu.api.block.PipeBlock;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Vec3i;
import net.minecraft.resources.ResourceLocation;
import baritone.api.utils.input.Input;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.item.Items;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraftforge.registries.ForgeRegistries;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Consumer;

/** Only controls one Baritone job at a time. All Baritone calls run on the game thread. */
final class Pilot {
    private record Mining(UUID player, String dimension, Set<Block> targets, Set<BlockPos> broken, Drops drops) {}
    private volatile Mining mining;
    private Command job;
    private static final int NEAR = 3;
    private static final Set<String> GROUND = Set.of("minecraft:cobblestone","minecraft:cobbled_deepslate","minecraft:gravel",
            "minecraft:sandstone","minecraft:red_sandstone","minecraft:clay","minecraft:calcite","minecraft:smooth_basalt",
            "minecraft:basalt","minecraft:snow_block","gtceu:marble","gtceu:red_granite","gtceu:basalt","gtceu:marble_cobblestone",
            "gtceu:red_granite_cobblestone","gtceu:basalt_cobblestone","minecraft:soul_sand","minecraft:soul_soil");
    private static final List<Block> natural = new ArrayList<>(), pipes = new ArrayList<>();
    private final List<Runnable> restore = new ArrayList<>();
    private final Consumer<String> log;
    private int ticks;
    private BlockPos start;
    private int pickupTicks;
    private BlockPos lastDrop;
    private BlockPos aimed;
    private Shaft shaft;
    private Climb climb;
    private Dive dive;
    private Breath ashore;
    private int landings;
    private Scoop scoop;
    private Bore bore;
    private Vein vein;
    /** Ores broken so far while Baritone looks for scattered ones, -1 before that, and ticks since the last. */
    private int scraps = -1, barren;
    private static final int ENOUGH = 8, BARREN = 400, HOPELESS = 900;
    private boolean single;
    private volatile long lastBreak;
    private BlockPos lastPos;
    private int still, settled;
    private boolean digging;

    Pilot(Consumer<String> log) { this.log = log; }
    private IBaritone bot() { return BaritoneAPI.getProvider().getPrimaryBaritone(); }
    /** A dive watches the air by itself. */
    boolean diving() { return dive != null || scoop != null || ashore != null; }
    boolean active() { return job != null; }
    /** Nobody steers. In deep water the player sinks meanwhile, and Baritone finds no way from below the surface. */
    boolean adrift() {
        return !diving() && shaft==null && climb==null && bore==null && (vein==null || !vein.climbing()) && !bot().getPathingBehavior().isPathing();
    }
    /** In the water, or bobbing right above it. */
    private static boolean afloat(LocalPlayer p) {
        return p.isInWater() || !p.onGround() && !p.level().getFluidState(p.blockPosition().below()).isEmpty();
    }
    /** Whether it swims to the shore by itself from here. */
    private boolean lands(LocalPlayer player,BlockPos pos) {
        if (mining!=null || digs() || !afloat(player) || landings>=3) return false;
        ashore = Breath.shore(Minecraft.getInstance(),pos,new BlockPos(job.x(),job.y(),job.z()),Set.of("scout","trek").contains(job.action()));
        if (ashore==null) {
            log.accept("No shore within reach of "+pos.toShortString());
            return false;
        }
        landings++;
        log.accept("Swimming "+ashore.length()+" blocks to the shore");
        return true;
    }
    private boolean digs() { return !Set.of("walk","return","scout","trek").contains(job.action()); }
    boolean busy() {
        var b = bot();
        return b.getPathingBehavior().isPathing() || b.getPathingBehavior().getInProgress().isPresent()
                || b.getBuilderProcess().isActive() || b.getMineProcess().isActive() || b.getCustomGoalProcess().isActive()
                || b.getPathingControlManager().mostRecentInControl().isPresent();
    }
    private <T> void set(Settings.Setting<T> option, T value) {
        T old = option.value;
        restore.add(() -> option.value = old);
        option.value = value;
    }

    void begin(Command command, Minecraft mc, String dimension) {
        if (active() || busy()) throw new IllegalArgumentException("Baritone is busy. Stop the current task first.");
        BlockPos pos = mc.player.blockPosition();
        if (command.action().equals("shaft")) {
            if (pos.getX()!=command.x() || pos.getZ()!=command.z())
                throw new IllegalArgumentException("Stand on the column first");
            shaft = new Shaft(mc,pos,command.y());
            job = command;
            start = pos;
            ticks = 0;
            var s = BaritoneAPI.getSettings();
            set(s.allowBreak,true);
            set(s.allowPlace,false);
            set(s.allowInventory,false);
            begun();
            set(s.assumeExternalAutoTool,true);  // Shaft picks the tool. A hammer would take out the walls.
            log.accept("Digging a shaft from "+pos.getY()+" to "+command.y());
            return;
        }
        if (command.action().equals("dig")) {
            bore = new Bore(mc,new BlockPos(command.x(),command.y(),command.z()));
            job = command;
            start = pos;
            ticks = 0;
            begun();
            set(BaritoneAPI.getSettings().assumeExternalAutoTool,true);
            log.accept("Digging out "+command.x()+" / "+command.y()+" / "+command.z());
            return;
        }
        if (command.action().equals("scoop")) {
            var target = ForgeRegistries.BLOCKS.getValue(ResourceLocation.tryParse(command.block()));
            if (target==null || target.defaultBlockState().isAir()) throw new IllegalArgumentException("Unknown block ID");
            scoop = new Scoop(mc,target,command.count());
            job = command;
            start = pos;
            ticks = 0;
            begun();
            log.accept("Scooping "+command.count()+" × "+command.block());
            return;
        }
        if (command.action().equals("dive")) {
            dive = new Dive(mc,pos,new BlockPos(command.x(),command.y(),command.z()));
            job = command;
            start = pos;
            ticks = 0;
            begun();
            log.accept("Diving to the grave at "+command.x()+" / "+command.y()+" / "+command.z());
            return;
        }
        if (command.action().equals("climb")) {
            climb = new Climb(mc,pos,command.y());
            job = command;
            start = pos;
            ticks = 0;
            begun();
            set(BaritoneAPI.getSettings().allowBreak,true);
            set(BaritoneAPI.getSettings().allowInventory,false);
            set(BaritoneAPI.getSettings().assumeExternalAutoTool,true);
            log.accept("Climbing from "+pos.getY()+" to "+command.y());
            return;
        }
        if (command.action().equals("platform")) {
            lay(command,mc,pos);
            return;
        }
        boolean recovery = command.action().equals("return") || command.action().equals("trek");
        boolean trek = command.action().equals("trek");  // A scout that may dig and place like the way home.
        boolean scout = trek || command.action().equals("scout");
        boolean tunnel = command.action().equals("tunnel");
        boolean walk = recovery || scout || tunnel || command.action().equals("walk");
        Block block = null;
        if (walk) {
            BlockPos goal = new BlockPos(command.x(),scout ? pos.getY() : command.y(),command.z());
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
        begun();
        digging = recovery || tunnel;
        var s = BaritoneAPI.getSettings();
        set(s.allowBreak,!walk || tunnel);
        set(s.allowBreakAnyway,recovery ? natural() : List.of());
        set(s.allowPlace,recovery);
        // Without a known location Baritone would otherwise dig towards bedrock to look for one.
        set(s.exploreForBlocks,false);
        if (recovery) set(s.acceptableThrowawayItems,List.of(Items.DIRT,Items.COBBLESTONE,Items.COBBLED_DEEPSLATE,Items.ANDESITE,Items.GRANITE,Items.DIORITE,Items.NETHERRACK));
        set(s.allowParkour,false);
        set(s.allowParkourPlace,false);
        set(s.allowWaterBucketFall,false);
        set(s.allowInventory,recovery);  // Dirt to climb with may be deep in the bag.
        // Baritone picks the fastest tool for one block and would never use a hammer. Path costs still assume good tools.
        if (!walk || digging) set(s.assumeExternalAutoTool,true);
        if (walk) {
            bot().getCustomGoalProcess().setGoalAndPath(scout ? new GoalXZ(command.x(),command.z())
                    : tunnel ? new GoalNear(new BlockPos(command.x(),command.y(),command.z()),NEAR)
                    : new GoalBlock(command.x(),command.y(),command.z()));
            log.accept((tunnel ? "Digging to " : recovery ? "Returning to " : "Walking to ")+command.x()+" / "+
                    (scout ? "surface" : command.y())+" / "+command.z());
        } else {
            // A hammer goes straight through the vein. Without one, or for logs and sand, Baritone goes from block to block.
            boolean straight = command.block().endsWith("_ore") && Tools.hammers(mc.player);
            var targets = straight ? Vein.family(block) : Set.of(block);
            if (straight) vein = new Vein(mc,targets,log);
            mining = new Mining(mc.player.getUUID(),dimension,targets,ConcurrentHashMap.newKeySet(),
                    new Drops(mc.player,block==Blocks.STONE));
            // Count target block breaks, not items in the bag. Many ores drop a different item.
            if (!straight) bot().getMineProcess().mine(0,block);
            log.accept("Mining "+command.count()+" × "+command.block());
        }
    }

    /** Baritone's own builder lays the floor by walking, placing and breaking like a player. */
    private void lay(Command command,Minecraft mc,BlockPos pos) {
        var area = Floor.Area.of(command);
        var corner = area.corner();
        if (pos.distSqr(corner)>96*96) throw new IllegalArgumentException("Too far from the platform");
        area.verify(mc.level);
        job = command;
        start = pos;
        ticks = 0;
        begun();
        var s = BaritoneAPI.getSettings();
        set(s.allowBreak,true);
        set(s.allowPlace,true);
        set(s.allowInventory,true);  // The rock has to come from the bag to the hotbar.
        set(s.allowParkour,false);
        set(s.allowParkourPlace,false);
        set(s.allowWaterBucketFall,false);
        set(s.buildInLayers,true);
        set(s.acceptableThrowawayItems,area.items());
        bot().getBuilderProcess().build("platform",new Floor(area),new Vec3i(corner.getX(),corner.getY(),corner.getZ()));
        if (area.strip()) {  // Otherwise it would sooner swim than bridge the next gap.
            var avoid = new ArrayList<>(pipes());
            avoid.add(Blocks.WATER);
            set(s.blocksToAvoid,avoid);
        }
        log.accept("Laying a platform at "+corner.toShortString());
    }
    private void laying(LocalPlayer player) {
        var builder = bot().getBuilderProcess();
        if (ticks % 20 != 0 && builder.isActive() && !builder.isPaused()) return;
        var left = Floor.Area.of(job).gaps(player.level());
        boolean done = left.get("missing").equals(0) && left.get("above").equals(0);
        if (done) stop("Platform finished",false);
        else if (ticks > 20 && builder.isPaused()) stop("Platform needs "+left.get("missing")+" more blocks",false);
        else if (ticks > 20 && !busy()) stop("Baritone stopped before finishing the platform",false);
        else if (ticks >= 2400+60*job.count()*job.count()) stop("Travel or time limit reached",false);
        else if (still >= 1200) stop("Stuck for 60 seconds at "+player.blockPosition().toShortString(),false);
    }

    private void begun() {
        scraps = -1;
        lastPos = null;
        still = 0;
        settled = 0;
        digging = false;
        // Cables and pipes are thin, so Baritone takes them for air and pushes against them for good.
        set(BaritoneAPI.getSettings().blocksToAvoid,pipes());
    }
    private static List<Block> pipes() {
        if (pipes.isEmpty()) for (var block : ForgeRegistries.BLOCKS) {
            var key = ForgeRegistries.BLOCKS.getKey(block);
            if (block instanceof PipeBlock<?,?,?> || key!=null && key.toString().equals("ae2:cable_bus")) pipes.add(block);
        }
        return pipes;
    }
    /** Ground that is safe to dig through anywhere. Never machines, wood or anything else a base is made of. */
    static List<Block> natural() {
        if (natural.isEmpty()) for (var block : ForgeRegistries.BLOCKS) {
            var state = block.defaultBlockState();
            var key = ForgeRegistries.BLOCKS.getKey(block);
            if (state.hasBlockEntity() || key==null || block.defaultDestroyTime()<0) continue;
            if (state.is(BlockTags.BASE_STONE_OVERWORLD) || state.is(BlockTags.BASE_STONE_NETHER) || state.is(BlockTags.NYLIUM) || state.is(BlockTags.DIRT) || state.is(BlockTags.SAND)
                    || state.is(BlockTags.TERRACOTTA) || state.is(BlockTags.LEAVES) || key.getPath().endsWith("mangrove_roots") || key.getPath().endsWith("_ore") || GROUND.contains(key.toString())) natural.add(block);
        }
        return natural;
    }
    /** Ticks a job may take. Digging far takes longer than walking there. */
    private int patience() {
        if (mining!=null) return 4800+80*job.count();
        if (!digging) return 2400;
        int y = Math.abs(job.y()-start.getY()), flat = Math.abs(job.x()-start.getX())+Math.abs(job.z()-start.getZ());
        return Math.min(12000,2400+60*y+30*flat);
    }

    void onBreak(UUID player, String dimension, Block block, BlockPos pos) {
        Mining m = mining;
        if (m != null && m.targets.contains(block) && m.player.equals(player) && m.dimension.equals(dimension)) {
            m.drops.record(pos);
            // A hammer reports its centre block twice.
            m.broken.add(pos.immutable());
            lastBreak = System.nanoTime();
        }
    }
    void tick(LocalPlayer player) {
        if (!active()) return;
        BlockPos pos = player.blockPosition();
        ticks++;
        if (shaft != null) {
            String done = ticks>=400+160*(start.getY()-job.y()) ? "Shaft took too long" : shaft.tick(player);
            if (done != null) stop(done,false);
            return;
        }
        if (bore != null) {
            String done = bore.tick(player);
            if (done != null) stop(done,false);
            return;
        }
        if (scoop != null) {
            String done = scoop.tick(player);
            if (done != null) stop(done,false);
            return;
        }
        if (dive != null) {
            String done = dive.tick(player);
            if (done != null) stop(done,false);
            return;
        }
        if (climb != null) {
            String done = climb.tick(player);
            if (done != null) stop(done,false);
            return;
        }
        if ((mining != null && pickupTicks == 0 || digging) && (vein==null || !vein.climbing())) chooseTool(player);
        // Bobbing on a ladder is stuck too, so measure from where it last got away.
        boolean here = lastPos!=null && pos.closerThan(lastPos,3.5);
        still = here && System.nanoTime()-lastBreak>3_000_000_000L ? still+1 : 0;
        if (!here) lastPos = pos;
        if (ashore!=null) {
            String held = ashore.tick(player);
            boolean landed = player.onGround() && !player.isInWater();
            if (held==null && !landed) return;
            ashore.stop();
            ashore = null;
            if (!landed) {
                stop(held,false);
                return;
            }
            bot().getCustomGoalProcess().setGoalAndPath(Set.of("scout","trek").contains(job.action()) ? new GoalXZ(job.x(),job.z())
                    : new GoalBlock(job.x(),job.y(),job.z()));
            settled = ticks+20;
            return;
        }
        if (job.action().equals("platform")) {
            laying(player);
            return;
        }
        if (ticks >= patience() || pos.distSqr(start)>320*320) {
            stop("Travel or time limit reached",false);
        } else if (still>=100 && still%100==0 && lands(player,pos)) {
            // Baritone kept trying under hanging vines without getting anywhere.
            bot().getPathingBehavior().cancelEverything();
            bot().getInputOverrideHandler().clearAllKeys();
            still = 0;
        } else if (still >= (Set.of("scout","return","walk").contains(job.action()) && player.isInWater() ? 240 : 900)) {  // A bank too high to climb stays that way. Planning a tunnel takes longer.
            stop("Stuck for "+still/20+" seconds at "+pos.toShortString(),false);
        } else if (job.action().equals("tunnel") && pos.closerThan(new BlockPos(job.x(),job.y(),job.z()),NEAR+1.5)) {
            stop("Destination reached",false);
        } else if (mining != null && (mining.broken.size() >= job.count() || full(player) || used())) {
            if (vein != null) vein.stop();
            collect(player);
        } else if (mining != null && job.block().endsWith("_ore") && !Tools.breaks(player)) {
            // The last hammer broke. By hand no ore drops, so take what lies around and end the job.
            if (vein != null) vein.stop();
            if (pickupTicks==0) log.accept("The last mining tool broke");
            collect(player);
        } else if (vein != null) {
            if (Tools.hammers(player) && vein.tick(player,job.count()-mining.broken.size())) return;
            vein.stop();
            vein = null;
            log.accept("Mining the scattered rest");
            scraps = mining.broken.size();
            barren = 0;
            bot().getMineProcess().mine(0,mining.targets.toArray(new Block[0]));
            ticks = Math.max(0,Math.min(ticks,patience()-1200));
            settled = ticks+20;
        } else if (mining == null && pos.equals(new BlockPos(job.x(),
                Set.of("scout","trek").contains(job.action()) ? pos.getY() : job.y(),job.z()))) {
            stop("Destination reached",false);
        } else if (ticks > Math.max(20,settled) && !busy()) {
            if (lands(player,pos)) return;
            stop("Baritone stopped before reaching the target",false);
        }
    }

    /** The last few ores of a vein cost more time than a new vein. */
    private boolean used() {
        if (scraps<0) return false;
        if (mining.broken.size()!=scraps) {
            scraps = mining.broken.size();
            barren = 0;
        } else if (pickupTicks==0) barren++;
        int patience = scraps>=ENOUGH ? BARREN : HOPELESS;
        if (barren==patience) log.accept("Mining ends here, the vein is used up");
        return barren>=patience;
    }

    private static boolean full(LocalPlayer player) {
        int free=0;
        for (int i=0;i<36;i++) if (player.getInventory().getItem(i).isEmpty()) free++;
        return free<2;
    }

    /** GregTech breaks one log every two ticks after the first, and gives up when the axe is put away. */
    private boolean felling(LocalPlayer player) {
        return System.nanoTime()-lastBreak<600_000_000L && Tools.fells(player.getMainHandItem());
    }

    /** Decide once per block, because changing tools restarts the break. */
    private void chooseTool(LocalPlayer player) {
        if (felling(player)) return;
        if (!(Minecraft.getInstance().hitResult instanceof BlockHitResult hit) || hit.getType()!=HitResult.Type.BLOCK
                || hit.getBlockPos().equals(aimed)) return;
        var state = player.level().getBlockState(hit.getBlockPos());
        if (state.isAir()) return;
        aimed = hit.getBlockPos().immutable();
        // On the way home stairs matter more than speed.
        var grip = mining==null ? Tools.plain(player,state) : Tools.choose(player,aimed,state,hit.getDirection());
        if (grip.slot()>=0) player.getInventory().selected = grip.slot();
        single = grip.single();
    }
    /**
     * Whether to hold sneak now. Only while breaking, because sneaking also stops the player at every edge.
     * A spade needs three ticks for dirt, so sneak from the first one unless this very block passed the check for 3 by 3.
     */
    boolean sneaks() {
        var mc = Minecraft.getInstance();
        if (!active() || shaft!=null || climb!=null || vein!=null && vein.climbing() || diving() || mc.player==null || mc.gameMode==null
                || !Tools.wide(mc.player.getMainHandItem())) return false;
        if (!mc.gameMode.isDestroying() && !bot().getInputOverrideHandler().isInputForcedDown(Input.CLICK_LEFT)) return false;
        return single || !(mc.hitResult instanceof BlockHitResult hit) || !hit.getBlockPos().equals(aimed);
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
        if (pickupTicks >= 200+6*job.count() || (pickupTicks >= 30 && drop == null && !felling(player))) {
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
            if (shaft != null) shaft.stop();
            shaft = null;
            if (climb != null) climb.stop();
            climb = null;
            if (dive != null) dive.stop();
            dive = null;
            if (ashore != null) ashore.stop();
            ashore = null;
            landings = 0;
            if (scoop != null) scoop.stop();
            scoop = null;
            if (bore != null) bore.stop();
            bore = null;
            if (vein != null) vein.stop();
            vein = null;
            single = false;
            mining = null;
            pickupTicks = 0;
            lastDrop = null;
            aimed = null;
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
                : shaft != null ? "Shaft down to "+job.y()
                : bore != null ? "Dig out a block"
                : scoop != null ? "Scoop "+job.block()
                : dive != null ? "Dive to a grave"
                : climb != null ? "Climb to "+job.y()
                : job.action().equals("platform") ? "Platform at "+job.x()+" / "+job.y()+" / "+job.z()
                : mining == null ? "Walk to "+job.x()+" / "+job.y()+" / "+job.z()
                : "Mine "+job.block()+" · "+mining.broken.size()+" / "+job.count();
        return Map.of("active",active(),"state",state,"task",task,"ticks",active()?ticks:0);
    }
}
