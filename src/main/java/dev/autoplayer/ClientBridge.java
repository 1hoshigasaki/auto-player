package dev.autoplayer;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraftforge.client.event.InputEvent;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.event.GameShuttingDownEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.level.BlockEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.ModList;
import net.minecraftforge.registries.ForgeRegistries;
import org.lwjgl.glfw.GLFW;

import java.io.IOException;
import java.util.*;

/** Minecraft state is read only on client ticks. Never pass live game objects to HTTP workers. */
public final class ClientBridge {
    private final BridgeServer server;
    private final Deque<Map<String,Object>> history = new ArrayDeque<>();
    private final Pilot pilot = new Pilot(this::note);
    private final Map<String,String> versions = new LinkedHashMap<>();
    private String session = "", dimension = "";
    private ClientLevel level;
    private LocalPlayer player;
    private long tick;
    private boolean dirty = true;
    private boolean stopKeyPressed;

    static void start() {
        int port = Integer.getInteger("autoplayer.port", 8787);
        try {
            var bridge = new ClientBridge(new BridgeServer(port));
            MinecraftForge.EVENT_BUS.register(bridge);
            AutoPlayer.LOG.info("Auto Player dashboard ready at {}",bridge.server.url());
        } catch (IOException | IllegalArgumentException e) {
            AutoPlayer.LOG.error("Auto Player could not listen on port {}. Set -Dautoplayer.port to a free port.",port,e);
        }
    }

    private ClientBridge(BridgeServer server) {
        this.server = server;
        for (String mod : List.of("minecraft","forge","baritoe","gtceu","javd","ae2","autoplayer"))
            ModList.get().getModContainerById(mod).ifPresent(m -> versions.put(mod,m.getModInfo().getVersion().toString()));
        note("Bridge started");
    }

    private void note(String message) {
        AutoPlayer.LOG.info("[Auto Player] {}",message);
        history.addFirst(Map.of("time",System.currentTimeMillis(),"text",message));
        if (history.size()>40) history.removeLast();
        dirty = true;
    }

    @SubscribeEvent
    public void shutdown(GameShuttingDownEvent event) { server.close(); }

    @SubscribeEvent
    public void onKey(InputEvent.Key event) {
        // A short press and release can both occur between two client ticks.
        if (event.getKey() == GLFW.GLFW_KEY_F8 && event.getAction() == GLFW.GLFW_PRESS)
            stopKeyPressed = true;
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public void onBreak(BlockEvent.BreakEvent e) {
        if (e.getPlayer() instanceof net.minecraft.server.level.ServerPlayer sp)
            pilot.onBreak(sp.getUUID(),sp.level().dimension().location().toString(),e.getState().getBlock(),e.getPos());
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        var mc = Minecraft.getInstance();
        try {
            update(mc);
        } catch (RuntimeException | LinkageError problem) {
            AutoPlayer.LOG.error("Auto Player disabled after bridge error",problem);
            try { pilot.stop("Bridge error",false); } catch (RuntimeException | LinkageError ignored) {}
            server.publish(Map.of("status","error","reason","Bridge error. Check latest.log.","versions",versions));
            MinecraftForge.EVENT_BUS.unregister(this);
        }
    }

    private void update(Minecraft mc) {
        tick++;
        boolean privateGame = mc.getSingleplayerServer()!=null && !mc.getSingleplayerServer().isPublished();
        boolean connected = privateGame && mc.player!=null && mc.level!=null;
        ClientLevel next = connected ? mc.level : null;
        LocalPlayer avatar = connected ? mc.player : null;
        if (level != next || player != avatar) {
            pilot.stop("World, player or dimension changed",false);
            server.discard();
            level = next;
            player = avatar;
            session = connected ? UUID.randomUUID().toString() : "";
            dimension = connected ? level.dimension().location().toString() : "";
            note(connected ? "Entered "+dimension : "Left private world");
        }
        boolean emergency = stopKeyPressed;
        stopKeyPressed = false;
        Command cmd = server.poll();
        String reason = !connected ? (mc.level==null ? "Open a single-player world" : "Multiplayer and LAN controls disabled")
                : !player.isAlive() ? "Waiting for respawn"
                : player.getHealth() <= 6 ? "Low health"
                : player.isOnFire() ? "Player burning"
                : player.getAirSupply() < 40 ? "Low air"
                : dimension.equals("javd:void") ? "Void dimension · observation only"
                : mc.isPaused() ? "Game paused"
                : mc.screen != null ? "Close the in-game menu" : "";
        if (emergency || (cmd != null && cmd.action().equals("stop"))) {
            if (connected) pilot.stop(emergency ? "Emergency stop (F8)" : "Stop requested",true);
            else note("No local player to stop");
        } else {
            if (!reason.isEmpty()) pilot.stop(reason,false);
            else pilot.tick(player);
            if (cmd != null) {
                if (!reason.isEmpty()) note("Rejected · "+reason);
                else if (!cmd.session().equals(session)) note("Rejected · stale session");
                else if (pilot.active()) note("Rejected · stop the current task first");
                else {
                    try { pilot.begin(cmd,mc,dimension); }
                    catch (IllegalArgumentException ex) {
                        pilot.stop("Command failed",false);
                        note("Rejected · "+ex.getMessage());
                    }
                }
            }
        }
        if (dirty || tick % 5 == 0) {
            snapshot(mc,reason);
            dirty = false;
        }
    }

    private void snapshot(Minecraft mc,String reason) {
        var state = new LinkedHashMap<String,Object>();
        state.put("time",System.currentTimeMillis());
        state.put("status",player==null ? "waiting" : reason.isEmpty() ? "ready" : "hold");
        state.put("reason",reason);
        state.put("session",session);
        state.put("versions",versions);
        state.put("events",history);
        state.put("dimension",dimension);
        if (player != null) {
            BlockPos p = player.blockPosition();
            state.put("pos",List.of(p.getX(),p.getY(),p.getZ()));
            state.put("yaw",Math.round(player.getYRot()));
            state.put("health",player.getHealth());
            state.put("maxHealth",player.getMaxHealth());
            state.put("food",player.getFoodData().getFoodLevel());
            state.put("armor",player.getArmorValue());
            state.put("dayTime",level.getDayTime());
            state.put("gameTime",level.getGameTime());
            state.put("mode",mc.gameMode == null ? "unknown" : mc.gameMode.getPlayerMode().getName());
            state.put("baritone",pilot.status());
            state.put("selected",player.getInventory().selected);
            var items = new ArrayList<Map<String,Object>>();
            var inv = player.getInventory();
            for (int i=0; i<inv.getContainerSize(); i++) {
                ItemStack stack = inv.getItem(i);
                if (!stack.isEmpty()) items.add(Map.of("slot",i,"item",String.valueOf(ForgeRegistries.ITEMS.getKey(stack.getItem())),
                        "name",stack.getHoverName().getString(),"count",stack.getCount()));
            }
            state.put("items",items);
            if (mc.hitResult instanceof BlockHitResult hit && hit.getType()==HitResult.Type.BLOCK) {
                BlockPos pos = hit.getBlockPos();
                var block = level.getBlockState(pos).getBlock();
                state.put("focus",Map.of("block",String.valueOf(ForgeRegistries.BLOCKS.getKey(block)),
                        "pos",List.of(pos.getX(),pos.getY(),pos.getZ()),"face",hit.getDirection().getName()));
            }
        }
        server.publish(state);
    }
}
