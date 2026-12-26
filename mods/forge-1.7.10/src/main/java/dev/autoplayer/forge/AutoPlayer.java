/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.common.FMLCommonHandler;
import cpw.mods.fml.common.Mod;
import cpw.mods.fml.common.event.FMLPostInitializationEvent;
import cpw.mods.fml.common.event.FMLPreInitializationEvent;
import cpw.mods.fml.common.event.FMLServerStartedEvent;
import net.minecraftforge.common.MinecraftForge;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

@Mod(modid = AutoPlayer.ID,name = "Auto Player",version = "0.1.0",acceptedMinecraftVersions = "[1.7.10]",acceptableRemoteVersions = "*")
public final class AutoPlayer {
    static final String ID = "autoplayer";
    static final Logger LOG = LogManager.getLogger("Auto Player");

    @Mod.EventHandler
    public void begin(FMLPreInitializationEvent event) {
        Wire.register();
        if (event.getSide().isClient()) Dark.early();  // Before the pictures are loaded.
        FMLCommonHandler.instance().bus().register(new Host());
        if (Undying.ON) {
            Undying undying = new Undying();
            FMLCommonHandler.instance().bus().register(undying);
            MinecraftForge.EVENT_BUS.register(undying);
        }
    }
    /** After all mods, so every item and recipe map exists. */
    @Mod.EventHandler
    public void ready(FMLPostInitializationEvent event) {
        if (!event.getSide().isClient()) return;
        ClientBridge.start();
        Dark.start();
    }
    @Mod.EventHandler
    public void open(FMLServerStartedEvent event) { Host.opened(); }
}
