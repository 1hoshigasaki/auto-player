package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.Errand;
import dev.autoplayer.core.Flight;
import dev.autoplayer.core.Landing;
import micdoodle8.mods.galacticraft.api.galaxies.CelestialBody;
import micdoodle8.mods.galacticraft.api.galaxies.Satellite;
import micdoodle8.mods.galacticraft.api.prefab.entity.EntitySpaceshipBase;
import micdoodle8.mods.galacticraft.core.client.gui.screen.GuiCelestialSelection;
import micdoodle8.mods.galacticraft.core.entities.EntityLander;
import micdoodle8.mods.galacticraft.core.entities.EntityLanderBase;
import net.minecraft.client.Minecraft;
import net.minecraft.entity.Entity;
import net.minecraft.util.MathHelper;
import net.minecraft.world.chunk.EmptyChunk;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Galacticraft on the client: the rocket, the screen with the planets and the lander. Loaded only when the mod is there. */
final class Pilotage implements Flight.Ship, Landing.Lander {
    private final Minecraft mc = Minecraft.getMinecraft();
    private final GameBody body;
    Pilotage(GameBody body) { this.body = body; }

    /** In something that flies, or at the screen after it. */
    static boolean flying(GameBody body) {
        return body.player.ridingEntity instanceof EntitySpaceshipBase || body.player.ridingEntity instanceof EntityLanderBase || Minecraft.getMinecraft().currentScreen instanceof GuiCelestialSelection;
    }
    static boolean landing(GameBody body) { return body.player.ridingEntity instanceof EntityLanderBase; }

    static boolean falling(GameBody body) { return landing(body) && !body.player.ridingEntity.onGround; }
    static Errand of(GameBody body,Errand.Ask ask,Command c) {
        Pilotage seat = new Pilotage(body);
        return c.action.equals("launch") ? new Flight(seat,ask,c) : new Landing(seat,ask,c);
    }

    private EntitySpaceshipBase ship() { return body.player.ridingEntity instanceof EntitySpaceshipBase ? (EntitySpaceshipBase) body.player.ridingEntity : null; }
    /** For a rocket that still stands this is the seat to get out of as well. */
    @Override public boolean aboard() { return ship()!=null || landing(body); }
    @Override public int phase() { return ship()==null ? 0 : ship().launchPhase; }
    @Override public boolean choosing() { return mc.currentScreen instanceof GuiCelestialSelection; }
    /** Space stations stay out: the screen wants their owner as well. */
    private List<CelestialBody> bodies() {
        List<CelestialBody> all = new ArrayList<>();
        List<CelestialBody> given = choosing() ? ((GuiCelestialSelection) mc.currentScreen).possibleBodies : null;
        if (given!=null) for (CelestialBody b : given) if (!(b instanceof Satellite) && b.getReachable()) all.add(b);
        return all;
    }
    @Override public List<List<String>> planets() {
        List<List<String>> all = new ArrayList<>();
        for (CelestialBody b : bodies()) all.add(Arrays.asList(b.getName(),b.getLocalizedName(),b.getUnlocalizedName()));
        return all;
    }
    /** What a click on the planet and one on the launch button do. GalaxySpace may have its own screen on top of this one. */
    @Override public boolean fly(int planet) {
        try {
            Field chosen = GuiCelestialSelection.class.getDeclaredField("selectedBody");
            chosen.setAccessible(true);
            chosen.set(mc.currentScreen,bodies().get(planet));
            Method go = GuiCelestialSelection.class.getDeclaredMethod("teleportToSelectedBody");
            go.setAccessible(true);
            return Boolean.TRUE.equals(go.invoke(mc.currentScreen));
        } catch (ReflectiveOperationException e) {
            AutoPlayer.LOG.error("The screen of the planets does not match",e);
            throw new IllegalArgumentException("The screen of the planets does not match. See the log");
        }
    }
    @Override public void jump(boolean on) { body.keys(false,on,false); }

    @Override public boolean ground() { Entity e = body.player.ridingEntity; return ship()!=null ? phase()==0 : e!=null && e.onGround; }
    @Override public double y() { return body.player.ridingEntity==null ? body.y() : body.player.ridingEntity.boundingBox.minY; }
    @Override public double speed() { return body.player.ridingEntity==null ? 0 : body.player.ridingEntity.motionY; }
    @Override public double floor() {
        Entity e = body.player.ridingEntity;
        if (e==null) return -1;
        int x = MathHelper.floor_double(e.posX), z = MathHelper.floor_double(e.posZ), top = -1;
        for (int dx=-2;dx<=2;dx++) for (int dz=-2;dz<=2;dz++) {
            if (e.worldObj.getChunkFromBlockCoords(x+dx,z+dz) instanceof EmptyChunk) return -1;
            top = Math.max(top,e.worldObj.getHeightValue(x+dx,z+dz));
        }
        return top;
    }
    @Override public boolean steers() { return body.player.ridingEntity instanceof EntityLander; }
    /** The same call as the key handler of Galacticraft, which reads the real keyboard. 4 is the jump key. */
    @Override public void brake() { if (steers()) ((EntityLander) body.player.ridingEntity).pressKey(4); }
    @Override public void sneak(boolean on) { body.keys(false,false,on); }
    @Override public String name() { Entity e = body.player.ridingEntity; return e==null ? "lander" : e.getClass().getSimpleName(); }
}
