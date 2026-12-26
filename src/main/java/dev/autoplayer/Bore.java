package dev.autoplayer;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.commands.arguments.EntityAnchorArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import static dev.autoplayer.Workshop.check;

/** Digs out one block from where the player stands. Baritone never breaks a block that touches a liquid. */
final class Bore {
    private final Minecraft mc;
    private final BlockPos target;
    private int ticks;

    Bore(Minecraft mc,BlockPos target) {
        this.mc = mc;
        this.target = target;
        var state = mc.level.getBlockState(target);
        check(mc.player.canReach(target,0),"That block is out of reach");
        check(state.isAir() || !state.hasBlockEntity() && state.getFluidState().isEmpty() && state.getDestroySpeed(mc.level,target)>=0,
                "Only plain blocks can be dug out");
    }

    /** Returns a message when finished. */
    String tick(LocalPlayer p) {
        var state = mc.level.getBlockState(target);
        if (state.isAir() || !state.getFluidState().isEmpty()) return "Dug it out";
        if (++ticks>300) return "Could not dig out "+target.toShortString();
        var grip = Tools.plain(p,state);
        if (grip.slot()>=0) p.getInventory().selected = grip.slot();
        Dive.keys(mc,false,false,grip.single());  // Sneaking keeps a hammer to this one block.
        aim(p);
        Dive.dig(mc.hitResult instanceof BlockHitResult hit && hit.getType()==HitResult.Type.BLOCK && hit.getBlockPos().equals(target));
        return null;
    }
    /** The nearest part of the block that is in sight, because an edge of the floor may hide its middle. */
    private void aim(LocalPlayer p) {
        var eye = p.getEyePosition();
        Vec3 best = null;
        for (int i=0;i<27;i++) {
            var spot = Vec3.atLowerCornerOf(target).add(.5+.4*(i%3-1),.5+.4*(i/3%3-1),.5+.4*(i/9-1));
            var hit = mc.level.clip(new ClipContext(eye,spot,ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,p));
            if (hit.getBlockPos().equals(target) && (best==null || eye.distanceToSqr(spot)<eye.distanceToSqr(best))) best = spot;
        }
        if (best==null) best = Vec3.atCenterOf(target);
        p.lookAt(EntityAnchorArgument.Anchor.EYES,best);
    }
    void stop() {
        Dive.dig(false);
        Dive.keys(mc,false,false,false);
    }
}
