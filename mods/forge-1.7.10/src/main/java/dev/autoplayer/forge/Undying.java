/*
 * NOT COMPILED YET. Written without Minecraft, Forge or GregTech at hand. Expect wrong names, mainly in Minecraft itself.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.common.eventhandler.EventPriority;
import cpw.mods.fml.common.eventhandler.SubscribeEvent;
import cpw.mods.fml.common.gameevent.TickEvent;
import cpw.mods.fml.relauncher.Side;
import dev.autoplayer.core.Json;
import dev.autoplayer.core.Mortal;
import net.minecraft.entity.Entity;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.item.ItemStack;
import net.minecraft.server.MinecraftServer;
import net.minecraft.util.ChunkCoordinates;
import net.minecraft.util.MathHelper;
import net.minecraftforge.event.entity.living.LivingDeathEvent;
import net.minecraftforge.event.entity.living.LivingHurtEvent;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardOpenOption;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/**
 * Catches the last blow against a bot, only with -Dautoplayer.undying=true. People are never touched. Writes autoplayer/deaths.jsonl
 * in the folder of the server, which deaths.py reads. Register on MinecraftForge.EVENT_BUS and on the FML bus.
 */
public final class Undying {
    static final boolean ON = Boolean.getBoolean("autoplayer.undying");
    private final Map<UUID,Mortal> bots = new HashMap<>();
    private Mortal of(EntityPlayerMP p) {
        Mortal m = bots.get(p.getUniqueID());
        if (m==null) bots.put(p.getUniqueID(),m = new Mortal());
        return m;
    }
    private static long now() { return MinecraftServer.getServer().getTickCounter(); }
    private static boolean ours(Entity e) { return ON && e instanceof EntityPlayerMP && Host.trusted((EntityPlayerMP) e); }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public void hurt(LivingHurtEvent event) {
        if (!ours(event.entity)) return;
        Mortal m = of((EntityPlayerMP) event.entity);
        if (m.resting(now())) event.setCanceled(true);
        else m.hurt(now());
    }
    /** Lowest, so everything that saves a mortal player comes first. */
    @SubscribeEvent(priority = EventPriority.LOWEST)
    public void death(LivingDeathEvent event) {
        if (!ours(event.entity)) return;
        EntityPlayerMP p = (EntityPlayerMP) event.entity;
        Map<String,Object> facts = new LinkedHashMap<>();
        facts.put("t",System.currentTimeMillis()/1000);
        facts.put("who",p.getCommandSenderName());
        facts.put("world",p.worldObj.getWorldInfo().getWorldName());
        Entity by = event.source.getEntity();
        facts.put("by",by==null ? "" : by.getCommandSenderName());
        facts.put("said",event.source.func_151519_b(p).getUnformattedText());
        facts.put("food",p.getFoodStats().getFoodLevel());
        facts.put("armor",p.getTotalArmorValue());
        facts.put("maxHealth",p.getMaxHealth());
        ItemStack held = p.getHeldItem();
        facts.put("held",held==null ? "" : held.getDisplayName());
        facts.put("light",p.worldObj.getBlockLightValue(MathHelper.floor_double(p.posX),MathHelper.floor_double(p.posY),MathHelper.floor_double(p.posZ)));
        facts.put("day",p.worldObj.isDaytime());
        Mortal.Fate fate = of(p).dies(now(),event.source.damageType,p.dimension,MathHelper.floor_double(p.posX),MathHelper.floor_double(p.posY),MathHelper.floor_double(p.posZ),facts);
        event.setCanceled(true);
        p.setHealth(p.getMaxHealth());
        p.extinguish();
        p.clearActivePotions();
        p.fallDistance = 0;
        if (p.getFoodStats().getFoodLevel()<10) p.getFoodStats().addStats(10,0.3f);
        if (fate.move!=null) move(p,fate.move);
        if (fate.line!=null) write(fate.line);
    }
    private static void move(EntityPlayerMP p,int[] to) {
        p.mountEntity(null);
        boolean same = to.length==4 && to[0]==p.dimension;
        // Without a safe place in this dimension the spawn of it has to do.
        ChunkCoordinates spawn = same ? new ChunkCoordinates(to[1],to[2],to[3]) : p.worldObj.getSpawnPoint();
        int y = same ? spawn.posY : p.worldObj.getTopSolidOrLiquidBlock(spawn.posX,spawn.posZ);
        p.playerNetServerHandler.setPlayerLocation(spawn.posX+.5,y+.1,spawn.posZ+.5,p.rotationYaw,p.rotationPitch);
    }
    private static void write(Map<String,Object> line) {
        AutoPlayer.LOG.warn("A bot would have died: "+line.get("said"));
        try {
            File folder = MinecraftServer.getServer().getFile("autoplayer");
            Files.createDirectories(folder.toPath());
            Files.write(new File(folder,"deaths.jsonl").toPath(),(Json.write(line)+"\n").getBytes(StandardCharsets.UTF_8),StandardOpenOption.CREATE,StandardOpenOption.APPEND);
        } catch (IOException e) { AutoPlayer.LOG.error("The death is not in the log",e); }
    }
    @SubscribeEvent
    public void tick(TickEvent.PlayerTickEvent event) {
        if (event.side!=Side.SERVER || event.phase!=TickEvent.Phase.END || event.player.ticksExisted%20!=0 || !ours(event.player)) return;
        EntityPlayerMP p = (EntityPlayerMP) event.player;
        boolean fine = p.onGround && !p.isBurning() && !p.isInWater() && p.getHealth()>p.getMaxHealth()/2;
        of(p).calm(now(),fine,p.dimension,MathHelper.floor_double(p.posX),MathHelper.floor_double(p.posY),MathHelper.floor_double(p.posZ));
    }
}
