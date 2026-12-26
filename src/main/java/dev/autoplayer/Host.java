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
import java.util.*;

/**
 * Bridge operations on a private dedicated server. Off unless the server is started with -Dautoplayer.bot=Name.
 * Several Auto Players are named with commas in between. The first one leads the base and the quest party.
 * Refuses to work when the server listens on anything but this PC. Everyone else watches in Spectator.
 */
final class Host {
    /** Movement and surveys stay on the client. */
    private static final Set<String> ACTIONS = Set.of("craft","equip","build","place","bucket","lava","cast","ignite","discard","trash","purge","circuit","toggle","connect","shutter","face","cover","uncover","maintain","output_items","output_fluids","claim","loadout","prospect","anchor","unbuild",
            "inspect","insert","extract","fill","drain","ae_info","ae_store","ae_take","ae_request","ae_cancel","ae_abort",
            "ae_place","ae_remove","ae_pattern","ae_forget","ae_filter","ae_setting","ae_card","ae_tunnel","ae_nodes");
    private static Host active;
    private final List<String> bots;
    private final Map<UUID,Operations.Request> requests = new HashMap<>();  // One at a time for each of them.
    private boolean safe;
    private final Quit quit = new Quit();
    private final Set<UUID> guests = new HashSet<>();  // Asked into the party since the start.

    private Host(List<String> bots) { this.bots = bots; }

    /** Names from the start option, without repeats. Empty when the option is not set. */
    static List<String> names(String option) {
        if (option.isEmpty()) return List.of();
        var names = List.copyOf(new LinkedHashSet<>(List.of(option.split(",",-1))));
        for (var name : names)
            if (!name.matches("[A-Za-z0-9_]{3,16}")) throw new IllegalArgumentException("Invalid bot name");
        return names;
    }

    static void start() {
        var names = names(System.getProperty("autoplayer.bot",""));
        if (names.isEmpty()) return;
        active = new Host(names);
        MinecraftForge.EVENT_BUS.register(active);
    }
    private static boolean loopback(ServerPlayer p) {
        return p.connection.connection.getRemoteAddress() instanceof InetSocketAddress from
                && from.getAddress()!=null && from.getAddress().isLoopbackAddress();
    }
    private boolean isBot(ServerPlayer p) { return safe && bots.contains(p.getGameProfile().getName()) && loopback(p); }
    private boolean leads(ServerPlayer p) { return p.getGameProfile().getName().equals(bots.get(0)); }
    /** Only the first one works with AE2, so nobody else may stop its calculation. */
    private void drop(ServerPlayer p) {
        requests.remove(p.getUUID());
        if (leads(p)) Network.cancel();
    }

    @SubscribeEvent
    public void onStarted(ServerStartedEvent event) {
        String ip = event.getServer().getLocalIp();
        try { safe = ip!=null && !ip.isEmpty() && InetAddress.getByName(ip).isLoopbackAddress(); }
        catch (java.net.UnknownHostException e) { safe = false; }
        if (safe) AutoPlayer.LOG.info("Private bot server ready for {}",String.join(", ",bots));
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
        drop(p);
        Link.toBot(p,"hello",Map.of("world",p.server.getWorldData().getLevelName(),"bot",p.getGameProfile().getName()));
    }
    @SubscribeEvent
    public void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer p && isBot(p)) drop(p);
    }

    /** Server thread. */
    static void receive(ServerPlayer sender,Link.Order order) {
        if (active==null || sender==null || !active.isBot(sender)) return;
        var command = order.command();
        if (command.action().equals("stop")) active.drop(sender);
        else if (!active.requests.containsKey(sender.getUUID()) && (active.leads(sender) || !command.action().startsWith("ae_")) && ACTIONS.contains(command.action()) && command.sound()
                && net.minecraft.core.Direction.byName(command.side())!=null)
            active.requests.put(sender.getUUID(),new Operations.Request(command,sender.getUUID(),order.dimension(),System.nanoTime()+15_000_000_000L));
    }

    @SubscribeEvent
    public void onTick(TickEvent.ServerTickEvent event) {
        if (event.phase!=TickEvent.Phase.END) return;
        if (quit.requested()) {
            AutoPlayer.LOG.info("Stop requested. Saving and closing.");
            event.getServer().halt(false);
            return;
        }
        MinecraftServer server = event.getServer();
        if (safe && server.getTickCount()%200==0) party(server);
        for (var request : List.copyOf(requests.values())) {
            var p = server.getPlayerList().getPlayer(request.player());
            if (p==null) { requests.remove(request.player()); continue; }
            var result = Operations.attempt(server,request);
            if (result==null) continue;  // AE2 is still calculating.
            if (!Boolean.TRUE.equals(result.get("ok"))) drop(p);
            requests.remove(request.player());
            Link.toBot(p,"result",result);
        }
    }

    /** Whoever watches gets one invitation to the party of the first bot, and so sees its quests. The other bots join at once,
     * because only members may touch the claimed chunks of the base. */
    private void party(MinecraftServer server) {
        if (!net.minecraftforge.fml.ModList.get().isLoaded("ftbteams")) return;
        var p = server.getPlayerList().getPlayerByName(bots.get(0));
        if (p==null || !isBot(p)) return;
        for (var guest : server.getPlayerList().getPlayers()) {
            if (guest==p || !loopback(guest) || !guests.add(guest.getUUID())) continue;
            try { AutoPlayer.LOG.info("Quest party for {}: {}",guest.getGameProfile().getName(),isBot(guest) ? Party.join(p,guest) : Party.invite(p,guest)); }
            catch (RuntimeException e) { AutoPlayer.LOG.warn("No quest party",e); }
        }
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public void onBreak(BlockEvent.BreakEvent event) {
        if (event.getPlayer() instanceof ServerPlayer p && isBot(p))
            Link.toBot(p,"broke",Map.of("block",String.valueOf(ForgeRegistries.BLOCKS.getKey(event.getState().getBlock())),
                    "dimension",p.level().dimension().location().toString(),"pos",Workshop.xyz(event.getPos())));
    }
}
