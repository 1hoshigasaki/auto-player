/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.common.FMLCommonHandler;
import cpw.mods.fml.common.Loader;
import cpw.mods.fml.common.ModContainer;
import cpw.mods.fml.common.eventhandler.SubscribeEvent;
import cpw.mods.fml.common.gameevent.TickEvent;
import dev.autoplayer.core.Body;
import dev.autoplayer.core.BridgeServer;
import dev.autoplayer.core.Claim;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.Errand;
import dev.autoplayer.core.Fight;
import dev.autoplayer.core.Fitting;
import dev.autoplayer.core.Hub;
import dev.autoplayer.core.Quit;
import dev.autoplayer.core.Use;
import dev.autoplayer.core.World;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityClientPlayerMP;
import net.minecraft.client.gui.GuiDisconnected;
import net.minecraft.client.gui.GuiMainMenu;
import net.minecraft.client.multiplayer.GuiConnecting;
import net.minecraft.init.Blocks;
import net.minecraft.item.ItemStack;
import net.minecraft.potion.Potion;
import net.minecraft.server.integrated.IntegratedServer;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.MovingObjectPosition;
import net.minecraftforge.fluids.FluidContainerRegistry;
import net.minecraftforge.fluids.FluidStack;
import org.lwjgl.input.Keyboard;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.concurrent.ConcurrentLinkedQueue;

/** Game state is read only on client ticks. HTTP workers never see a live object. */
public final class ClientBridge implements Hub.Game {
    private static final Queue<Wire.Notice> MAIL = new ConcurrentLinkedQueue<>();
    private final Minecraft mc = Minecraft.getMinecraft();
    private final BridgeServer server;
    private final Hub hub;
    private final Map<String,Object> versions = new LinkedHashMap<>();
    private Map<?,?> host;
    private GameWorld world;
    private GameBody body;
    private String place;
    private Command sent;
    private long deadline;
    private Map<String,Object> answer;
    /** Something that takes many ticks here, and the step of it that the server does now. */
    private Errand errand;
    private Command asked;
    private Map<String,Object> reply;
    /** Ticks in a row that went wrong. */
    private int broken;
    private Recipes recipes;
    private static final int GIVE_UP = 100;
    private boolean failed, pressed;
    /** Only the bot's own instance has this property. Any other game ignores stop requests and never joins by itself. */
    private final Quit quit = System.getProperty("autoplayer.port")==null ? null : new Quit(mc.mcDataDir);
    private int joins, idle;

    private ClientBridge(BridgeServer server) {
        this.server = server;
        for (String id : new String[]{"gregtech","betterquesting","appliedenergistics2","NotEnoughItems","dreamcraft","autoplayer"}) {
            ModContainer mod = Loader.instance().getIndexedModList().get(id);
            if (mod!=null) versions.put(id,mod.getVersion());
        }
        hub = new Hub(server,this);
    }
    static void start() {
        int port = Integer.getInteger("autoplayer.port",8787);
        try {
            BridgeServer server = new BridgeServer(port);
            FMLCommonHandler.instance().bus().register(new ClientBridge(server));
            AutoPlayer.LOG.info("Auto Player bridge ready at {}",server.url());
        } catch (IOException | IllegalArgumentException e) {
            AutoPlayer.LOG.error("Auto Player could not listen on port "+port+". Set -Dautoplayer.port to a free port.",e);
        }
    }
    /** Network thread. */
    static void receive(Wire.Notice notice) { if (MAIL.size()<64) MAIL.add(notice); }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase!=TickEvent.Phase.END) return;
        if (quit!=null) {
            if (quit.requested()) {
                AutoPlayer.LOG.info("Closing the game, as stop.request asks");
                mc.shutdown();
                return;
            }
            rejoin();
        }
        try {
            mail();
            look();
            index();
            boolean key = Keyboard.isCreated() && Keyboard.isKeyDown(Keyboard.KEY_F8);
            if (key && !pressed) hub.halt();
            pressed = key;
            hub.tick();
            broken = 0;
        } catch (RuntimeException | LinkageError problem) {
            // One bad tick, for example while a world loads, is no reason to give up. The game still needs its keys back.
            boolean over = ++broken>=GIVE_UP;
            if (broken==1 || over) AutoPlayer.LOG.error("Auto Player "+(over ? "stopped after" : "had")+" a bridge error",problem);
            if (body!=null) { body.rest(); body.keys(false,false,false); }
            cancel();
            hub.halt();
            Map<String,Object> last = new LinkedHashMap<>();
            last.put("status","error");
            last.put("reason","Bridge error. Check the log.");
            server.publish(last);
            if (!over) return;
            FMLCommonHandler.instance().bus().unregister(this);
        }
    }
    /** The first login can time out while the game is still loading. Try again until it has worked once. */
    private void rejoin() {
        if (mc.thePlayer!=null) joins = 5;
        if (joins>=5 || !(mc.currentScreen instanceof GuiDisconnected)) { idle = 0; return; }
        if (++idle<100) return;
        idle = 0;
        joins++;
        int port = Integer.getInteger("autoplayer.server",25568);
        AutoPlayer.LOG.info("Joining 127.0.0.1:{} again",port);
        mc.displayGuiScreen(new GuiConnecting(new GuiMainMenu(),mc,"127.0.0.1",port));
    }
    private void mail() {
        for (Wire.Notice n;(n = MAIL.poll())!=null;) {
            if (n.kind.equals("census")) { server.census(n.json); continue; }
            Map<?,?> data = (Map<?,?>) dev.autoplayer.core.Json.parse(n.json);
            if (n.kind.equals("hello")) {
                if (mc.thePlayer!=null && mc.thePlayer.getCommandSenderName().equals(data.get("bot"))) host = data;
                mc.gameSettings.pauseOnLostFocus = false;  // The bot's window is usually in the background.
            } else if (n.kind.equals("result") && asked!=null) {
                if (asked.action.equals(data.get("action"))) { reply = new LinkedHashMap<>(); for (Map.Entry<?,?> e : data.entrySet()) reply.put(String.valueOf(e.getKey()),e.getValue()); }
            } else if (n.kind.equals("result") && errand==null && sent!=null && sent.action.equals(data.get("action"))) {
                answer = new LinkedHashMap<>();
                for (Map.Entry<?,?> e : data.entrySet()) answer.put(String.valueOf(e.getKey()),e.getValue());
                sent = null;
            }
        }
        if (asked!=null && reply==null && System.nanoTime()-deadline>0) {
            reply = new LinkedHashMap<>();
            reply.put("ok",false);
            reply.put("error","The server did not answer");
        }
        if (sent!=null && errand==null && System.nanoTime()-deadline>0) {
            answer = new LinkedHashMap<>();
            answer.put("action",sent.action);
            answer.put("time",System.currentTimeMillis());
            answer.put("ok",false);
            answer.put("error","The server did not answer");
            sent = null;
        }
    }
    private boolean local() {
        if (mc.getNetHandler()==null) return false;
        SocketAddress to = mc.getNetHandler().getNetworkManager().getSocketAddress();
        return to instanceof InetSocketAddress && ((InetSocketAddress) to).getAddress()!=null && ((InetSocketAddress) to).getAddress().isLoopbackAddress();
    }
    /** Only a closed single-player world, or a server on this PC that has said hello. */
    private void look() {
        IntegratedServer own = mc.getIntegratedServer();
        boolean open = mc.thePlayer!=null && mc.theWorld!=null && (mc.isIntegratedServerRunning() ? own!=null && !own.getPublic() : host!=null && local());
        if (!open) {
            if (mc.theWorld==null) host = null;
            world = null;
            body = null;
            place = null;
            return;
        }
        if (body!=null && body.player==mc.thePlayer && world.world==mc.theWorld) {
            if (mc.thePlayer.ticksExisted%20==0) world.forget();
            return;
        }
        world = new GameWorld(mc.theWorld);
        body = new GameBody((EntityClientPlayerMP) mc.thePlayer,world);
        place = System.identityHashCode(mc.theWorld)+"/"+System.identityHashCode(mc.thePlayer);
        if (recipes==null && server.catalog==null && !failed) try { recipes = new Recipes(); }
        catch (IOException | RuntimeException | LinkageError e) { failed = true; AutoPlayer.LOG.error("Could not scan live recipes",e); }
    }
    private void index() {
        if (recipes==null) return;
        try {
            byte[] done = recipes.step();
            if (done==null) return;
            server.catalog = done;
            AutoPlayer.LOG.info("Indexed {} recipes ({} skipped)",recipes.count,recipes.skipped);
        } catch (IOException e) { failed = true; }
        recipes = null;
    }

    // What the hub asks
    @Override public Object place() { return place; }
    @Override public World world() { return world; }
    @Override public Body body() { return body; }
    @Override public String hold() {
        EntityClientPlayerMP p = body.player;
        return !p.isEntityAlive() ? "Waiting for respawn" : Suit.SPACE && Pilotage.flying(body) ? Hub.FLYING : p.getHealth()<=6 ? "Low health" : p.isBurning() ? "Player burning"
                : p.getFoodStats().getFoodLevel()<=2 ? "Starving" : p.isPotionActive(Potion.wither) || p.isPotionActive(Potion.poison) ? "Poisoned"
                : mc.isGamePaused() ? "Game paused" : mc.currentScreen!=null ? "Close the in-game menu" : "";
    }
    /** A hit every half second at a monster within reach. No steps, so the work goes on where it was. */
    @Override public boolean guard() {
        if (body==null || errand!=null || mc.currentScreen!=null || body.player.isUsingItem()) return false;
        Duel duel = new Duel(body);
        Fight.Foe foe = Fight.threat(duel);
        if (foe==null || !duel.arm("")) return false;
        body.rest();
        body.keys(false,false,false);
        duel.face(foe);
        if (--swing<=0) { duel.hit(foe); swing = 10; }
        return true;
    }
    private int swing;
    @Override public Map<String,Object> read(Command c) {
        if (c.action.equals("dark")) return Dark.command(c.kind);
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        return c.action.equals("survey") ? Survey.read(world.world,x,y,z) : null;
    }
    @Override public void census(Command c) { Wire.toServer(c,body.player.dimension); }
    @Override public void submit(Command c) {
        sent = c;
        if (HERE.contains(c.action)) begin(c);  // Clicks, keys and the book's own packets go from the client.
        else order(c);
    }
    private void order(Command c) {
        deadline = System.nanoTime()+20_000_000_000L;
        Wire.toServer(c,body.player.dimension);
    }
    private static final Set<String> HERE = new java.util.HashSet<>(Arrays.asList("claim","submit","use","fight","modify","strip","launch","land"));
    private void begin(Command c) {
        try {
            switch (c.action) {
                // A pick counts from 1 in the command, 0 means none.
                case "claim": case "submit": errand = new Claim(new Quests(body),c.block,c.action.equals("claim") ? c.count-1 : -1,c.action.equals("submit"))::tick; return;
                case "fight": errand = new Fight(new Duel(body),c); return;
                case "use": errand = new Use(new Grip(body),c); return;
                case "modify": case "strip": errand = new Fitting(new Bench(body,c.x,c.y,c.z),c); return;
                default:
                    Names.check(Suit.SPACE,"Galacticraft is not in this pack");
                    errand = Pilotage.of(body,this::ask,c);
            }
        } catch (LinkageError | RuntimeException e) { refuse(e); }
    }
    /** A step of an errand that the server does. */
    private Map<String,Object> ask(Command step) {
        if (reply!=null) {
            Map<String,Object> r = reply;
            reply = null;
            asked = null;
            Names.check(Boolean.TRUE.equals(r.get("ok")),String.valueOf(r.get("error")));
            Map<String,Object> data = new LinkedHashMap<>();
            for (Map.Entry<?,?> e : ((Map<?,?>) r.get("data")).entrySet()) data.put(String.valueOf(e.getKey()),e.getValue());
            return data;
        }
        if (asked==null) { asked = step; order(step); }
        return null;
    }
    private void go() {
        try {
            Map<String,Object> data = errand.tick();
            if (data!=null) finish(true,"data",data);
        } catch (LinkageError | RuntimeException e) { refuse(e); }
    }
    private void refuse(Throwable e) {
        boolean refused = e instanceof IllegalArgumentException;
        if (!refused) AutoPlayer.LOG.error("The mod behind "+sent.action+" does not match",e);
        finish(false,"error",refused ? e.getMessage() : "The mod behind "+sent.action+" does not match. See the log");
    }
    private void finish(boolean ok,String key,Object value) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("action",sent.action);
        row.put("time",System.currentTimeMillis());
        row.put("ok",ok);
        row.put(key,value);
        cancel();
        answer = row;
    }
    @Override public Map<String,Object> result() {
        // After a flight the new world starts with a fall. Nobody has to ask for a soft landing, not even after a stop.
        if (sent==null && answer==null && body!=null && Suit.SPACE && Pilotage.falling(body)) {
            sent = new Command("land","",0,0,0,"",1,"up");
            begin(sent);
        }
        if (errand!=null) go();
        Map<String,Object> r = answer;
        answer = null;
        return r;
    }
    @Override public boolean busy() { return sent!=null; }
    @Override public void cancel() {
        Errand last = errand;
        sent = asked = null;
        answer = reply = null;
        errand = null;
        if (last!=null && body!=null) try { last.end(); } catch (LinkageError | RuntimeException e) { AutoPlayer.LOG.error("Could not end an errand",e); }
    }
    @Override public boolean tough() {
        if (body==null || !body.player.isEntityAlive() || mc.isGamePaused()) return false;
        return errand!=null ? errand.tough() : sent!=null && Hub.rescue(sent.action);
    }
    @Override public Set<String> workshop() {
        Set<String> all = new java.util.HashSet<>(Workshop.ACTIONS);
        all.addAll(HERE);
        return all;
    }
    @Override public List<String> features() { return Arrays.asList("claim","choices","tinker","fight","guard","loot","cook","crafts","discard","pipes","liquids","toggle","trash","loadout","covers","unbuild","maintain","pour","nether","bees","armor","use","pedestal","quit","space","dark","census"); }

    @Override public void describe(Map<String,Object> s) {
        s.put("versions",versions);
        Map<String,Object> scan = new LinkedHashMap<>();
        scan.put("indexed",recipes==null ? 0 : recipes.count);
        scan.put("ready",server.catalog!=null);
        scan.put("failed",failed);
        s.put("catalog",scan);
        s.put("dark",Dark.facts(s));
        if (body==null) return;
        EntityClientPlayerMP p = body.player;
        int x = (int) Math.floor(body.x()), y = (int) Math.floor(body.y()+.2), z = (int) Math.floor(body.z());
        s.put("world",mc.isIntegratedServerRunning() ? mc.getIntegratedServer().getWorldName() : String.valueOf(host.get("world")));
        s.put("remote",!mc.isIntegratedServerRunning());
        s.put("dimension",String.valueOf(p.dimension));
        s.put("pos",new int[]{x,y,z});
        s.put("yaw",Math.round(p.rotationYaw));
        s.put("health",p.getHealth());
        s.put("maxHealth",p.getMaxHealth());
        s.put("food",p.getFoodStats().getFoodLevel());
        s.put("armor",p.getTotalArmorValue());
        s.put("dayTime",world.world.getWorldTime());
        s.put("gameTime",world.world.getTotalWorldTime());
        s.put("raining",world.world.isRaining());
        s.put("foes",Fight.rows(new Duel(body).foes("",16)));
        s.put("mode",p.capabilities.isCreativeMode ? "creative" : "survival");
        s.put("selected",p.inventory.currentItem);
        int wall = world.wall(x,y,z);
        // The 1.20.1 bridge gives the way a ladder faces, which is away from its wall.
        if (wall>=0) s.put("ladder",new String[]{"south","north","east","west"}[wall]);
        List<Object> items = new ArrayList<>();
        for (int i=0;i<p.inventory.getSizeInventory();i++) {
            ItemStack stack = p.inventory.getStackInSlot(i);
            if (stack==null || stack.getItem()==null) continue;
            Map<String,Object> row = new LinkedHashMap<>();
            // Armor is 36 to 39 as ever, and the other hand of Backhand, which sits before it, is 40.
            int more = p.inventory.mainInventory.length-36;
            row.put("slot",i<36 ? i : i<36+more ? 4+i : i-more);
            row.put("item",Names.of(stack));
            row.put("name",Names.shown(stack));
            row.put("count",stack.stackSize);
            List<String> ore = Names.ore(stack);
            if (!ore.isEmpty()) row.put("ore",ore);
            String mark = Names.mark(stack), material = Names.material(stack);
            if (!mark.isEmpty()) row.put("nbt",mark);
            if (!material.isEmpty()) row.put("material",material);
            Map<String,Object> tool = Tools.facts(stack);
            if (tool!=null) row.put("tool",tool);
            if (Foods.of(p,stack)!=null) row.put("food",true);
            if (stack.isItemStackDamageable()) row.put("left",stack.getMaxDamage()-stack.getItemDamage());
            FluidStack fluid = FluidContainerRegistry.getFluidForFilledItem(stack);
            if (fluid!=null) { row.put("fluid",Names.of(fluid)); row.put("amount",fluid.amount); }
            items.add(row);
        }
        s.put("items",items);
        List<Object> near = new ArrayList<>();
        for (int dx=-5;dx<=5;dx++) for (int dy=-4;dy<=5;dy++) for (int dz=-5;dz<=5;dz++) {
            if (near.size()>=64 || dx*dx+(dy-1.6)*(dy-1.6)+dz*dz>28) continue;
            Block b = world.world.getBlock(x+dx,y+dy,z+dz);
            TileEntity te = world.world.getTileEntity(x+dx,y+dy,z+dz);
            // Older GregTech keeps ores as tile entities. They are ground, not machines.
            if (b!=Blocks.crafting_table && b!=Blocks.torch && (te==null || world.breakable(x+dx,y+dy,z+dz))) continue;
            near.add(spot(x+dx,y+dy,z+dz));
        }
        s.put("nearby",near);
        MovingObjectPosition hit = mc.objectMouseOver;
        if (hit!=null && hit.typeOfHit==MovingObjectPosition.MovingObjectType.BLOCK) {
            Map<String,Object> focus = spot(hit.blockX,hit.blockY,hit.blockZ);
            focus.put("face",new String[]{"down","up","north","south","west","east"}[hit.sideHit]);
            s.put("focus",focus);
        }
    }
    private Map<String,Object> spot(int x,int y,int z) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("block",Machines.name(world.world,x,y,z));
        row.put("pos",new int[]{x,y,z});
        return row;
    }
}
