package dev.autoplayer;

import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.GameType;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.entity.player.PlayerEvent;
import net.minecraftforge.event.level.BlockEvent;
import net.minecraftforge.event.server.ServerStartedEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.registries.ForgeRegistries;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.util.Map;
import java.util.Set;

/**
 * Bridge operations on a private dedicated server. Off unless the server is started with -Dautoplayer.bot=Name.
 * Refuses to work when the server listens on anything but this PC. Everyone except the bot watches in Spectator.
 */
final class Host {
    /** Movement and surveys stay on the client. */
    private static final Set<String> ACTIONS = Set.of("craft","equip","build","place","bucket","lava","cast","ignite","discard","trash","circuit","connect","output_items","output_fluids","claim","loadout","prospect",
            "inspect","insert","extract","fill","drain","ae_info","ae_store","ae_take","ae_request");
    private static Host active;
    private final String bot;
    private Operations.Request request;
    private boolean safe;
    private final Quit quit = new Quit();

    private Host(String bot) { this.bot = bot; }

    static void start() {
        String name = System.getProperty("autoplayer.bot","");
        if (name.isEmpty()) return;
        if (!name.matches("[A-Za-z0-9_]{3,16}")) throw new IllegalArgumentException("Invalid bot name");
        active = new Host(name);
        MinecraftForge.EVENT_BUS.register(active);
    }
    private static boolean loopback(ServerPlayer p) {
        return p.connection.connection.getRemoteAddress() instanceof InetSocketAddress from
                && from.getAddress()!=null && from.getAddress().isLoopbackAddress();
    }
    private boolean isBot(ServerPlayer p) { return safe && p.getGameProfile().getName().equals(bot) && loopback(p); }

    @SubscribeEvent
    public void onStarted(ServerStartedEvent event) {
        String ip = event.getServer().getLocalIp();
        try { safe = ip!=null && !ip.isEmpty() && InetAddress.getByName(ip).isLoopbackAddress(); }
        catch (java.net.UnknownHostException e) { safe = false; }
        if (safe) AutoPlayer.LOG.info("Private bot server ready for {}",bot);
        else {
            AutoPlayer.LOG.error("Set server-ip=127.0.0.1 in server.properties. Stopping, because this server is open to the network.");
            event.getServer().halt(false);
        }
    }

    @SubscribeEvent
    public void onLogin(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer p)) return;
        if (!isBot(p)) {
            p.setGameMode(GameType.SPECTATOR);
            return;
        }
        request = null;
        Network.cancel();
        Link.toBot(p,"hello",Map.of("world",p.server.getWorldData().getLevelName(),"bot",bot));
    }
    @SubscribeEvent
    public void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer p && isBot(p)) {
            request = null;
            Network.cancel();
        }
    }

    /** Server thread. */
    static void receive(ServerPlayer sender,Link.Order order) {
        if (active==null || sender==null || !active.isBot(sender)) return;
        var command = order.command();
        if (command.action().equals("stop")) {
            active.request = null;
            Network.cancel();
        } else if (active.request==null && ACTIONS.contains(command.action()) && command.count()>=(command.action().equals("circuit") ? 0 : 1) && command.count()<=64
                && net.minecraft.core.Direction.byName(command.side())!=null)
            active.request = new Operations.Request(command,sender.getUUID(),order.dimension(),System.nanoTime()+15_000_000_000L);
    }

    @SubscribeEvent
    public void onTick(TickEvent.ServerTickEvent event) {
        if (event.phase!=TickEvent.Phase.END) return;
        if (quit.requested()) {
            AutoPlayer.LOG.info("Stop requested. Saving and closing.");
            event.getServer().halt(false);
            return;
        }
        if (request==null) return;
        MinecraftServer server = event.getServer();
        var p = server.getPlayerList().getPlayer(request.player());
        if (p==null) { request = null; return; }
        var result = Operations.attempt(server,request);
        if (result==null) return;  // AE2 is still calculating.
        if (!Boolean.TRUE.equals(result.get("ok"))) Network.cancel();
        request = null;
        Link.toBot(p,"result",result);
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public void onBreak(BlockEvent.BreakEvent event) {
        if (event.getPlayer() instanceof ServerPlayer p && isBot(p))
            Link.toBot(p,"broke",Map.of("block",String.valueOf(ForgeRegistries.BLOCKS.getKey(event.getState().getBlock())),
                    "dimension",p.level().dimension().location().toString(),"pos",Workshop.xyz(event.getPos())));
    }
}
