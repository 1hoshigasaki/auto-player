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
    private final Operations ops;
    private Map<String,Object> receipt=Map.of();
    private final Deque<Map<String,Object>> history = new ArrayDeque<>();
    private final Pilot pilot = new Pilot(this::note);
    private final Map<String,String> versions = new LinkedHashMap<>();
    private String session = "", dimension = "", crossed = "";
    private ClientLevel level;
    private LocalPlayer player;
    private long tick, settled = -100;
    private boolean dirty = true;
    private boolean stopKeyPressed;
    private boolean surfacing;
    private Escape escape;
    private boolean trapped, floating;
    private int dead;
    /** The session that ended with a death. The runner may go on from it. */
    private String revived = "";
    private static ClientBridge active;
    /** World name and bot name from a private server that announced itself. Null in single-player. */
    private Map<?,?> host;

    static void start() {
        int port = Integer.getInteger("autoplayer.port", 8787);
        try {
            var bridge = new ClientBridge(new BridgeServer(port));
            MinecraftForge.EVENT_BUS.register(bridge);
            active = bridge;
            AutoPlayer.LOG.info("Auto Player dashboard ready at {}",bridge.server.url());
        } catch (IOException | IllegalArgumentException e) {
            AutoPlayer.LOG.error("Auto Player could not listen on port {}. Set -Dautoplayer.port to a free port.",port,e);
        }
    }

    /** Only the bot's own instance has this property. Any other game ignores stop requests and never joins by itself. */
    private final Quit quit = System.getProperty("autoplayer.port")==null ? null : new Quit();
    private int joins, idle;

    /** A menu that keeps us from acting. On a server the game goes on behind the pause menu, and a person needs that one to get the mouse out of our window. */
    private static boolean menu(Minecraft mc) {
        return mc.screen!=null && (mc.isPaused() || !(mc.screen instanceof net.minecraft.client.gui.screens.PauseScreen));
    }
    /** The first login can time out while the game is still loading. Try again until it has worked once. */
    private void rejoin(Minecraft mc) {
        if (mc.player!=null) joins=5;
        if (joins>=5 || !(mc.screen instanceof net.minecraft.client.gui.screens.DisconnectedScreen)) { idle=0; return; }
        if (++idle<100) return;
        idle=0;
        joins++;
        String address="127.0.0.1:"+Integer.getInteger("autoplayer.server",25566);
        AutoPlayer.LOG.info("Joining {} again",address);
        net.minecraft.client.gui.screens.ConnectScreen.startConnecting(new net.minecraft.client.gui.screens.TitleScreen(),mc,
                net.minecraft.client.multiplayer.resolver.ServerAddress.parseString(address),
                new net.minecraft.client.multiplayer.ServerData("Bot server",address,false),false);
    }

    private ClientBridge(BridgeServer server) {
        this.server = server;
        ops = new Operations(server);
        for (String mod : List.of("minecraft","forge","baritoe","gtceu","javd","ae2","autoplayer"))
            ModList.get().getModContainerById(mod).ifPresent(m -> versions.put(mod,m.getModInfo().getVersion().toString()));
        note("Bridge started");
    }

    /** Client thread. Only Host sends these. */
    static void receive(Link.Notice notice) {
        if (active!=null) active.accept(notice);
    }
    private void accept(Link.Notice notice) {
        var mc = Minecraft.getInstance();
        if (mc.getSingleplayerServer()!=null || mc.player==null || !local(mc)) return;
        var data = Catalog.JSON.fromJson(notice.json(),Map.class);
        switch (notice.kind()) {
            case "hello" -> {
                if (mc.player.getGameProfile().getName().equals(data.get("bot"))) host = data;
                // The bot's window is usually in the background.
                mc.options.pauseOnLostFocus = false;
                ops.resetIndex();
            }
            case "result" -> {
                // Keep the parsed data as it is. Turning it into a map would make every whole number a decimal.
                var row = com.google.gson.JsonParser.parseString(notice.json()).getAsJsonObject();
                var result = new LinkedHashMap<String,Object>();
                result.put("action",row.get("action").getAsString());
                result.put("time",System.currentTimeMillis());
                result.put("ok",row.get("ok").getAsBoolean());
                if (row.has("data")) result.put("data",row.get("data"));
                if (row.has("error")) result.put("error",row.get("error").getAsString());
                ops.receive(result);
            }
            case "broke" -> {
                var pos = (List<?>) data.get("pos");
                var key = net.minecraft.resources.ResourceLocation.tryParse(String.valueOf(data.get("block")));
                if (key!=null && pos.size()==3) pilot.onBreak(mc.player.getUUID(),String.valueOf(data.get("dimension")),
                        ForgeRegistries.BLOCKS.getValue(key),new BlockPos(whole(pos.get(0)),whole(pos.get(1)),whole(pos.get(2))));
            }
            default -> {}
        }
    }
    private static int whole(Object number) { return ((Number) number).intValue(); }
    private static boolean local(Minecraft mc) {
        return mc.getConnection()!=null && mc.getConnection().getConnection().getRemoteAddress() instanceof java.net.InetSocketAddress to
                && to.getAddress()!=null && to.getAddress().isLoopbackAddress();
    }
    /** Whether swimming straight up ends at a block instead of at the surface. */
    private boolean roofed() {
        for (var cell = BlockPos.containing(player.getEyePosition()).above();;cell = cell.above()) {
            if (level.getFluidState(cell).isEmpty()) return !level.getBlockState(cell).getCollisionShape(level,cell).isEmpty();
            if (level.isOutsideBuildHeight(cell)) return false;
        }
    }
    @SubscribeEvent
    public void onLeave(net.minecraftforge.client.event.ClientPlayerNetworkEvent.LoggingOut event) { host = null; }
    @SubscribeEvent
    public void onRecipes(net.minecraftforge.client.event.RecipesUpdatedEvent event) { if (host!=null) ops.resetIndex(); }

    private void note(String message) {
        AutoPlayer.LOG.info("[Auto Player] {}",message);
        history.addFirst(Map.of("time",System.currentTimeMillis(),"text",message));
        if (history.size()>40) history.removeLast();
        dirty = true;
    }

    @SubscribeEvent
    public void onInput(net.minecraftforge.client.event.MovementInputUpdateEvent event) {
        if (event.getEntity()==player && pilot.sneaks()) event.getInput().shiftKeyDown = true;
    }

    @SubscribeEvent
    public void shutdown(GameShuttingDownEvent event) { server.close(); }

    @SubscribeEvent
    public void onServerTick(TickEvent.ServerTickEvent event) {
        if (event.phase==TickEvent.Phase.END && !event.getServer().isDedicatedServer()) ops.tick(event.getServer());
    }
    @SubscribeEvent
    public void onReload(net.minecraftforge.event.OnDatapackSyncEvent event) {
        if (event.getPlayer()==null) ops.resetIndex();
    }
    @SubscribeEvent
    public void onServerStopped(net.minecraftforge.event.server.ServerStoppedEvent event) {
        ops.cancel();
        ops.resetIndex();
        Network.cancel();
    }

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

    private int pictureIn;

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        var mc = Minecraft.getInstance();
        if (quit!=null && quit.requested()) {
            AutoPlayer.LOG.info("Stop requested. Closing the game.");
            mc.stop();
            return;
        }
        if (quit!=null) rejoin(mc);
        // The frame of this tick shows the new view already. F2 does the same.
        if (pictureIn>0 && --pictureIn==0) {
            net.minecraft.client.Screenshot.grab(mc.gameDirectory,mc.getMainRenderTarget(),text -> AutoPlayer.LOG.info("{}",text.getString()));
            mc.options.hideGui=false;
        }
        try {
            update(mc);
        } catch (RuntimeException | LinkageError problem) {
            AutoPlayer.LOG.error("Auto Player disabled after bridge error",problem);
            ops.cancel();
            try { pilot.stop("Bridge error",false); } catch (RuntimeException | LinkageError ignored) {}
            server.publish(Map.of("status","error","reason","Bridge error. Check latest.log.","versions",versions));
            MinecraftForge.EVENT_BUS.unregister(this);
        }
    }

    private void update(Minecraft mc) {
        tick++;
        boolean privateGame = mc.getSingleplayerServer()!=null && !mc.getSingleplayerServer().isPublished();
        boolean remote = mc.getSingleplayerServer()==null && host!=null && mc.player!=null && local(mc);
        boolean connected = (privateGame || remote) && mc.player!=null && mc.level!=null;
        if (remote && connected) {
            ops.expire();
            ops.index(mc.level.getRecipeManager(),mc.level.registryAccess());
        }
        ClientLevel next = connected ? mc.level : null;
        LocalPlayer avatar = connected ? mc.player : null;
        if (level != next || player != avatar) {
            pilot.stop("World, player or dimension changed",false);
            server.discard();
            ops.cancel();
            receipt=Map.of();
            level = next;
            player = avatar;
            revived = connected && dead>0 ? session : "";
            // Through a portal. A runner that walked in may go on, everyone else sees a new session as before.
            crossed = connected && avatar.isAlive() && dead==0 && !dimension.isEmpty()
                    && !dimension.equals(next.dimension().location().toString()) ? session : "";
            dead = 0;
            escape = null;
            session = connected ? UUID.randomUUID().toString() : "";
            dimension = connected ? level.dimension().location().toString() : "";
            note(connected ? "Entered "+dimension : "Left private world");
        }
        // Only on the private server. The graves mod keeps the items.
        if (remote && connected && !player.isAlive() && ++dead==60) {
            note("Died at "+player.blockPosition().toShortString()+". Respawning");
            player.respawn();
            mc.setScreen(null);
        }
        // Holding jump does not help below a ceiling. Dig and climb straight up while there is air for it.
        boolean calm = connected && player.isAlive() && !mc.isPaused() && !menu(mc) && !stopKeyPressed;
        if (escape==null && calm && remote && !pilot.diving() && player.isUnderWater() && player.getAirSupply()<200 && roofed()) {
            var out = trapped ? null : Breath.find(mc,player.blockPosition());
            int top = level.getHeight(net.minecraft.world.level.levelgen.Heightmap.Types.MOTION_BLOCKING,player.getBlockX(),player.getBlockZ());
            try {
                escape = out!=null ? out : new Climb(mc,player.blockPosition(),top,true);
                pilot.stop("Low air",false);
                note(out!=null ? "Swimming "+out.length()+" blocks to the next air" : "Digging up for air from "+player.getBlockY());
            } catch (IllegalArgumentException problem) { note("Cannot dig up. "+problem.getMessage()); }
        }
        if (escape!=null) {
            String done = !calm ? "Stopped" : !player.isUnderWater() && player.getAirSupply()>=290 ? "Breathing again" : escape.tick(player);
            if (done!=null) {
                escape.stop();
                trapped = escape instanceof Breath && player.isUnderWater();  // Then only the way up is left.
                escape = null;
                note(done);
            }
        }
        if (player==null || !player.isUnderWater()) trapped = false;
        // A stopped job leaves the player sinking. Hold jump until the head is out of the water.
        boolean rise = calm && escape==null && !pilot.diving()
                && (player.getAirSupply()<80 || surfacing && player.isUnderWater());
        boolean floats = calm && escape==null && remote && player.isInWater() && !player.onGround() && pilot.adrift();
        if (rise || surfacing || floats || floating) mc.options.keyJump.setDown(rise || floats);
        surfacing = rise;
        floating = floats;
        boolean emergency = stopKeyPressed;
        stopKeyPressed = false;
        Command cmd = server.poll();
        var result=ops.result();
        if (result!=null) {
            receipt=result;
            settled=tick;
            var detail=result.get("data");
            String brief=detail instanceof Map<?,?> m && m.size()<6 ? " "+detail : "";
            note(result.get("action")+(result.get("error")!=null ? " refused · "+result.get("error") : " completed"+brief));
        }
        String reason = !connected ? (mc.level==null ? "Open a single-player world" : "Multiplayer and LAN controls disabled")
                : !player.isAlive() ? "Waiting for respawn"
                : player.getHealth() <= 6 ? "Low health"
                // A touch of fire burns for seconds. Walking on is safer than stopping beside it.
                : player.isOnFire() && (player.isInLava() || player.getHealth() <= 12 || !pilot.active()) ? "Player burning"
                : escape!=null || surfacing || player.getAirSupply() < 40 && !pilot.diving() ? "Low air"
                : dimension.equals("javd:void") ? "Void dimension · observation only"
                : mc.isPaused() ? "Game paused"
                : menu(mc) ? "Close the in-game menu" : "";
        if (emergency || (cmd != null && cmd.action().equals("stop"))) {
            if (connected && remote && ops.active()) Link.toServer(new Command("stop","",0,0,0,"",1,"up"),dimension);
            ops.cancel();
            if (connected) session=UUID.randomUUID().toString();
            revived="";
            crossed="";
            if (connected) pilot.stop(emergency ? "Emergency stop (F8)" : "Stop requested",true);
            else note("No local player to stop");
        } else {
            if (!reason.isEmpty() && connected && remote && ops.active())
                Link.toServer(new Command("stop","",0,0,0,"",1,"up"),dimension);
            if (!reason.isEmpty()) { pilot.stop(reason,false); ops.cancel(); }
            else pilot.tick(player);
            if (cmd != null) {
                if (!reason.isEmpty()) note("Rejected · "+reason);
                else if (!cmd.session().equals(session)) note("Rejected · stale session");
                else if (pilot.active() || ops.active() || pilot.busy()) note("Rejected · stop the current task first");
                else if (cmd.action().equals("yard")) {
                    receipt=Map.of("action","yard","ok",true,"time",System.currentTimeMillis(),
                            "data",Survey.yard(level,player.blockPosition()));
                }
                else if (cmd.action().equals("picture")) {
                    player.lookAt(net.minecraft.commands.arguments.EntityAnchorArgument.Anchor.EYES,net.minecraft.world.phys.Vec3.atCenterOf(new BlockPos(cmd.x(),cmd.y(),cmd.z())));
                    mc.options.hideGui=true;
                    pictureIn=10;
                    receipt=Map.of("action","picture","ok",true,"time",System.currentTimeMillis(),"data",Map.of("folder","screenshots"));
                    note("Taking a picture");
                }
                else if (cmd.action().equals("survey")) {
                    var survey=Survey.read(level,player.blockPosition());
                    receipt=Map.of("action","survey","ok",true,"time",System.currentTimeMillis(),"data",survey);
                    note("Read ore types from loaded chunks");
                }
                else if (Set.of("probe","well","plot","gaps","gate","grove").contains(cmd.action())) {
                    var answer = new LinkedHashMap<String,Object>(Map.of("action",cmd.action(),"time",System.currentTimeMillis()));
                    try {
                        answer.put("data",switch (cmd.action()) {
                            case "probe" -> Shaft.probe(level,cmd.x(),cmd.y(),cmd.z());
                            case "well" -> Well.find(level,net.minecraftforge.registries.ForgeRegistries.BLOCKS.getValue(net.minecraft.resources.ResourceLocation.tryParse(cmd.block())),cmd.x(),cmd.z());
                            case "gate" -> Portal.spot(level,player.blockPosition());
                            case "grove" -> Grove.look(level,new BlockPos(cmd.x(),cmd.y(),cmd.z()),cmd.count());
                            case "plot" -> Floor.plot(level,player.blockPosition(),cmd.count());
                            default -> Floor.Area.of(cmd).report(level);
                        });
                        answer.put("ok",true);
                    } catch (IllegalArgumentException ex) {
                        answer.put("ok",false);
                        answer.put("error",ex.getMessage());
                    }
                    receipt=answer;
                    note(cmd.action().equals("probe") || cmd.action().equals("well") ? "Checked columns for a shaft" : cmd.action().equals("grove") ? "Checked the tree farm" : "Checked ground for a platform");
                }
                else if (!Set.of("walk","mine","return","scout","trek","shaft","dig","tunnel","climb","dive","scoop","platform").contains(cmd.action())) {
                    if (host!=null) ops.send(cmd,player.getUUID(),dimension);
                    else ops.submit(cmd,player.getUUID(),dimension);
                    note("Started "+cmd.action()+" "+cmd.block());
                }
                else {
                    try { pilot.begin(cmd,mc,dimension); }
                    catch (IllegalArgumentException ex) {
                        pilot.stop("Command failed",false);
                        note("Rejected · "+ex.getMessage());
                    }
                }
            }
        }
        // After a result every tick, so a runner sees the changed bag at once.
        if (dirty || tick % 5 == 0 || tick-settled<6) {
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
        state.put("features",List.of("toggle","covers","claim","loadout","longmine","discard","shaft","axe","industry","tunnel","patient","trash","platform","plant","raised","single","climb","dive","trek","scoop","nether","bridge","pipes","structures","veins","grove","liquids","anchor","unbuild","crafts","ticks","spent","soil","well"));
        state.put("tick",tick);
        state.put("crossed",crossed);
        state.put("events",history);
        state.put("dimension",dimension);
        var own = mc.getSingleplayerServer();
        state.put("world",player==null ? "" : own!=null ? own.getWorldData().getLevelName()
                : host!=null ? String.valueOf(host.get("world")) : "");
        state.put("remote",own==null && host!=null);
        state.put("catalog",ops.progress());
        state.put("busy",ops.active());
        state.put("result",receipt);
        if (player != null) {
            BlockPos p = player.blockPosition();
            state.put("pos",List.of(p.getX(),p.getY(),p.getZ()));
            state.put("revived",revived);
            var rung = level.getBlockState(p);
            if (rung.is(net.minecraft.world.level.block.Blocks.LADDER))
                state.put("ladder",rung.getValue(net.minecraft.world.level.block.LadderBlock.FACING).getName());
            player.getLastDeathLocation().filter(d -> d.dimension()==level.dimension())
                    .ifPresent(d -> state.put("death",List.of(d.pos().getX(),d.pos().getY(),d.pos().getZ())));
            state.put("yaw",Math.round(player.getYRot()));
            state.put("health",player.getHealth());
            state.put("open",Shaft.open(player.level(),player.blockPosition()));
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
                if (stack.isEmpty()) continue;
                var row = new LinkedHashMap<String,Object>(Map.of("slot",i,"item",String.valueOf(ForgeRegistries.ITEMS.getKey(stack.getItem())),
                        "name",stack.getHoverName().getString(),"count",stack.getCount()));
                if (stack.isDamageableItem()) row.put("left",stack.getMaxDamage()-stack.getDamageValue());
                if (stack.hasTag() && String.valueOf(row.get("item")).startsWith("gtceu:"))
                    net.minecraftforge.fluids.FluidUtil.getFluidContained(stack).filter(f -> !f.isEmpty()).ifPresent(f -> {
                        row.put("fluid",String.valueOf(ForgeRegistries.FLUIDS.getKey(f.getFluid())));
                        row.put("amount",f.getAmount());
                    });
                items.add(row);
            }
            state.put("items",items);
            var nearby = new ArrayList<Map<String,Object>>();
            for (var loc : BlockPos.betweenClosed(p.offset(-5,-4,-5),p.offset(5,5,5))) {
                if (!loc.closerToCenterThan(player.getEyePosition(),5.3)) continue;
                var block = level.getBlockState(loc);
                if (block.hasBlockEntity() || block.is(net.minecraft.world.level.block.Blocks.CRAFTING_TABLE)
                        || block.is(net.minecraft.world.level.block.Blocks.TORCH))
                    nearby.add(Map.of("block",String.valueOf(ForgeRegistries.BLOCKS.getKey(block.getBlock())),
                            "pos",Workshop.xyz(loc)));
                if (nearby.size()>=64) break;
            }
            state.put("nearby",nearby);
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
