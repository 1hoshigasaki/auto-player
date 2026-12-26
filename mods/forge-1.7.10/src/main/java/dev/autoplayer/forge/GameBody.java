/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Body;
import dev.autoplayer.core.Meal;
import dev.autoplayer.core.World;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityClientPlayerMP;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.item.ItemStack;
import net.minecraft.util.MathHelper;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.Vec3;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

/** The player of this client. Presses the same keys and sends the same clicks as a person, at the same speed. */
final class GameBody implements Body {
    private static final Set<String> FILL = new HashSet<>(Arrays.asList("minecraft:cobblestone:0","minecraft:dirt:0","minecraft:netherrack:0"));
    /** Sides of a click: 0 bottom, 1 top, 2 north, 3 south, 4 west, 5 east. A neighbour in the north is clicked on its south side. */
    private static final int[] CLICK = {3,2,5,4,1};
    private static final int LADDER = 3, BLOCK = 7;
    private final Minecraft mc = Minecraft.getMinecraft();
    final EntityClientPlayerMP player;
    private final GameWorld world;
    private int waited;

    GameBody(EntityClientPlayerMP player,GameWorld world) { this.player = player; this.world = world; }

    @Override public double x() { return player.posX; }
    @Override public double y() { return player.boundingBox.minY; }
    @Override public double z() { return player.posZ; }
    @Override public boolean ground() { return player.onGround; }
    @Override public boolean wet() { return player.isInWater(); }
    @Override public boolean climbing() { return player.isOnLadder(); }
    @Override public int air() { return player.getAir(); }
    private Vec3 eye() { return Vec3.createVectorHelper(player.posX,y()+1.62,player.posZ); }

    @Override public void look(double x,double y,double z) {
        double dx = x-player.posX, dy = y-y()-1.62, dz = z-player.posZ;
        player.rotationYaw = (float) Math.toDegrees(Math.atan2(-dx,dz));
        player.rotationPitch = MathHelper.clamp_float((float) -Math.toDegrees(Math.atan2(dy,Math.hypot(dx,dz))),-90,90);
    }
    private static void hold(KeyBinding key,boolean on) { KeyBinding.setKeyBindState(key.getKeyCode(),on); }
    @Override public void keys(boolean forward,boolean jump,boolean sneak) {
        hold(mc.gameSettings.keyBindForward,forward);
        hold(mc.gameSettings.keyBindJump,jump);
        hold(mc.gameSettings.keyBindSneak,sneak);
    }
    @Override public void rest() { hold(mc.gameSettings.keyBindAttack,false); hold(mc.gameSettings.keyBindUseItem,false); }

    /** The point on this block that the eye can see, or null. */
    private Vec3 sight(int x,int y,int z) {
        double[][] spots = {{.5,.5,.5},{.02,.5,.5},{.98,.5,.5},{.5,.02,.5},{.5,.98,.5},{.5,.5,.02},{.5,.5,.98}};
        double reach = mc.playerController.getBlockReachDistance();
        for (double[] s : spots) {
            Vec3 eye = eye(), to = Vec3.createVectorHelper(x+s[0],y+s[1],z+s[2]);
            // A little further than the point, so a point on the face itself still hits.
            Vec3 end = eye.addVector((to.xCoord-eye.xCoord)*1.05,(to.yCoord-eye.yCoord)*1.05,(to.zCoord-eye.zCoord)*1.05);
            MovingObjectPosition hit = world.world.rayTraceBlocks(eye,end);
            if (hit!=null && hit.typeOfHit==MovingObjectPosition.MovingObjectType.BLOCK && hit.blockX==x && hit.blockY==y && hit.blockZ==z
                    && eye().distanceTo(hit.hitVec)<=reach) return to;
        }
        return null;
    }
    @Override public boolean dig(int x,int y,int z,boolean wide) {
        Vec3 spot = sight(x,y,z);
        if (spot==null) return false;
        tool(x,y,z,wide);
        look(spot.xCoord,spot.yCoord,spot.zCoord);
        // The game itself breaks what the crosshair is on while attack is held. It lets go when the window has no focus.
        mc.inGameHasFocus = true;
        hold(mc.gameSettings.keyBindAttack,true);
        return true;
    }

    /** Part of hardness 1 that goes in a tick. Without a fitting tool the block breaks slowly and gives nothing. */
    static double rate(ItemStack tool,Block block,int meta) {
        if (tool==null) return block.getMaterial().isToolNotRequired() ? 1/30.0 : .01;
        boolean fits = block.getMaterial().isToolNotRequired() || tool.func_150998_b(block);
        return tool.getItem().getDigSpeed(tool,block,meta)/(fits ? 30.0 : 100.0);
    }
    private static boolean broad(ItemStack tool) { return Names.broad(tool); }
    private void tool(int x,int y,int z,boolean wide) {
        Block block = world.world.getBlock(x,y,z);
        int meta = world.world.getBlockMetadata(x,y,z), best = -1;
        double most = rate(null,block,meta);
        // A grave opens only to a shovel.
        if (world.grave(x,y,z)) for (int i=0;i<36;i++) {
            ItemStack s = player.inventory.mainInventory[i];
            if (s!=null && s.getItem().getToolClasses(s).contains("shovel")) { take(i,0); return; }
        }
        for (int i=0;i<36;i++) {
            ItemStack tool = player.inventory.mainInventory[i];
            double rate = tool==null || broad(tool)!=wide && broad(tool) ? 0 : rate(tool,block,meta)*(wide && broad(tool) ? 9 : 1);
            if (rate>most) { most = rate; best = i; }
        }
        if (best>=0) take(best,0);
    }
    /** Puts a slot into the hand, over the hotbar when it is deeper in the bag. */
    boolean take(int slot,int home) {
        if (slot<9) { player.inventory.currentItem = slot; return true; }
        if (player.openContainer!=player.inventoryContainer) return false;
        mc.playerController.windowClick(player.inventoryContainer.windowId,slot,home,2,player);
        player.inventory.currentItem = home;
        return true;
    }
    private int find(Set<String> ids) {
        for (int i=0;i<36;i++) {
            ItemStack s = player.inventory.mainInventory[i];
            if (s!=null && ids.contains(Names.of(s))) return i;
        }
        return -1;
    }
    private int count(Set<String> ids) {
        int n = 0;
        for (ItemStack s : Names.bag(player)) if (s!=null && ids.contains(Names.of(s))) n += s.stackSize;
        return n;
    }
    private static final Set<String> RUNGS = new HashSet<>(Arrays.asList("minecraft:ladder:0"));
    @Override public int blocks() { return count(FILL); }
    @Override public int ladders() { return count(RUNGS); }

    private boolean put(int x,int y,int z,int side,int slot,int home) {
        if (slot<0 || !take(slot,home)) return false;
        int nx = x+(side<4 ? World.DX[side] : 0), ny = side==4 ? y-1 : y, nz = z+(side<4 ? World.DZ[side] : 0);
        Vec3 spot = Vec3.createVectorHelper(x+.5+(nx-x)*.5,y+.5+(ny-y)*.5,z+.5+(nz-z)*.5);
        look(spot.xCoord,spot.yCoord,spot.zCoord);
        if (eye().distanceTo(spot)>mc.playerController.getBlockReachDistance()) return false;
        boolean done = mc.playerController.onPlayerRightClick(player,world.world,player.inventory.getCurrentItem(),nx,ny,nz,CLICK[side],spot);
        if (done) player.swingItem();
        return done;
    }
    @Override public int held(String item) { return item.isEmpty() ? blocks() : count(only(item)); }
    private static Set<String> only(String item) { return Collections.singleton(Names.damage(item)<0 ? item+":0" : item); }
    @Override public boolean lay(int x,int y,int z,int side,String item) {
        return item.isEmpty() ? place(x,y,z,side) : put(x,y,z,side,find(only(item)),BLOCK);
    }
    @Override public String sapling() {
        for (ItemStack s : Names.bag(player)) if (s!=null && Names.ore(s).contains("treeSapling")) return Names.of(s);
        return null;
    }
    /** Seeds or sticks in the hand would do something else to the plant, so the hand has to be empty. */
    @Override public boolean use(int x,int y,int z) {
        if (world.crop(x,y,z)==0) return false;
        Vec3 spot = sight(x,y,z);
        int free = -1;
        for (int i=0;i<36 && free<0;i++) if (player.inventory.mainInventory[i]==null) free = i;
        if (spot==null || free<0 || !take(free,BLOCK)) return false;
        look(spot.xCoord,spot.yCoord,spot.zCoord);
        boolean done = mc.playerController.onPlayerRightClick(player,world.world,null,x,y,z,1,spot);
        if (done) player.swingItem();
        return done;
    }
    @Override public boolean apply(int x,int y,int z,String item) {
        Vec3 spot = sight(x,y,z);
        if (spot==null || !hold(item)) return false;
        look(spot.xCoord,spot.yCoord,spot.zCoord);
        boolean done = mc.playerController.onPlayerRightClick(player,world.world,player.inventory.getCurrentItem(),x,y,z,1,spot);
        if (done) player.swingItem();
        return done;
    }
    @Override public boolean hold(String item) { int slot = find(only(item)); return slot>=0 && take(slot,BLOCK); }
    @Override public int hunger() { return player.getFoodStats().getFoodLevel(); }
    @Override public List<Meal.Food> foods() {
        List<Meal.Food> all = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (ItemStack s : Names.bag(player)) if (s!=null && seen.add(Names.of(s))) {
            Meal.Food food = Foods.of(player,s);
            if (food!=null) all.add(food);
        }
        return all;
    }
    /** The game drops the food when the use key is up. With the key down and nothing to eat it would click on blocks, so press it only while eating. */
    @Override public boolean eat(String item) {
        if (!hold(item)) return false;
        if (!player.isUsingItem()) mc.playerController.sendUseItem(player,world.world,player.inventory.getCurrentItem());
        hold(mc.gameSettings.keyBindUseItem,player.isUsingItem());
        return player.isUsingItem();
    }
    @Override public boolean place(int x,int y,int z,int side) { return put(x,y,z,side,find(FILL),BLOCK); }
    @Override public boolean ladder(int x,int y,int z,int wall) { return put(x,y,z,wall,find(RUNGS),LADDER); }

    @Override public boolean wide() {
        for (ItemStack s : Names.bag(player)) if (broad(s)) return true;
        return false;
    }
    @Override public boolean harvests(int x,int y,int z) {
        Block block = world.world.getBlock(x,y,z);
        if (block.getMaterial().isToolNotRequired()) return true;
        for (ItemStack s : Names.bag(player))
            if (s!=null && net.minecraftforge.common.ForgeHooks.canToolHarvestBlock(block,world.world.getBlockMetadata(x,y,z),s)) return true;
        return false;
    }
    @Override public int free() {
        int n = 0;
        for (ItemStack s : Names.bag(player)) if (s==null) n++;
        return n;
    }
    @Override public Map<String,Integer> bag() {
        Map<String,Integer> all = new TreeMap<>();
        for (ItemStack s : Names.bag(player)) if (s!=null) all.merge(Names.of(s),s.stackSize,Integer::sum);
        return all;
    }
    @Override public int[] drop() {
        EntityItem best = null;
        double least = Double.MAX_VALUE;
        for (Object o : world.world.getEntitiesWithinAABB(EntityItem.class,player.boundingBox.expand(8,3,8))) {
            EntityItem e = (EntityItem) o;
            if (e.isDead || FILL.contains(Names.of(e.getEntityItem()))) continue;
            double gap = player.getDistanceSqToEntity(e);
            if (gap<least) { least = gap; best = e; }
        }
        return best==null ? null : new int[]{MathHelper.floor_double(best.posX),MathHelper.floor_double(best.posY),MathHelper.floor_double(best.posZ)};
    }
}
