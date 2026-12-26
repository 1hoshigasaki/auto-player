package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.IBaritone;
import baritone.api.pathing.goals.GoalBlock;
import baritone.api.utils.input.Input;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.BitSet;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.function.Consumer;

/**
 * Digs straight tunnels through a vein with a mining hammer, one next to the other. Baritone would go from ore to ore.
 * It only brings the player to the start of each tunnel.
 */
final class Vein {
    private static final List<String> HOSTS = List.of("andesite","diorite","granite","tuff","deepslate","red_granite","marble","basalt",
            "netherrack","blackstone","endstone","end_stone","sand","red_sand","gravel");
    private static final int REACH = 32, HEIGHT = 12, STALL = 100;
    private final Minecraft mc;
    private final IBaritone bot = BaritoneAPI.getProvider().getPrimaryBaritone();
    private final Set<Block> ores;
    private final Consumer<String> log;
    private final Set<String> banned = new HashSet<>();
    private final Set<BlockPos> skipped = new HashSet<>();
    private Lane lane;
    private boolean driving;
    private int waited, off, fails, slice, dug;
    private BlockPos aim;
    private Climb rise;

    Vein(Minecraft mc,Set<Block> ores,Consumer<String> log) {
        this.mc = mc;
        this.ores = ores;
        this.log = log;
    }

    private static String mineral(ResourceLocation key) {
        String name = key.getPath().substring(0,key.getPath().length()-4);
        String host = "";
        for (var rock : HOSTS) if (name.startsWith(rock+"_") && rock.length()>host.length()) host = rock;
        return host.isEmpty() ? name : name.substring(host.length()+1);
    }
    /** The same ore in every kind of rock. One tunnel passes through several. */
    static Set<Block> family(Block target) {
        var key = ForgeRegistries.BLOCKS.getKey(target);
        if (key==null || !key.getPath().endsWith("_ore")) return Set.of(target);
        var found = new HashSet<Block>();
        for (var entry : ForgeRegistries.BLOCKS.getEntries()) {
            var other = entry.getKey().location();
            if (other.getPath().endsWith("_ore") && mineral(other).equals(mineral(key))) found.add(entry.getValue());
        }
        return found;
    }

    private static boolean bad(Level world,BlockPos pos) {
        if (!world.hasChunkAt(pos)) return true;
        var state = world.getBlockState(pos);
        return !state.getFluidState().isEmpty() || state.hasBlockEntity() || state.is(Blocks.LADDER) || state.is(Blocks.CRAFTING_TABLE)
                || !state.isAir() && state.getDestroySpeed(world,pos)<0;
    }
    private static boolean firm(Level world,BlockPos pos) {
        return world.getBlockState(pos).isFaceSturdy(world,pos,Direction.UP);
    }
    private Lane.Rock live(Level world) {
        return new Lane.Rock() {
            public boolean ore(int x,int y,int z) { return ores.contains(world.getBlockState(new BlockPos(x,y,z)).getBlock()); }
            public boolean bad(int x,int y,int z) { return Vein.bad(world,new BlockPos(x,y,z)); }
            public boolean floor(int x,int y,int z) { return firm(world,new BlockPos(x,y,z)); }
        };
    }
    /** Read the surroundings once. The search looks at every block many times. */
    private Lane plan(LocalPlayer p,int wanted) {
        var world = p.level();
        var middle = p.blockPosition();
        int side = REACH+4, tall = HEIGHT+5, wide = 2*side+1, high = 2*tall+1;
        BitSet ore = new BitSet(), bad = new BitSet(), floor = new BitSet();
        int ox = middle.getX()-side, oy = middle.getY()-tall, oz = middle.getZ()-side, i = 0;
        var cell = new BlockPos.MutableBlockPos();
        for (int y=0;y<high;y++) for (int z=0;z<wide;z++) for (int x=0;x<wide;x++,i++) {
            cell.set(ox+x,oy+y,oz+z);
            if (bad(world,cell)) bad.set(i);
            else {
                if (ores.contains(world.getBlockState(cell).getBlock())) ore.set(i);
                if (firm(world,cell)) floor.set(i);
            }
        }
        var rock = new Lane.Rock() {
            private int at(int x,int y,int z) { return ((y-oy)*wide+z-oz)*wide+x-ox; }
            public boolean ore(int x,int y,int z) { return ore.get(at(x,y,z)); }
            public boolean bad(int x,int y,int z) { return bad.get(at(x,y,z)); }
            public boolean floor(int x,int y,int z) { return floor.get(at(x,y,z)); }
        };
        return Lane.best(rock,middle.getX(),middle.getY(),middle.getZ(),REACH,HEIGHT,wanted,banned);
    }

    private void go() { bot.getCustomGoalProcess().setGoalAndPath(new GoalBlock(lane.x(),lane.y(),lane.z())); }
    /** Going straight up. It chooses its own tools meanwhile. */
    boolean climbing() { return rise!=null; }
    private void walk(boolean on) { mc.options.keyUp.setDown(on); }
    private void dig(boolean on) { bot.getInputOverrideHandler().setInputForceState(Input.CLICK_LEFT,on); }
    private void drop(boolean failed) {
        if (failed) {
            banned.add(lane.key());
            fails++;
        }
        still();
        lane = null;
        aim = null;
        bot.getPathingBehavior().cancelEverything();
    }
    private void still() {
        walk(false);
        dig(false);
    }

    /** False when no tunnel is worth it any more, so the caller finds another way or stops. */
    boolean tick(LocalPlayer p,int left) {
        if (lane==null) {
            if (fails>=4) return false;
            lane = plan(p,Math.max(1,left));
            if (lane==null) return false;
            driving = false;
            waited = off = 0;
            slice = -1;
            skipped.clear();
            // Stairs do not work here. The hammer takes nine blocks at a time, and so the steps with them.
            if (lane.y()>p.getBlockY() && p.onGround()) try { rise = new Climb(mc,p.blockPosition(),lane.y()); }
            catch (IllegalArgumentException e) { rise = null; }  // No blocks to stand on.
            if (rise==null) go();
            log.accept("Mining a tunnel of "+lane.length()+" with "+lane.ores()+" ores from "+lane.x()+" / "+lane.y()+" / "+lane.z());
            return true;
        }
        if (rise!=null) {
            String done = rise.tick(p);
            if (done==null) return true;
            rise.stop();
            rise = null;
            log.accept(done);
            go();
            return true;
        }
        waited++;
        var feet = p.blockPosition();
        if (!driving) {
            int at = lane.along(feet.getX(),feet.getZ());
            if (p.onGround() && feet.getY()==lane.y() && lane.aside(feet.getX(),feet.getZ())==0 && at>=0 && at<=1) {
                bot.getPathingBehavior().cancelEverything();
                bot.getInputOverrideHandler().clearAllKeys();
                driving = true;
                waited = 0;
                return true;
            }
            int far = Math.abs(feet.getX()-lane.x())+Math.abs(feet.getY()-lane.y())+Math.abs(feet.getZ()-lane.z());
            boolean idle = !bot.getPathingBehavior().isPathing() && bot.getPathingBehavior().getInProgress().isEmpty()
                    && !bot.getCustomGoalProcess().isActive();
            if (waited>40 && idle || waited>400+60*far) drop(true);
            return true;
        }
        drive(p,feet);
        return true;
    }

    private void drive(LocalPlayer p,BlockPos feet) {
        int at = lane.along(feet.getX(),feet.getZ());
        if (feet.getY()!=lane.y() || Math.abs(lane.aside(feet.getX(),feet.getZ()))>1) {
            if (++off>20) drop(false);  // Fell into a hole. Plan again from there.
            else still();
            return;
        }
        off = 0;
        if (at>slice) {
            slice = at;
            waited = 0;
        }
        var world = p.level();
        var rock = live(world);
        BlockPos next = null;
        for (int n=Math.max(1,at);n<=Math.min(at+4,lane.length()) && next==null;n++) {
            // Look again before every slice. The hammer may have opened a cave or a spring.
            if (n>at && !Lane.safe(rock,lane.px(n,0),lane.y(),lane.pz(n,0),lane.dx(),lane.dz())) {
                if (n<=at+1) {
                    drop(true);
                    return;
                }
                break;
            }
            next = work(world,n,n>at);
        }
        if (next==null) {
            if (at>=lane.length()) {
                drop(false);
                return;
            }
            dig(false);
            face(p,middle(at+1));
            walk(true);
            if (waited>STALL) drop(true);
            return;
        }
        if (!next.equals(aim)) {
            aim = next;
            dug = 0;
        }
        var eye = p.getEyePosition();
        double gap = eye.distanceTo(Vec3.atCenterOf(next));
        int ahead = lane.along(next.getX(),next.getZ())-at;
        boolean close = gap<3.4 || ahead<=1;
        face(p,Vec3.atCenterOf(next));
        if (!close) {
            dig(false);
            face(p,middle(at+1));
            walk(true);
            if (waited>STALL) drop(true);
            return;
        }
        walk(false);
        boolean hits = mc.hitResult instanceof BlockHitResult hit && hit.getType()==HitResult.Type.BLOCK && inside(hit.getBlockPos());
        dig(hits);
        // A block that will not break, or that cannot be seen from here.
        if (++dug>(hits ? 2*STALL : 20)) {
            if (next.equals(new BlockPos(lane.px(at+1,0),lane.y(),lane.pz(at+1,0)))) drop(true);
            else skipped.add(next);
            aim = null;
            waited = 0;
        }
    }
    private Vec3 middle(int n) { return new Vec3(lane.px(n,0)+.5,lane.y()+1.62,lane.pz(n,0)+.5); }
    private boolean inside(BlockPos pos) {
        int n = lane.along(pos.getX(),pos.getZ());
        return Math.abs(lane.aside(pos.getX(),pos.getZ()))<=1 && pos.getY()>=lane.y() && pos.getY()<=lane.y()+2 && n>=0 && n<=lane.length();
    }
    /** The block to hit in this slice. The one at eye height takes all nine. Null when the slice is done. */
    private BlockPos work(Level world,int n,boolean path) {
        if (path) for (int up=1;up>=0;up--) {
            var cell = new BlockPos(lane.px(n,0),lane.y()+up,lane.pz(n,0));
            if (!world.getBlockState(cell).getCollisionShape(world,cell).isEmpty() && !skipped.contains(cell)) return cell;
        }
        for (int up=2;up>=0;up--) for (int side=-1;side<=1;side++) {
            var cell = new BlockPos(lane.px(n,side),lane.y()+up,lane.pz(n,side));
            if (ores.contains(world.getBlockState(cell).getBlock()) && !skipped.contains(cell)) return cell;
        }
        return null;
    }
    private void face(LocalPlayer p,Vec3 to) {
        var way = to.subtract(p.getEyePosition());
        p.setYRot((float) Math.toDegrees(Math.atan2(-way.x,way.z)));
        p.setXRot((float) -Math.toDegrees(Math.atan2(way.y,Math.hypot(way.x,way.z))));
    }
    void stop() {
        if (rise!=null) rise.stop();
        rise = null;
        still();
    }
}
