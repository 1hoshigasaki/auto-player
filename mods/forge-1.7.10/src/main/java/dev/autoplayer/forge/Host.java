/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.common.FMLCommonHandler;
import cpw.mods.fml.common.Loader;
import cpw.mods.fml.common.eventhandler.SubscribeEvent;
import cpw.mods.fml.common.gameevent.PlayerEvent;
import cpw.mods.fml.common.gameevent.TickEvent;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.Hub;
import dev.autoplayer.core.Quit;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.WorldSettings;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentLinkedQueue;

/**
 * Bridge operations on the server thread. In single-player for the owner of the world. On a dedicated server only with
 * -Dautoplayer.bot=Name,Name and only when it listens on this PC alone.
 */
public final class Host {
    private static final class Task {
        final EntityPlayerMP player;
        final Wire.Order order;
        final long deadline = System.nanoTime()+15_000_000_000L;
        Task(EntityPlayerMP player,Wire.Order order) { this.player = player; this.order = order; }
    }
    private static final Queue<Task> TASKS = new ConcurrentLinkedQueue<>();
    private static final Set<String> BOTS = new HashSet<>();
    private static volatile boolean safe;
    /** Only on a dedicated server. */
    private static Quit quit;

    static void opened() {
        TASKS.clear();
        Census.clear();
        forget();
        BOTS.clear();
        for (String name : System.getProperty("autoplayer.bot","").split(",")) if (name.matches("[A-Za-z0-9_]{3,16}")) BOTS.add(name);
        MinecraftServer server = MinecraftServer.getServer();
        safe = !server.isDedicatedServer();
        quit = safe ? null : new Quit(server.getFile("."));
        if (safe || BOTS.isEmpty()) return;
        String ip = server.getServerHostname();
        try { safe = ip!=null && !ip.isEmpty() && InetAddress.getByName(ip).isLoopbackAddress(); }
        catch (java.net.UnknownHostException e) { safe = false; }
        if (safe) return;
        AutoPlayer.LOG.error("Set server-ip=127.0.0.1 in server.properties. Stopping, because this server is open to the network.");
        server.initiateShutdown();
    }
    /** Single-player that nobody else can join, or a named bot on this PC. */
    static boolean trusted(EntityPlayerMP p) {
        MinecraftServer server = MinecraftServer.getServer();
        if (!safe || p==null) return false;
        if (!server.isDedicatedServer())
            return !((net.minecraft.server.integrated.IntegratedServer) server).getPublic() && server.getCurrentPlayerCount()==1;
        SocketAddress from = p.playerNetServerHandler.netManager.getSocketAddress();
        return BOTS.contains(p.getCommandSenderName()) && from instanceof InetSocketAddress
                && ((InetSocketAddress) from).getAddress()!=null && ((InetSocketAddress) from).getAddress().isLoopbackAddress();
    }
    /** Network thread. */
    static void receive(EntityPlayerMP p,Wire.Order order) { if (TASKS.size()<8) TASKS.add(new Task(p,order)); }

    @SubscribeEvent
    public void onLogin(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.player instanceof EntityPlayerMP) || !trusted((EntityPlayerMP) event.player)) return;
        Map<String,Object> hello = new LinkedHashMap<>();
        hello.put("world",MinecraftServer.getServer().getEntityWorld().getWorldInfo().getWorldName());
        hello.put("bot",event.player.getCommandSenderName());
        Wire.toBot((EntityPlayerMP) event.player,"hello",hello);
    }
    @SubscribeEvent
    public void onTick(TickEvent.ServerTickEvent event) {
        if (event.phase!=TickEvent.Phase.END) return;
        if (quit!=null && quit.requested()) {
            AutoPlayer.LOG.info("Stopping, as stop.request asks");
            MinecraftServer.getServer().initiateShutdown();
            return;
        }
        List<Task> later = new ArrayList<>();
        for (Task task;(task = TASKS.poll())!=null;) {
            if (!trusted(task.player)) continue;
            // It has its own way, so it neither waits for a command nor holds one up.
            if (task.order.command.action.equals("census")) { Census.ask(task.player,task.order.command,task.order.dimension); continue; }
            Map<String,Object> row = answer(task);
            if (row==null) later.add(task);
            else Wire.toBot(task.player,"result",row);
        }
        TASKS.addAll(later);
        try { Census.tick(); }
        catch (RuntimeException | LinkageError e) { Census.clear(); AutoPlayer.LOG.error("Census failure",e); }
    }
    /** An AE2 calculation that nobody waits for any more. */
    private static void forget() { if (Loader.isModLoaded("appliedenergistics2")) Network.cancel(); }
    /** Null while the work goes on. */
    private static Map<String,Object> answer(Task task) {
        EntityPlayerMP p = task.player;
        Command c = task.order.command;
        // GameType.isSurvivalOrAdventure exists only on a client, and so does the text cleaner that Names once used. A real server has neither.
        WorldSettings.GameType mode = p.theItemInWorldManager.getGameType();
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("action",c.action);
        row.put("time",System.currentTimeMillis());
        try {
            if (System.nanoTime()>=task.deadline) forget();
            Names.check(System.nanoTime()<task.deadline,"Server operation timed out");
            Names.check(c.sound() && Workshop.ACTIONS.contains(c.action),"Unknown command");
            Names.check(p.isEntityAlive() && (Hub.rescue(c.action) || p.getHealth()>6 && !p.isBurning()) && p.dimension==task.order.dimension,"Unsafe or changed world");
            Names.check(p.openContainer==p.inventoryContainer && p.inventory.getItemStack()==null,"Close inventory first");
            Names.check(mode==WorldSettings.GameType.SURVIVAL || mode==WorldSettings.GameType.ADVENTURE,"Workshop requires Survival mode");
            Map<String,Object> data = Workshop.run(p,c);
            if (data==null) return null;
            row.put("data",data);
            row.put("ok",true);
        } catch (IllegalArgumentException why) {
            row.put("ok",false);
            row.put("error",String.valueOf(why.getMessage()));
        } catch (RuntimeException | LinkageError e) {
            AutoPlayer.LOG.error("Workshop failure",e);
            row.put("ok",false);
            row.put("error","Operation failed ("+e.getClass().getSimpleName()+"). See the log");
        }
        p.inventoryContainer.detectAndSendChanges();
        return row;
    }
}
