/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Fight;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityList;
import net.minecraft.entity.EntityLivingBase;
import net.minecraft.entity.SharedMonsterAttributes;
import net.minecraft.entity.ai.attributes.AttributeModifier;
import net.minecraft.entity.monster.EntityCreeper;
import net.minecraft.entity.monster.IMob;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.ItemBow;
import net.minecraft.item.ItemStack;
import net.minecraft.util.MathHelper;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/** Hits, shots and steps of this client, at the speed of a player and only as far as the hand reaches. */
final class Duel implements Fight.Arena {
    private static final int DRAW = 22;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final GameBody body;
    private int drawn;
    Duel(GameBody body) { this.body = body; }

    static String name(Entity e) {
        String kind = EntityList.getEntityString(e);
        return kind==null ? e.getCommandSenderName() : kind;
    }
    private static boolean named(Entity e,String name) {
        String kind = name(e);
        return name.equalsIgnoreCase(kind) || name.equalsIgnoreCase(kind.substring(kind.lastIndexOf('.')+1)) || name.equalsIgnoreCase(e.getCommandSenderName());
    }
    private double gap(Entity e) {
        // To the nearest point of its body, as the game counts the reach.
        double x = body.x(), y = body.y()+1.62, z = body.z();
        double dx = Math.max(0,Math.max(e.boundingBox.minX-x,x-e.boundingBox.maxX)), dy = Math.max(0,Math.max(e.boundingBox.minY-y,y-e.boundingBox.maxY)), dz = Math.max(0,Math.max(e.boundingBox.minZ-z,z-e.boundingBox.maxZ));
        return Math.sqrt(dx*dx+dy*dy+dz*dz);
    }
    @Override public List<Fight.Foe> foes(String name,double range) {
        List<Fight.Foe> all = new ArrayList<>();
        for (Object o : mc.theWorld.getEntitiesWithinAABBExcludingEntity(body.player,body.player.boundingBox.expand(range,range,range))) {
            if (!(o instanceof EntityLivingBase) || o instanceof EntityPlayer) continue;
            EntityLivingBase e = (EntityLivingBase) o;
            if (name.isEmpty() ? !(e instanceof IMob) : !named(e,name)) continue;
            double gap = gap(e);
            if (gap>range || e.isDead && e.getHealth()>0) continue;
            all.add(new Fight.Foe(e.getEntityId(),name(e),gap,e.getHealth(),e.getMaxHealth(),body.player.canEntityBeSeen(e),e instanceof EntityCreeper && ((EntityCreeper) e).getCreeperState()>0));
        }
        all.sort(Comparator.comparingDouble(f -> f.gap));
        return all;
    }
    @Override public double health() { return body.player.getHealth(); }
    @Override public double most() { return body.player.getMaxHealth(); }
    @Override public boolean arm(String item) {
        if (!item.isEmpty()) {
            ItemStack now = body.player.inventory.getCurrentItem();
            return !Tools.broken(now) && Names.same(now,item) || body.hold(item) && !Tools.broken(body.player.inventory.getCurrentItem());
        }
        int best = -1;
        double most = 2;
        for (int i=0;i<36;i++) {
            double n = damage(body.player.inventory.mainInventory[i]);
            if (n>most || n==most && i==body.player.inventory.currentItem) { most = n; best = i; }
        }
        return best>=0 && body.take(best,0);
    }
    /** What a hit does. Nothing for a tool that is broken. */
    static double damage(ItemStack s) {
        if (s==null || s.getItem()==null || Tools.broken(s)) return 0;
        if (Tools.is(s)) return Tools.attack(s);
        double n = 1;
        for (Object o : s.getAttributeModifiers().get(SharedMonsterAttributes.attackDamage.getAttributeUnlocalizedName())) if (((AttributeModifier) o).getOperation()==0) n += ((AttributeModifier) o).getAmount();
        return n;
    }
    private static boolean crossbow(ItemStack s) { return s!=null && s.getItem().getClass().getSimpleName().equals("Crossbow"); }
    @Override public boolean ranged() {
        ItemStack s = body.player.inventory.getCurrentItem();
        return s!=null && (crossbow(s) || s.getItem() instanceof ItemBow || s.getItem().getClass().getSimpleName().endsWith("Bow"));
    }
    private void use(boolean on) { KeyBinding.setKeyBindState(mc.gameSettings.keyBindUseItem.getKeyCode(),on); }
    @Override public void shoot(Fight.Foe foe) {
        Entity e = mc.theWorld.getEntityByID(foe.id);
        if (e==null) return;
        // An arrow falls on its way, about a block on twenty.
        body.look(e.posX,(e.boundingBox.minY+e.boundingBox.maxY)/2+foe.gap*foe.gap*.0025,e.posZ);
        ItemStack s = body.player.inventory.getCurrentItem();
        drawn++;
        if (crossbow(s)) {
            // The same click loads it and shoots. It loads by itself once it has begun.
            if (drawn%5==0) mc.playerController.sendUseItem(body.player,mc.theWorld,s);
            return;
        }
        if (!body.player.isUsingItem()) { drawn = 0; mc.playerController.sendUseItem(body.player,mc.theWorld,s); }
        // Without the key the game lets go of the string by itself.
        use(body.player.isUsingItem() && drawn<DRAW);
    }
    @Override public void face(Fight.Foe foe) {
        Entity e = mc.theWorld.getEntityByID(foe.id);
        if (e!=null) body.look(e.posX,(e.boundingBox.minY+e.boundingBox.maxY)/2,e.posZ);
    }
    @Override public void hit(Fight.Foe foe) {
        Entity e = mc.theWorld.getEntityByID(foe.id);
        if (e==null) return;
        body.player.swingItem();
        mc.playerController.attackEntity(body.player,e);
    }
    @Override public void step(Fight.Foe foe,boolean away) {
        Entity e = mc.theWorld.getEntityByID(foe.id);
        if (e==null) { still(); return; }
        double dx = e.posX-body.x(), dz = e.posZ-body.z(), far = Math.max(.01,Math.hypot(dx,dz));
        if (away) { dx = -dx; dz = -dz; }
        int x = MathHelper.floor_double(body.x()+dx/far), y = MathHelper.floor_double(body.y()+.2), z = MathHelper.floor_double(body.z()+dz/far);
        if (away) body.look(body.x()+dx*4,body.y()+1.62,body.z()+dz*4);
        boolean wall = solid(x,y,z), floor = false;
        for (int d=0;d<=2;d++) if (hazard(x,y-d,z)) { still(); return; } else if (solid(x,y-1-d,z)) { floor = true; break; }
        if (!wall && !floor || wall && (solid(x,y+1,z) || solid(x,y+2,z))) { still(); return; }
        body.keys(true,wall && body.ground(),false);
    }
    private boolean solid(int x,int y,int z) { Block b = mc.theWorld.getBlock(x,y,z); return b.getMaterial().blocksMovement(); }
    private boolean hazard(int x,int y,int z) {
        net.minecraft.block.material.Material m = mc.theWorld.getBlock(x,y,z).getMaterial();
        return m==net.minecraft.block.material.Material.lava || m==net.minecraft.block.material.Material.fire || m==net.minecraft.block.material.Material.cactus;
    }
    @Override public void still() { body.keys(false,false,false); if (!ranged()) use(false); }
}
