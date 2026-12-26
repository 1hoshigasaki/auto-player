package dev.autoplayer.forge;

import dev.autoplayer.core.Use;
import net.minecraft.client.Minecraft;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityList;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.Vec3;
import net.minecraftforge.common.util.ForgeDirection;
import java.util.Locale;
import java.util.Map;

/** Right clicks of this client, in the same order as the mouse button: the creature or the block first, then the item itself. */
final class Grip implements Use.Hand {
    /** A hand reaches 3 blocks to a creature. A scanner sees 10, so further away only the item itself is used. */
    private static final double TOUCH = 3, SCAN = 9.5;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final GameBody body;
    private Entity target;
    private Vec3 spot;
    Grip(GameBody body) { this.body = body; }

    @Override public boolean hold(String item) { return body.hold(item); }
    @Override public double health() { return body.player.getHealth(); }
    @Override public Map<String,Integer> bag() { return body.bag(); }
    @Override public boolean using() { return body.player.isUsingItem(); }
    private Vec3 eye() { return Vec3.createVectorHelper(body.x(),body.y()+1.62,body.z()); }
    private void aim() {
        if (target!=null) body.look(target.posX,(target.boundingBox.minY+target.boundingBox.maxY)/2,target.posZ);
        else if (spot!=null) body.look(spot.xCoord,spot.yCoord,spot.zCoord);
    }
    private void item() { if (body.player.inventory.getCurrentItem()!=null) mc.playerController.sendUseItem(body.player,mc.theWorld,body.player.inventory.getCurrentItem()); }

    @Override public boolean block(int x,int y,int z,String side) {
        ForgeDirection d = ForgeDirection.valueOf(side.toUpperCase(Locale.ROOT));
        for (double[] off : new double[][]{{0,0},{.3,0},{-.3,0},{0,.3},{0,-.3}}) {
            double a = d.offsetX==0 ? off[0] : 0, b = d.offsetY==0 ? d.offsetX==0 ? off[1] : off[0] : 0, c = d.offsetZ==0 ? off[1] : 0;
            Vec3 to = Vec3.createVectorHelper(x+.5+.5*d.offsetX+a,y+.5+.5*d.offsetY+b,z+.5+.5*d.offsetZ+c), eye = eye();
            // Half a block further, because an altar or a pedestal ends below the full face.
            Vec3 end = eye.addVector((to.xCoord-eye.xCoord)*1.2,(to.yCoord-eye.yCoord)*1.2,(to.zCoord-eye.zCoord)*1.2);
            MovingObjectPosition hit = mc.theWorld.rayTraceBlocks(eye,end);
            if (hit==null || hit.blockX!=x || hit.blockY!=y || hit.blockZ!=z || hit.sideHit!=d.ordinal() || eye().distanceTo(hit.hitVec)>mc.playerController.getBlockReachDistance()) continue;
            target = null;
            spot = hit.hitVec;
            aim();
            if (mc.playerController.onPlayerRightClick(body.player,mc.theWorld,body.player.inventory.getCurrentItem(),x,y,z,hit.sideHit,hit.hitVec)) body.player.swingItem();
            else item();
            return true;
        }
        return false;
    }
    /** Never a player, so nobody turns a knife on another bot. */
    @Override public boolean creature(String name) {
        Entity best = null;
        double least = SCAN;
        for (Object o : mc.theWorld.getEntitiesWithinAABBExcludingEntity(body.player,body.player.boundingBox.expand(SCAN,SCAN,SCAN))) {
            Entity e = (Entity) o;
            if (e.isDead || e instanceof EntityPlayer || !named(e,name) || !body.player.canEntityBeSeen(e)) continue;
            double gap = body.player.getDistanceToEntity(e);
            if (gap<least) { least = gap; best = e; }
        }
        if (best==null) return false;
        target = best;
        aim();
        Vec3 middle = Vec3.createVectorHelper(best.posX,(best.boundingBox.minY+best.boundingBox.maxY)/2,best.posZ);
        MovingObjectPosition hit = best.boundingBox.expand(best.getCollisionBorderSize(),best.getCollisionBorderSize(),best.getCollisionBorderSize()).calculateIntercept(eye(),middle);
        if (hit!=null && eye().distanceTo(hit.hitVec)<=TOUCH && mc.playerController.interactWithEntitySendPacket(body.player,best)) return true;
        item();
        return true;
    }
    private static boolean named(Entity e,String name) {
        String kind = EntityList.getEntityString(e);
        return name.equalsIgnoreCase(kind) || kind!=null && name.equalsIgnoreCase(kind.substring(kind.lastIndexOf('.')+1)) || name.equalsIgnoreCase(e.getCommandSenderName());
    }
    @Override public void air() { target = null; spot = null; item(); }
    @Override public void press(boolean on) {
        if (on) aim();
        KeyBinding.setKeyBindState(mc.gameSettings.keyBindUseItem.getKeyCode(),on);
    }
    @Override public void sneak(boolean on) { body.keys(false,false,on); }
}
