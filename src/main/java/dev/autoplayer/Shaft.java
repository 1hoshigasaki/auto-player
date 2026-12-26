package dev.autoplayer;

import baritone.api.BaritoneAPI;
import baritone.api.IBaritone;
import baritone.api.utils.input.Input;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.Workshop.check;

/**
 * A one block wide shaft with a ladder. One block out, one ladder in, so the player never drops more than a block.
 * The whole column is checked first. Baritone climbs the finished ladder by itself.
 */
final class Shaft {
    private static final int REACH = 6;
    private final Minecraft mc;
    private final IBaritone bot = BaritoneAPI.getProvider().getPrimaryBaritone();
    private final Direction wall;
    private final int top, bottom, x, z;
    private int level, waited;

    Shaft(Minecraft mc,BlockPos top,int bottom) {
        this.mc = mc;
        this.bottom = bottom;
        x = top.getX();
        z = top.getZ();
        this.top = level = top.getY();
        wall = side(mc.level,top,bottom);
        check(level>bottom,"The shaft must go down");
        check(wall!=null,"This column has a cave, fluid, machine or loose wall");
        check(mc.player.getInventory().countItem(Items.LADDER)>=level-bottom,"Need "+(level-bottom)+" ladders");
        check(ladders()>=0,"Put ladders in the hotbar first");
    }

    /** Nothing but air, water and trees above. A client only knows the height map that counts leaves. */
    static boolean open(Level world,BlockPos pos) {
        var cell = new BlockPos.MutableBlockPos(pos.getX(),world.getHeight(Heightmap.Types.WORLD_SURFACE,pos.getX(),pos.getZ()),pos.getZ());
        while (cell.getY()>pos.getY()+1) {
            var state = world.getBlockState(cell.move(Direction.DOWN));
            if (!state.is(BlockTags.LEAVES) && !state.is(BlockTags.LOGS) && !state.getCollisionShape(world,cell).isEmpty()) return false;
        }
        return true;
    }

    /** Best column near a point, going no deeper than asked. Reads loaded client chunks only. */
    static Map<String,Object> probe(Level world,int x,int y,int z) {
        BlockPos best = null;
        int lowest = 0, gap = 0;
        for (int dx=-REACH;dx<=REACH;dx++) for (int dz=-REACH;dz<=REACH;dz++) {
            if (!world.hasChunk((x+dx)>>4,(z+dz)>>4)) continue;
            var top = new BlockPos(x+dx,world.getHeight(Heightmap.Types.WORLD_SURFACE,x+dx,z+dz),z+dz);
            var soil = world.getBlockState(top.below());
            if (soil.is(BlockTags.LEAVES) || soil.is(BlockTags.LOGS) || !soil.isFaceSturdy(world,top.below(),Direction.UP)
                    || taken(world,top)) continue;
            for (var side : Direction.Plane.HORIZONTAL) {
                int depth = top.getY()-clearTo(world,top,y,side,true), far = dx*dx+dz*dz;
                if (best==null || depth>lowest || depth==lowest && far<gap) {
                    best = top;
                    lowest = depth;
                    gap = far;
                }
            }
        }
        check(best!=null && lowest>0,"No safe place for a shaft here");
        return Map.of("top",Workshop.xyz(best),"bottom",List.of(best.getX(),best.getY()-lowest,best.getZ()));
    }

    /** Keep away from machines and from the walls of another shaft. */
    private static boolean taken(Level world,BlockPos pos) {
        for (var p : BlockPos.betweenClosed(pos.offset(-3,-2,-3),pos.offset(3,2,3)))
            if (world.getBlockState(p).hasBlockEntity() || world.getBlockState(p).is(Blocks.CRAFTING_TABLE)
                    || world.getBlockState(p).is(Blocks.LADDER)) return true;
        return false;
    }
    private static Direction side(Level world,BlockPos top,int bottom) {
        for (var side : Direction.Plane.HORIZONTAL) if (clearTo(world,top,bottom,side,true)<=bottom) return side;
        return null;
    }
    /** Lowest standing height that is safe to dig to with ladders on this side. */
    private static int clearTo(Level world,BlockPos top,int bottom,Direction side,boolean first) {
        int y = top.getY();
        while (y>bottom) {
            var cell = new BlockPos(top.getX(),y-1,top.getZ());
            if (world.isOutsideBuildHeight(cell.below()) || !solid(world,cell) || !solid(world,cell.below())) break;
            var back = cell.relative(side);
            if (!solid(world,back) || !world.getBlockState(back).isFaceSturdy(world,back,side.getOpposite())
                    || world.getBlockState(back).getBlock() instanceof FallingBlock) break;
            // The player leans on the opposite wall while the first ladder goes in.
            if (first && y==top.getY() && !solid(world,cell.relative(side.getOpposite()))) break;
            boolean dry = world.getFluidState(cell.below(2)).isEmpty();
            for (var d : Direction.Plane.HORIZONTAL) dry &= world.getFluidState(cell.relative(d)).isEmpty()
                    && world.getFluidState(cell.below().relative(d)).isEmpty();
            if (!dry) break;
            y--;
        }
        return y;
    }
    /** The surface above a spot when a ladder can go down to it without leaning on the wall towards the tunnel, else null. */
    static BlockPos column(Level world,BlockPos bottom,Direction tunnel) {
        int x = bottom.getX(), z = bottom.getZ();
        if (!world.hasChunk(x>>4,z>>4)) return null;
        var top = new BlockPos(x,world.getHeight(Heightmap.Types.WORLD_SURFACE,x,z),z);
        var soil = world.getBlockState(top.below());
        if (top.getY()<=bottom.getY() || soil.is(BlockTags.LEAVES) || soil.is(BlockTags.LOGS)
                || !soil.isFaceSturdy(world,top.below(),Direction.UP) || taken(world,top)) return null;
        var wall = side(world,top,bottom.getY());
        return wall==null || wall==tunnel ? null : top;
    }
    static boolean solid(Level world,BlockPos pos) {
        var state = world.getBlockState(pos);
        return !state.isAir() && state.getFluidState().isEmpty() && !state.hasBlockEntity()
                && state.getDestroySpeed(world,pos)>=0 && !state.getCollisionShape(world,pos).isEmpty();
    }

    private int ladders() {
        for (int i=0;i<9;i++) if (mc.player.getInventory().getItem(i).is(Items.LADDER)) return i;
        // A deep shaft takes more than one stack. Fetch the next one from the bag.
        for (int i=9;i<36;i++) if (mc.player.getInventory().getItem(i).is(Items.LADDER) && mc.player.containerMenu==mc.player.inventoryMenu) {
            mc.gameMode.handleInventoryMouseClick(mc.player.inventoryMenu.containerId,i,3,net.minecraft.world.inventory.ClickType.SWAP,mc.player);
            return 3;
        }
        return -1;
    }
    private void dig(boolean on) { bot.getInputOverrideHandler().setInputForceState(Input.CLICK_LEFT,on); }
    private void lean(boolean on) { mc.options.keyUp.setDown(on); }

    /** Returns a message when finished, successfully or not. */
    String tick(LocalPlayer p) {
        if (p.getBlockX()!=x || p.getBlockZ()!=z) return "Left the shaft column at "+p.getBlockY();
        if (++waited>400) return "Shaft is stuck at "+level;
        if (p.getBlockY()>level || !p.onGround() && !p.onClimbable()) {
            dig(false);
            return null;  // Still on the way down.
        }
        // Soft ground can give way one block further than planned. The missing ladder still goes in from below.
        if (p.getBlockY()<level) {
            if (p.getBlockY()<level-2 || p.getBlockY()<bottom) return "Fell to "+p.getBlockY();
            level = p.getBlockY();
            waited = 0;
        }
        if (level==top) {
            if (!centered(p)) return null;
        } else for (int y=Math.min(top-1,level+2);y>=level;y--) {
            var cell = new BlockPos(x,y,z);
            if (!p.level().getBlockState(cell).is(Blocks.LADDER)) return ladder(p,cell);
        }
        still();
        if (level<=bottom) return "Shaft finished at "+level;
        var floor = new BlockPos(x,level-1,z);
        var state = p.level().getBlockState(floor);
        if (state.isAir()) {
            dig(false);
            level--;
            waited = 0;
            return null;
        }
        // Things can change while digging, so look again before every block.
        if (clearTo(p.level(),floor.above(),level-1,wall,level==top)>=level) return "The next block is no longer safe at "+level;
        var grip = Tools.plain(p,state);
        if (grip.slot()>=0) p.getInventory().selected = grip.slot();
        mc.options.keyShift.setDown(grip.single());
        dig(p.getXRot()>89);
        p.setXRot(90);
        return null;
    }

    /** Sneak to the middle of the first block, so the player drops into the hole instead of standing on its edge. */
    private boolean centered(LocalPlayer p) {
        double dx = x+.5-p.getX(), dz = z+.5-p.getZ();
        if (Math.max(Math.abs(dx),Math.abs(dz))<.12) return true;
        dig(false);
        p.setYRot((float) Math.toDegrees(Math.atan2(-dx,dz)));
        mc.options.keyShift.setDown(true);
        lean(true);
        return false;
    }
    private void still() {
        lean(false);
        mc.options.keyShift.setDown(false);
    }

    private String ladder(LocalPlayer p,BlockPos cell) {
        dig(false);
        mc.options.keyShift.setDown(false);
        var away = wall.getOpposite();
        double clearance = (p.getX()-x-.5)*away.getStepX()+(p.getZ()-z-.5)*away.getStepZ();
        // A ladder is three pixels thick and does not go in where the player stands.
        if (clearance<.08) {
            p.setYRot(away.toYRot());
            lean(true);
            return null;
        }
        lean(false);
        if (waited%5!=0) return null;  // Give the server time to answer the last attempt.
        int slot = ladders();
        if (slot<0) return "Out of ladders at "+level;
        p.getInventory().selected = slot;
        var back = cell.relative(wall);
        var spot = Vec3.atCenterOf(cell).add(wall.getStepX()*.5,0,wall.getStepZ()*.5);
        mc.gameMode.useItemOn(p,InteractionHand.MAIN_HAND,new BlockHitResult(spot,away,back,false));
        p.swing(InteractionHand.MAIN_HAND);
        return null;
    }
    void stop() {
        dig(false);
        lean(false);
        mc.options.keyShift.setDown(false);
    }
}
