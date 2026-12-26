/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import net.minecraft.block.Block;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.init.Blocks;
import net.minecraft.item.ItemStack;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.Vec3;
import net.minecraft.world.World;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.FluidContainerRegistry;
import net.minecraftforge.fluids.IFluidContainerItem;
import java.util.LinkedHashMap;
import java.util.Map;
import static dev.autoplayer.forge.Names.check;

/** Work with buckets in the hand: lava, obsidian for a portal, and tanks that only answer to a right click. */
final class Pails {
    private static final String EMPTY = "minecraft:bucket:0", WATER = "minecraft:water_bucket:0", LAVA = "minecraft:lava_bucket:0";

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        Map<String,Object> done = new LinkedHashMap<>();
        switch (c.action) {
            case "lava": {
                int[] at = lava(p);
                done.put("filled","minecraft:lava_bucket");
                done.put("pos",at);
                return done;
            }
            case "cast":
                cast(p,c.x,c.y,c.z);
                done.put("cast","minecraft:obsidian");
                break;
            case "ignite":
                ignite(p,c.x,c.y,c.z);
                done.put("lit",true);
                break;
            default: return pour(p,c);
        }
        done.put("pos",new int[]{c.x,c.y,c.z});
        return done;
    }
    private static int count(EntityPlayerMP p,String id) {
        int n = 0;
        for (ItemStack s : Names.bag(p)) if (Names.same(s,id)) n += s.stackSize;
        return n;
    }
    private static Vec3 eye(EntityPlayerMP p) { return Vec3.createVectorHelper(p.posX,p.posY+p.getEyeHeight(),p.posZ); }
    private static void use(EntityPlayerMP p,String id,double x,double y,double z) {
        Workshop.equip(p,id);
        Workshop.look(p,x,y,z);
        p.theItemInWorldManager.tryUseItem(p,p.worldObj,p.inventory.getCurrentItem());
    }

    private static int[] lava(EntityPlayerMP p) {
        Workshop.find(p,EMPTY);
        int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY), fz = (int) Math.floor(p.posZ), before = count(p,LAVA);
        for (int dy=3;dy>=-3;dy--) for (int dx=-4;dx<=4;dx++) for (int dz=-4;dz<=4;dz++) {
            int x = fx+dx, y = fy+dy, z = fz+dz;
            if (!p.worldObj.blockExists(x,y,z) || p.worldObj.getBlock(x,y,z)!=Blocks.lava || p.worldObj.getBlockMetadata(x,y,z)!=0) continue;
            Vec3 to = Vec3.createVectorHelper(x+.5,y+.5,z+.5);
            MovingObjectPosition hit = p.worldObj.rayTraceBlocks(eye(p),to,true);
            if (hit==null || hit.blockX!=x || hit.blockY!=y || hit.blockZ!=z || eye(p).distanceTo(to)>4.5) continue;
            use(p,EMPTY,x+.5,y+.5,z+.5);
            check(count(p,LAVA)==before+1,"Bucket did not fill");
            return new int[]{x,y,z};
        }
        throw new IllegalArgumentException("No visible lava source within reach");
    }

    /** Dry ground in sight, so a bucket put on it goes where it should. */
    private static boolean open(EntityPlayerMP p,int x,int y,int z) {
        World w = p.worldObj;
        if (!w.blockExists(x,y,z) || !w.isAirBlock(x,y,z) || !w.isSideSolid(x,y-1,z,ForgeDirection.UP) || w.getTileEntity(x,y-1,z)!=null) return false;
        if (p.boundingBox.intersectsWith(AxisAlignedBB.getBoundingBox(x,y,z,x+1,y+1,z+1))) return false;
        Vec3 to = Vec3.createVectorHelper(x+.5,y-.01,z+.5);
        if (eye(p).distanceTo(to)>4.5) return false;
        MovingObjectPosition hit = w.rayTraceBlocks(eye(p),to);
        return hit!=null && hit.blockX==x && hit.blockY==y-1 && hit.blockZ==z && hit.sideHit==1;
    }
    /** Water beside the spot, lava on it, and the water back in the bucket. All in one tick, so nothing flows. */
    private static void cast(EntityPlayerMP p,int x,int y,int z) {
        World w = p.worldObj;
        Workshop.find(p,WATER);
        Workshop.find(p,LAVA);
        check(!w.provider.isHellWorld,"Water does not stay here");
        check(open(p,x,y,z),"No open ground in sight for the lava");
        for (int s=0;s<4;s++) {
            int a = x+dev.autoplayer.core.World.DX[s], b = z+dev.autoplayer.core.World.DZ[s];
            // The new block must not hide the water, or it could not be taken back.
            if (!open(p,a,y,b) || AxisAlignedBB.getBoundingBox(x,y,z,x+1,y+1,z+1).calculateIntercept(eye(p),Vec3.createVectorHelper(a+.5,y+.8,b+.5))!=null) continue;
            use(p,WATER,a+.5,y-.01,b+.5);
            Block wet = w.getBlock(a,y,b);
            check(wet==Blocks.water || wet==Blocks.flowing_water,"Water did not go where it should");
            try {
                use(p,LAVA,x+.5,y-.01,z+.5);
                check(w.getBlock(x,y,z)==Blocks.obsidian,"The lava did not turn into obsidian");
            } finally { use(p,EMPTY,a+.5,y+.8,b+.5); }
            check(w.isAirBlock(a,y,b),"The water is still there");
            return;
        }
        throw new IllegalArgumentException("No open ground beside it for the water that stays in sight");
    }
    private static void ignite(EntityPlayerMP p,int x,int y,int z) {
        World w = p.worldObj;
        if (w.getBlock(x,y,z)==Blocks.portal) return;
        // Never a fire anywhere else.
        check(w.getBlock(x,y-1,z)==Blocks.obsidian && w.isAirBlock(x,y,z),"Only inside an obsidian frame");
        check(Workshop.reachable(p,x,y-1,z),"The frame must be visible and within reach");
        Workshop.equip(p,"minecraft:flint_and_steel:0");
        Workshop.look(p,x+.5,y,z+.5);
        Workshop.click(p,x,y-1,z,1,.5f,1,.5f,false);
        if (w.getBlock(x,y,z)==Blocks.fire) w.setBlockToAir(x,y,z);
        check(w.getBlock(x,y,z)==Blocks.portal,"The frame did not light. Check that it is complete");
    }

    /** Right clicks with a container, for tanks of Railcraft and others whose walls have no port of their own. */
    private static Map<String,Object> pour(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"Tank must be visible and within reach");
        check(p.worldObj.getTileEntity(c.x,c.y,c.z)!=null,"No tank here");
        ItemStack first = p.inventory.mainInventory[Workshop.find(p,c.block)];
        check(first.getItem() instanceof IFluidContainerItem || FluidContainerRegistry.isContainer(first),"Not a fluid container");
        ForgeDirection side = Workshop.side(c.side);
        int before = count(p,c.block), used = 0;
        String after = "";
        for (int i=0;i<c.count && count(p,c.block)>0;i++) {
            check(p.inventory.getFirstEmptyStack()>=0 || used>0,"Need an empty inventory slot");
            if (p.inventory.getFirstEmptyStack()<0) break;
            ItemStack hand = Workshop.equip(p,c.block), was = hand.copy();
            Workshop.click(p,c.x,c.y,c.z,side.ordinal(),.5f+.5f*side.offsetX,.5f+.5f*side.offsetY,.5f+.5f*side.offsetZ,false);
            boolean screen = p.openContainer!=p.inventoryContainer;
            if (screen) p.closeScreen();
            ItemStack now = p.inventory.getCurrentItem();
            boolean same = now!=null && ItemStack.areItemStacksEqual(now,was);
            if (screen || same) break;
            used++;
            if (now!=null) after = Names.of(now);
        }
        check(used>0,"Fluid transfer refused");
        p.inventoryContainer.detectAndSendChanges();
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("poured",used);
        done.put("left",Math.min(before,count(p,c.block)));
        done.put("container",after);
        done.put("pos",new int[]{c.x,c.y,c.z});
        return done;
    }
}
