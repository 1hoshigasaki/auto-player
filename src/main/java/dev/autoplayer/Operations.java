package dev.autoplayer;

import net.minecraft.core.RegistryAccess;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.crafting.RecipeManager;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import static dev.autoplayer.Workshop.check;

/** A single cancellable request crossing from the client to its private server, in this process or on this PC. */
final class Operations {
    record Request(Command command, UUID player, String dimension, long deadline) {}
    private final AtomicReference<Request> current = new AtomicReference<>();
    private Request previous;
    private final AtomicReference<Map<String,Object>> answer = new AtomicReference<>();
    private final BridgeServer http;
    private Catalog catalog;
    private volatile int indexed;
    private volatile boolean failed;

    Operations(BridgeServer http) { this.http=http; }
    boolean active() { return current.get()!=null; }
    /** The dedicated server answers through receive(). */
    void send(Command cmd, UUID id, String dimension) {
        submit(cmd,id,dimension);
        Link.toServer(cmd,dimension);
    }
    void receive(Map<String,Object> result) {
        var req=current.get();
        // Ignore the late answer to a cancelled command.
        if (req!=null && req.command.action().equals(result.get("action")) && current.compareAndSet(req,null)) answer.set(result);
    }
    /** Remote mode only. An answer that never comes must not block the bridge. */
    void expire() {
        var req=current.get();
        if (req!=null && System.nanoTime()>req.deadline+5_000_000_000L)
            receive(Map.of("action",req.command.action(),"ok",false,"time",System.currentTimeMillis(),"error","The server did not answer"));
    }
    void submit(Command cmd, UUID id, String dimension) {
        current.set(new Request(cmd,id,dimension,System.nanoTime()+15_000_000_000L));
    }
    void cancel() { current.set(null); answer.set(null); }
    Map<String,Object> result() { return answer.getAndSet(null); }
    Map<String,Object> progress() {
        return Map.of("indexed",indexed,"ready",http.catalog!=null,"failed",failed);
    }
    void resetIndex() {
        catalog=null;
        http.catalog=null;
        indexed=0;
        failed=false;
    }
    void tick(MinecraftServer server) {
        if (server.isPublished() || server.getPlayerCount()!=1) {
            if (catalog!=null || http.catalog!=null) resetIndex();
            cancel();
            if (previous!=null) { Network.cancel(); previous=null; }
            return;
        }
        index(server.getRecipeManager(),server.registryAccess());
        var req=current.get();
        if (previous!=req) {
            if (previous!=null) Network.cancel();
            previous=req;
        }
        if (req==null) return;
        var result=attempt(server,req);
        if (result!=null && current.compareAndSet(req,null)) answer.set(result);
    }

    /** One slice of the recipe index. Only one thread may call this at a time. */
    void index(RecipeManager manager,RegistryAccess registries) {
        if (http.catalog==null && !failed) {
            try {
                if (catalog==null || catalog.owner!=manager) catalog=new Catalog(manager,registries);
                http.catalog=catalog.step();
                indexed=catalog.count;
                if (http.catalog!=null) {
                    AutoPlayer.LOG.info("Indexed {} recipes ({} skipped)",indexed,catalog.skipped);
                    catalog=null;
                }
            } catch (Exception | LinkageError ex) {
                failed=true;
                AutoPlayer.LOG.error("Could not scan live recipes",ex);
            }
        }
    }

    /** Server thread. Returns nothing while an AE2 calculation is still running. */
    static Map<String,Object> attempt(MinecraftServer server,Request req) {
        var cmd=req.command;
        ServerPlayer p=server.getPlayerList().getPlayer(req.player);
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("action",cmd.action());
        result.put("time",System.currentTimeMillis());
        try {
            check(System.nanoTime()<req.deadline,"Server operation timed out");
            check(p!=null && p.isAlive() && !p.isSpectator() && p.getHealth()>6 && !p.isOnFire() &&
                    p.getAirSupply()>=40 && req.dimension.equals(p.level().dimension().location().toString()) &&
                    !req.dimension.equals("javd:void"),"Unsafe or changed world");
            check(p.containerMenu==p.inventoryMenu && p.inventoryMenu.getCarried().isEmpty(),"Close inventory first");
            check(p.gameMode.isSurvival(),"Workshop requires Survival mode");
            var data=Workshop.run(p,cmd);
            if (data==null) return null;
            result.put("data",data);
            result.put("ok",true);
        } catch (Exception | LinkageError e) {
            result.put("ok",false);
            result.put("error",e instanceof IllegalArgumentException ? String.valueOf(e.getMessage()) :
                    "Operation failed ("+e.getClass().getSimpleName()+"). See latest.log");
            if (!(e instanceof IllegalArgumentException)) AutoPlayer.LOG.error("Workshop failure",e);
        } finally {
            if (p!=null) p.inventoryMenu.broadcastChanges();
        }
        return result;
    }
}
