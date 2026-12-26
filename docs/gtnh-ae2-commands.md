# AE2 commands for GTNH (Minecraft 1.7.10)

The same commands as in the 1.20.1 bridge: `ae_info`, `ae_store`, `ae_take`, `ae_request`, `ae_cancel`, `ae_place`, `ae_remove`, `ae_pattern`,
`ae_forget`, `ae_filter`, `ae_setting`, `ae_card`, `ae_tunnel`, `ae_nodes`. Arguments, answers and error texts are the same.
**State: written and type-checked. Never built with Gradle, never run in the game, not registered yet** (see Registration).

- `core/GridWords`, `GridSlots`, `GridTunnels`, `GridJobs`, `GridPattern`: decisions without the game. Tests in `GridTests`.
- `forge/Network`: stock, orders, crafting CPUs. `forge/Wiring`: cables, parts, patterns, settings, tunnels, overview.

## What is in the pack

GTNH 2.9.3 has AE2 rv3-beta-1104-GTNH and these add-ons: AE2FluidCraft 1.6.3 (`ae2fc`: dual interface, fluid buses, fluid cells, level maintainer),
Thaumic Energistics 1.8.2, Better P2P 1.5.0, Wireless Crafting Terminal 1.12.18 (`ae2wct`), NotEnoughEnergistics 1.8.0. GregTech brings its own ME hatches and buses.
In its config channels and the security terminal are on, and the crafting calculator is version 2.

## Names

Items are `appliedenergistics2:item.ItemMultiPart:16` (name and damage), fluids `fluid:water`. AE2 keeps fluids as fluids in this version, not as drops.
Settings keep the text of the scripts: `ae2:blocking_mode/yes`, `ae2:priority/20`, `ae2:level/1000`. `blocking_mode` is `BLOCK` in this AE2, all others only change to capitals.
Recipe IDs are those of the export: `craft:...` for grids, `recipe:...` for machines and furnaces.

## Differences from 1.20.1

| Command | Here |
|---|---|
| ae_info | Two extra fields: `gridChannels` (all that leaves the controller) and `paused` on a CPU that a person has paused. `waiting` counts the kinds of goods that machines still owe. `usedBytes` counts cells of all kinds in drives, not in ME chests. |
| ae_request | AE2 gives no reason for a refusal. `NO_CPU_FOUND`, `NO_SUITABLE_CPU_FOUND` and `MISSING_INGREDIENT` are worked out from the CPUs. **An order for a product that a CPU already makes is added to that job**, so two orders can show up as one job. That matters for `scale.py`, which compares jobs with CPUs. |
| ae_cancel | A paused job stays too. |
| ae_place | A dense cable takes almost no parts: "This cable takes no such part". |
| ae_remove | A part comes off as with a wrench. A block has to be empty and needs a fitting tool. |
| ae_pattern | Goes into an ME interface (block or part) or a GregTech crafting input hatch. An interface has 9 places, 9 more with each pattern capacity card. Fluid ingredients need the dual interface of `ae2fc`. Molds and circuits (size 0) are left out and have to be in the machine. |
| ae_filter | Buses have 1 place and 4 more with each capacity card, storage buses 18 and 9 more. An ore filter card closes them all. A filter has no amounts, so `count` answers 1. An interface stocks up to one stack in each of 9 places. A dual interface stocks 6 fluids, **always 8000 of each**. |
| ae_tunnel | The real frequency is a time in milliseconds. The scripts get a number from 1 to 65535 for it. Two inputs with the same number are refused, not guessed. |
| ae_nodes | The number in a name is that of the item, not the state of the block. |

Limits: crafting patterns with GregTech tools are not solved (the tool would need its NBT). `other:...` stands for essentia. Filters of GregTech ME hatches and the level maintainer are not covered.

## What was checked

With `javac` against the jars of the installed game: every AE2, AE2FluidCraft and GregTech class, method and field in `Network` and `Wiring`. Read in the decompiled jars: how CPUs count, how orders are
merged and refused, how a pattern is written, which slots cards open, how tunnels are linked.
Two calls could not be checked, because the Minecraft classes at hand lack the patches of Forge: `Block.isAir(world,x,y,z)` and `Block.isReplaceable(world,x,y,z)`. `Workshop` uses the same two.

Guesses, to be tried in the game first:
1. `ae_info` on the top face of a controller finds a node.
2. The time for reading all machine recipes. It takes 30 ms of each tick, once, at the first `recipe:` pattern. If it needs more than the 15 seconds of an order, that order fails with "Server operation timed out" and the next one goes on where it stopped.
3. `channels` and `maxChannels` of the controller itself may say little. `gridChannels` is the better number.
4. A drop from `ae_remove` is picked up in the same tick.
5. A block whose item damage is not `damageDropped` would be called "Another block stands here".

## Registration

The changes below are in the sources, and the whole mod passes the type check.

Lines for `Command`, `Workshop`, `Host` and `Recipes`. They were tried on a copy of the sources, which other work changes at the same time, so place them by their surroundings.

- `Host`: `Workshop.run` may answer null, which means "ask again in the next tick". AE2 orders and the first machine recipe need that.
- `Recipes.machine(id)`: `Wiring` does **not compile without it**.

```diff
--- a/mods/forge-1.7.10/src/main/java/dev/autoplayer/core/Command.java
+++ b/mods/forge-1.7.10/src/main/java/dev/autoplayer/core/Command.java
@@ -42,6 +42,12 @@
         add("well","block","x","z");
         add("mine scoop","block","count");
         add("craft","recipe");
+        add("ae_cancel ae_place ae_remove ae_card","x","y","z","side","item");
+        add("ae_filter","x","y","z","side","item","count");
+        add("ae_setting","x","y","z","side","setting");
+        add("ae_tunnel ae_nodes","x","y","z","side","count");
+        add("ae_pattern","x","y","z","side","recipe","count");
+        add("ae_forget","x","y","z","side","recipe","product");
         add("equip build","item");
         add("place","item","x","y","z");
         add("fill drain unbuild cover ae_info pour","x","y","z","side","item");
@@ -64,6 +70,7 @@
             case "menu": return set("x","y","z");
             case "claim": return set("quest","pick");
             case "fill": case "drain": return set("slot");
+            case "ae_pattern": return set("product");
             default: return Collections.emptySet();
         }
     }
@@ -88,11 +95,11 @@
         this.side = side;
     }
     /** Zero means no circuit, or any container of the kind. The client and the server share this rule. */
-    static int least(String action) { return FROM_ZERO.contains(action) ? 0 : 1; }
+    static int least(String action) { return FROM_ZERO.contains(action) ? 0 : GridWords.least(action); }
     /** The server checks again what arrives over the network. */
     public boolean sound() {
-        return FIELDS.containsKey(action) && count>=least(action) && count<=64 && SIDES.contains(side)
-                && (block.isEmpty() || named(block)) && Math.abs(x)<=29999984 && Math.abs(z)<=29999984 && Math.abs(y)<=2048;
+        return FIELDS.containsKey(action) && count>=least(action) && count<=GridWords.most(action) && SIDES.contains(side)
+                && (block.isEmpty() || (GridWords.composed(action) ? GridWords.sound(block) : named(block))) && Math.abs(x)<=29999984 && Math.abs(z)<=29999984 && Math.abs(y)<=2048;
     }
     static boolean named(String id) {
         if (id.length()>200 || !ID.matcher(id).matches()) return false;
@@ -117,10 +124,14 @@
             id = string(obj,"quest");
             Go.check(QUEST.matcher(id).matches(),"Use the ID of the quest from claim");
         }
-        for (String key : new String[]{"recipe","item","block"}) if (obj.containsKey(key)) {
+        for (String key : new String[]{"recipe","item","block","setting"}) if (obj.containsKey(key)) {
             id = string(obj,key);
             if (!named(id)) throw new IllegalArgumentException("Use an ID like minecraft:log or gregtech:gt.metaitem.01:11308");
         }
+        if (obj.containsKey("product")) {
+            id += "|"+string(obj,"product");
+            if (!GridWords.sound(id)) throw new IllegalArgumentException("Use an ID like minecraft:log or gregtech:gt.metaitem.01:11308");
+        }
         String side = obj.containsKey("side") ? string(obj,"side") : "up";
         if (!SIDES.contains(side)) throw new IllegalArgumentException("Invalid block face");
         String kind = obj.containsKey("kind") ? string(obj,"kind") : "floor";
@@ -128,7 +139,7 @@
         int most = 29999984;
         // A slot or a pick counts from 0, and 0 means none here.
         int count = obj.containsKey("slot") ? number(obj,"slot",0,35)+1 : obj.containsKey("pick") ? number(obj,"pick",0,62)+1
-                : obj.containsKey("count") ? number(obj,"count",least(action),action.equals("circuit") ? 24 : 64) : least(action);
+                : obj.containsKey("count") ? number(obj,"count",least(action),action.equals("circuit") ? 24 : GridWords.most(action)) : least(action);
         return new Command(action,session,obj.containsKey("x") ? number(obj,"x",-most,most) : 0,
                 obj.containsKey("y") ? number(obj,"y",-2048,2048) : 0,
                 obj.containsKey("z") ? number(obj,"z",-most,most) : 0,id,count,side,obj.containsKey("depth") ? number(obj,"depth",1,64) : 0,kind);
--- a/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Host.java
+++ b/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Host.java
@@ -5,6 +5,7 @@
 package dev.autoplayer.forge;
 
 import cpw.mods.fml.common.FMLCommonHandler;
+import cpw.mods.fml.common.Loader;
 import cpw.mods.fml.common.eventhandler.SubscribeEvent;
 import cpw.mods.fml.common.gameevent.PlayerEvent;
 import cpw.mods.fml.common.gameevent.TickEvent;
@@ -14,6 +15,7 @@
 import java.net.InetAddress;
 import java.net.InetSocketAddress;
 import java.net.SocketAddress;
+import java.util.ArrayList;
 import java.util.Arrays;
 import java.util.HashSet;
 import java.util.LinkedHashMap;
@@ -41,6 +43,7 @@
 
     static void opened() {
         TASKS.clear();
+        forget();
         BOTS.clear();
         for (String name : System.getProperty("autoplayer.bot","").split(",")) if (name.matches("[A-Za-z0-9_]{3,16}")) BOTS.add(name);
         MinecraftServer server = MinecraftServer.getServer();
@@ -77,8 +80,18 @@
     @SubscribeEvent
     public void onTick(TickEvent.ServerTickEvent event) {
         if (event.phase!=TickEvent.Phase.END) return;
-        for (Task task;(task = TASKS.poll())!=null;) if (trusted(task.player)) Wire.toBot(task.player,"result",answer(task));
+        List<Task> later = new ArrayList<>();
+        for (Task task;(task = TASKS.poll())!=null;) {
+            if (!trusted(task.player)) continue;
+            Map<String,Object> row = answer(task);
+            if (row==null) later.add(task);
+            else Wire.toBot(task.player,"result",row);
+        }
+        TASKS.addAll(later);
     }
+    /** An AE2 calculation that nobody waits for any more. */
+    private static void forget() { if (Loader.isModLoaded("appliedenergistics2")) Network.cancel(); }
+    /** Null while the work goes on. */
     private static Map<String,Object> answer(Task task) {
         EntityPlayerMP p = task.player;
         Command c = task.order.command;
@@ -86,12 +99,15 @@
         row.put("action",c.action);
         row.put("time",System.currentTimeMillis());
         try {
+            if (System.nanoTime()>=task.deadline) forget();
             Names.check(System.nanoTime()<task.deadline,"Server operation timed out");
             Names.check(c.sound() && Workshop.ACTIONS.contains(c.action),"Unknown command");
             Names.check(p.isEntityAlive() && p.getHealth()>6 && !p.isBurning() && p.dimension==task.order.dimension,"Unsafe or changed world");
             Names.check(p.openContainer==p.inventoryContainer && p.inventory.getItemStack()==null,"Close inventory first");
             Names.check(p.theItemInWorldManager.getGameType().isSurvivalOrAdventure(),"Workshop requires Survival mode");
-            row.put("data",Workshop.run(p,c));
+            Map<String,Object> data = Workshop.run(p,c);
+            if (data==null) return null;
+            row.put("data",data);
             row.put("ok",true);
         } catch (IllegalArgumentException why) {
             row.put("ok",false);
--- a/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Recipes.java
+++ b/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Recipes.java
@@ -63,12 +63,15 @@
     Recipes() throws IOException {
         out = new OutputStreamWriter(new GZIPOutputStream(bytes),StandardCharsets.UTF_8);
         out.write("{\"recipes\":[");
+        work = all().iterator();
+    }
+    private static List<Object[]> all() {
         List<Object[]> all = new ArrayList<>();
         for (Object r : CraftingManager.getInstance().getRecipeList()) all.add(new Object[]{"minecraft:crafting",r});
         for (Object e : FurnaceRecipes.smelting().getSmeltingList().entrySet()) all.add(new Object[]{"minecraft:smelting",e});
         for (RecipeMap<?> map : RecipeMap.ALL_RECIPE_MAPS.values()) for (GTRecipe r : map.getAllRecipes())
             if (r.mEnabled && !r.mFakeRecipe) all.add(new Object[]{"gregtech:"+map.unlocalizedName,r,map.getAmperage()});
-        work = all.iterator();
+        return all;
     }
 
     /** Null until everything is written. */
@@ -279,6 +282,28 @@
         return 0;
     }
 
+    private static Map<String,Object[]> machines, reading;
+    private static Iterator<Object[]> rest;
+    /** Server thread. Type, recipe and amperage of a machine or furnace recipe. Null while the list is being read, 30 ms in each tick. */
+    static Object[] machine(String id) {
+        if (machines==null) {
+            if (rest==null) { rest = all().iterator(); reading = new HashMap<>(); }
+            Recipes reader = new Recipes(true);
+            for (long end = System.nanoTime()+30_000_000L;rest.hasNext() && System.nanoTime()<end;) {
+                Object[] next = rest.next();
+                if (next[1] instanceof IRecipe) continue;
+                try { reading.putIfAbsent(id(reader.read(next)),next); }
+                catch (RuntimeException | LinkageError broken) { continue; }
+            }
+            if (rest.hasNext()) return null;
+            machines = reading;
+            reading = null;
+        }
+        Object[] found = machines.get(id);
+        Names.check(found!=null,"Unknown recipe "+id);
+        return found;
+    }
+
     private Recipes(boolean lookup) { out = null; work = null; }
     /** All recipes that a grid can lay, by ID. Server thread. The first call reads the whole list, which may take a second. */
     static Map<String,IRecipe> crafts() {
--- a/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Workshop.java
+++ b/mods/forge-1.7.10/src/main/java/dev/autoplayer/forge/Workshop.java
@@ -5,6 +5,7 @@
 package dev.autoplayer.forge;
 
 import dev.autoplayer.core.Command;
+import dev.autoplayer.core.GridWords;
 import net.minecraft.block.Block;
 import net.minecraft.entity.item.EntityItem;
 import net.minecraft.entity.player.EntityPlayerMP;
@@ -34,10 +35,14 @@
 final class Workshop {
     static final Set<String> ACTIONS = new HashSet<>(Arrays.asList("craft","equip","build","place","bucket","discard","inspect","insert","extract","fill","drain",
             "circuit","toggle","connect","output_items","output_fluids","trash","loadout","lava","cast","ignite","pour","unbuild","maintain","cover","uncover","face","loot","cook","menu"));
+    static { ACTIONS.addAll(GridWords.STOCK); ACTIONS.addAll(GridWords.BUILD); }
     /** Only plain rock may be thrown away, whatever the script asks for. */
     private static final Set<String> RUBBLE = new HashSet<>(Arrays.asList("minecraft:cobblestone:0","minecraft:dirt:0","minecraft:gravel:0","minecraft:sand:0","minecraft:netherrack:0"));
 
+    /** Null when it needs more ticks. The host then asks again. */
     static Map<String,Object> run(EntityPlayerMP p,Command c) {
+        if (GridWords.STOCK.contains(c.action)) return Network.run(p,c);
+        if (GridWords.BUILD.contains(c.action)) return Wiring.run(p,c);
         switch (c.action) {
             case "craft": return craft(p,c.block,Math.max(1,c.count));
             case "equip": equip(p,c.block); return Collections.<String,Object>singletonMap("equipped",c.block);
```

For Gradle the mod needs these on the compile classpath, beside GregTech. Both were looked up on the GTNH Maven and exist:

```
compileOnly("com.github.GTNewHorizons:Applied-Energistics-2-Unofficial:rv3-beta-1104-GTNH:dev") { transitive = false }
compileOnly("com.github.GTNewHorizons:AE2FluidCraft-Rework:1.6.3-gtnh:dev") { transitive = false }
```

`TileController` is only used by its name: it carries interfaces of RotaryCraft, and javac stops when those are missing.
