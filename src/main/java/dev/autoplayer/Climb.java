package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.IBaritone;
import baritone.api.utils.input.Input;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import java.util.Set;
import static dev.autoplayer.Workshop.check;

/** Straight up by jumping and placing a block underneath. Also works in the flowing water that Baritone will not touch. */
final class Climb implements Escape {
    static final Set<Item> BLOCKS = Set.of(Items.DIRT,Items.COBBLESTONE,Items.COBBLED_DEEPSLATE,Items.ANDESITE,Items.GRANITE,Items.DIORITE);
    private final Minecraft mc;
    private final IBaritone bot = BaritoneAPI.getProvider().getPrimaryBaritone();
    private final int x, z, target;
    private int base, waited, paused;

    Climb(Minecraft mc,BlockPos feet,int target) {
        this(mc,feet,target,false);
    }
    /** An emergency climb starts without blocks too, because swimming up needs none. */
    Climb(Minecraft mc,BlockPos feet,int target,boolean emergency) {
        this.mc = mc;
        this.target = target;
        x = feet.getX();
        z = feet.getZ();
        base = feet.getY();
        check(target>base && target<=base+64,"Climb between 1 and 64 blocks");
        check(emergency || blocks()>=0,"Put dirt or cobblestone in the hotbar first");
    }
    private int blocks() {
        for (int i=0;i<9;i++) if (BLOCKS.contains(mc.player.getInventory().getItem(i).getItem())) return i;
        for (int i=9;i<36;i++) if (BLOCKS.contains(mc.player.getInventory().getItem(i).getItem())
                && mc.player.containerMenu==mc.player.inventoryMenu) {
            mc.gameMode.handleInventoryMouseClick(mc.player.inventoryMenu.containerId,i,7,net.minecraft.world.inventory.ClickType.SWAP,mc.player);
            return 7;
        }
        return -1;
    }
    private void dig(boolean on) { bot.getInputOverrideHandler().setInputForceState(Input.CLICK_LEFT,on); }

    /** Ground close below. Then blocks can lift the player over the bank, which swimming cannot. */
    private static boolean shallow(LocalPlayer p) {
        for (int down=1;down<=3;down++) {
            var at = p.blockPosition().below(down);
            if (p.level().getBlockState(at).isFaceSturdy(p.level(),at,Direction.UP)) return true;
        }
        return false;
    }

    /** Returns a message when finished, successfully or not. */
    public String tick(LocalPlayer p) {
        if (Math.abs(p.getBlockX()-x)>1 || Math.abs(p.getBlockZ()-z)>1) return "Left the column at "+p.getBlockY();
        if (++waited>800) return String.format(java.util.Locale.ROOT,"Climb is stuck at %.2f / %.2f / %.2f. Ground %s, water %s, breaking %s",
                p.getX(),p.getY(),p.getZ(),p.onGround(),p.isInWater(),mc.gameMode.isDestroying());
        if (p.onGround() && p.getBlockY()>=target) return "Climbed to "+p.getBlockY();
        // Nothing to stand on in a river or lake. Swimming on top is as good, because Baritone can leave from there.
        if (waited>(shallow(p) ? 500 : 60) && !p.onGround() && !p.isUnderWater() && p.level().canSeeSky(p.blockPosition().above())
                && (p.isInWater() || !p.level().getFluidState(p.blockPosition().below()).isEmpty()))
            return "Climbed to the water surface at "+p.getBlockY();
        // Water pushes sideways. Keep leaning back to the middle.
        double dx = x+.5-p.getX(), dz = z+.5-p.getZ();
        boolean off = Math.max(Math.abs(dx),Math.abs(dz))>.15;
        if (off) p.setYRot((float) Math.toDegrees(Math.atan2(-dx,dz)));
        mc.options.keyUp.setDown(off);
        mc.options.keyShift.setDown(false);
        if (p.getBlockX()!=x || p.getBlockZ()!=z) return null;
        if (p.onGround()) base = p.getBlockY();
        else if (p.isInWater()) base = Math.max(base,p.getBlockY());
        var level = p.level();
        for (int up=1;up<=2;up++) {
            var cell = new BlockPos(x,base+up,z);
            var state = level.getBlockState(cell);
            if (state.getCollisionShape(level,cell).isEmpty()) continue;
            if (state.hasBlockEntity() || state.getDestroySpeed(level,cell)<0) return "Cannot dig through the ceiling at "+cell.getY();
            for (var side : Direction.values()) if (side!=Direction.DOWN && level.getFluidState(cell.relative(side)).is(FluidTags.LAVA))
                return "Lava above at "+cell.getY();
            var grip = Tools.plain(p,state);
            if (grip.slot()>=0) p.getInventory().selected = grip.slot();
            mc.options.keyJump.setDown(false);
            mc.options.keyUp.setDown(false);  // Moving would restart the break.
            mc.options.keyShift.setDown(grip.single());
            p.setXRot(-90);
            dig(mc.hitResult instanceof BlockHitResult hit && hit.getBlockPos().equals(cell));
            return null;
        }
        dig(false);
        mc.options.keyJump.setDown(true);
        var spot = new BlockPos(x,p.getBlockY()-1,z);
        var below = spot.below();
        if (paused>0) paused--;
        if (p.onGround() || paused>0 || !level.getBlockState(spot).canBeReplaced()
                || !level.getBlockState(below).isFaceSturdy(level,below,Direction.UP)) return null;
        int slot = blocks();
        if (slot<0) return "Out of blocks at "+p.getBlockY();
        p.getInventory().selected = slot;
        p.setXRot(90);
        mc.gameMode.useItemOn(p,InteractionHand.MAIN_HAND,new BlockHitResult(Vec3.atBottomCenterOf(spot),Direction.UP,below,false));
        p.swing(InteractionHand.MAIN_HAND);
        paused = 4;  // Give the server time to answer.
        if (!level.getBlockState(spot).canBeReplaced()) {
            base = spot.getY()+1;
            waited = 0;
        }
        return null;
    }
    public void stop() {
        dig(false);
        mc.options.keyUp.setDown(false);
        mc.options.keyJump.setDown(false);
        mc.options.keyShift.setDown(false);
    }
}
