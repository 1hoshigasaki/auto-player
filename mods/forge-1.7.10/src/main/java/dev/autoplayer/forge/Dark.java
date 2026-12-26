/*
 * Type-checked with javac against Minecraft 1.7.10 with Forge 1614. Never run in the game. Client only.
 *
 * Command dark: state, on or off. Start option: -Dautoplayer.dark=true, or bare to load one grey picture in place of all block and item pictures.
 */
package dev.autoplayer.forge;

import com.google.common.collect.ArrayListMultimap;
import cpw.mods.fml.common.FMLCommonHandler;
import cpw.mods.fml.common.eventhandler.SubscribeEvent;
import cpw.mods.fml.common.gameevent.TickEvent;
import cpw.mods.fml.relauncher.ReflectionHelper;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.audio.SoundCategory;
import net.minecraft.client.entity.EntityClientPlayerMP;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.ScaledResolution;
import net.minecraft.client.particle.EffectRenderer;
import net.minecraft.client.particle.EntityFX;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.client.resources.IResourcePack;
import net.minecraft.client.resources.data.IMetadataSection;
import net.minecraft.client.resources.data.IMetadataSerializer;
import net.minecraft.client.shader.Framebuffer;
import net.minecraft.entity.Entity;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.ResourceLocation;
import net.minecraft.world.World;
import net.minecraftforge.client.event.GuiScreenEvent;
import net.minecraftforge.common.MinecraftForge;
import org.lwjgl.input.Mouse;
import org.lwjgl.opengl.Display;
import org.lwjgl.opengl.GL11;
import javax.imageio.ImageIO;
import javax.management.JMException;
import javax.management.ObjectName;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.lang.management.BufferPoolMXBean;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryUsage;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Draws no world. Minecraft has a switch for that, skipRenderWorld: with it the game loop still ticks 20 times a second and finds what
 * the player looks at (both in runTick), but skips the world, entities, the HUD and the building of chunk meshes, with Angelica too.
 * The status goes into the picture buffer of the game, which the loop copies to the window every time. An open screen is still drawn.
 */
public final class Dark {
    /** Rounds of the game loop a second. Above 20, so that ticks come one by one and not in bundles. */
    private static final int LOOPS = 30;
    /** Time between two pictures, in ns. Five a second. */
    private static final long EVERY = 200_000_000L;
    private static final String START = System.getProperty("autoplayer.dark","");
    private static Dark one;

    private final Minecraft mc = Minecraft.getMinecraft();
    private boolean wanted = START.equals("true") || START.equals("bare"), active, thinned, broken;
    private EffectRenderer particles;
    private int loops, ticks, painted;
    private float volume;
    private long last;
    private Class<?> bad;
    private String task = "";
    private Map<String,Object> memory = new LinkedHashMap<>();

    private Dark() {}
    /** Before the pictures are loaded. */
    static void early() {
        if (!START.equals("bare")) return;
        try {
            List<IResourcePack> all = ReflectionHelper.getPrivateValue(Minecraft.class,Minecraft.getMinecraft(),"defaultResourcePacks","field_110449_ao");
            all.add(new Plain(all));  // The last one wins.
        } catch (RuntimeException | IOException e) { AutoPlayer.LOG.error("The pictures of blocks and items stay",e); }
    }
    static void start() { FMLCommonHandler.instance().bus().register(one = new Dark()); }

    /** state, on or off. */
    static Map<String,Object> command(String kind) {
        if (one==null) throw new IllegalArgumentException("Drawing cannot be switched here");
        if (!kind.equals("state")) one.wanted = kind.equals("on");
        one.measure();
        return facts(null);
    }
    /** For the snapshot. Takes the line for the window from it. */
    static Map<String,Object> facts(Map<String,Object> state) {
        Map<String,Object> row = new LinkedHashMap<>();
        if (one==null) return row;
        if (state!=null) one.task = state.get("status")+" "+state.get("reason");
        row.put("wanted",one.wanted);
        row.put("on",one.active);
        row.put("bare",START.equals("bare"));
        row.put("painted",one.painted);
        row.put("memory",one.memory);
        return row;
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase!=TickEvent.Phase.END) return;
        if (ticks++%100==0) measure();
        boolean now = wanted && mc.theWorld!=null && mc.thePlayer!=null;  // The menus are drawn as always.
        if (now!=active) { if (now) enter(); else leave(); }
        if (!active) return;
        mc.skipRenderWorld = true;  // Opening a screen switches it off again.
        mc.gameSettings.limitFramerate = LOOPS;
        if (!thinned && ticks%100==1) thinned = thin();
        if (!broken && System.nanoTime()-last>=EVERY) {
            last = System.nanoTime();
            try { paint(); }
            catch (RuntimeException | LinkageError e) { broken = true; AutoPlayer.LOG.error("No status in the window",e); }
        }
    }
    private void enter() {
        active = true;
        loops = mc.gameSettings.limitFramerate;
        volume = mc.gameSettings.getSoundLevel(SoundCategory.MASTER);
        mc.gameSettings.setSoundLevel(SoundCategory.MASTER,0);  // Then no sound is even loaded.
        particles = mc.effectRenderer;
        particles.clearEffects(mc.theWorld);
        mc.effectRenderer = new Still(mc.theWorld,mc.renderEngine);
        mc.renderGlobal.loadRenderers();  // Drops the meshes there are. New ones are only built while drawing.
        Display.setTitle("Auto Player "+mc.thePlayer.getCommandSenderName()+" "+System.getProperty("autoplayer.port","8787"));
        AutoPlayer.LOG.info("The world is no longer drawn");
    }
    private void leave() {
        active = false;
        mc.skipRenderWorld = false;
        mc.gameSettings.limitFramerate = loops;
        mc.gameSettings.setSoundLevel(SoundCategory.MASTER,volume);
        particles.clearEffects(mc.theWorld);
        mc.effectRenderer = particles;
        particles = null;
        if (mc.theWorld!=null) {
            mc.renderGlobal.loadRenderers();
            if (thinned) { thinned = false; fill(); }
        }
        AutoPlayer.LOG.info("The world is drawn again");
    }

    private void paint() {
        Framebuffer to = mc.getFramebuffer();
        if (!Display.isVisible() || to==null || to.framebufferWidth<16 || to.framebufferHeight<16) return;
        to.bindFramebuffer(true);
        try {
            GL11.glClearColor(.07f,.08f,.1f,1);
            GL11.glClear(GL11.GL_COLOR_BUFFER_BIT|GL11.GL_DEPTH_BUFFER_BIT);
            mc.entityRenderer.setupOverlayRendering();
            GL11.glDisable(GL11.GL_LIGHTING);
            GL11.glDisable(GL11.GL_FOG);
            GL11.glDisable(GL11.GL_DEPTH_TEST);
            GL11.glEnable(GL11.GL_TEXTURE_2D);
            GL11.glEnable(GL11.GL_ALPHA_TEST);
            GL11.glAlphaFunc(GL11.GL_GREATER,.1f);
            GL11.glEnable(GL11.GL_BLEND);
            GL11.glBlendFunc(GL11.GL_SRC_ALPHA,GL11.GL_ONE_MINUS_SRC_ALPHA);
            GL11.glColor4f(1,1,1,1);
            int y = 8;
            for (String line : lines()) { mc.fontRenderer.drawString(line,8,y,y==8 ? 0xffffff : 0xa8b4c0); y += 11; }
            GL11.glEnable(GL11.GL_DEPTH_TEST);
            screen();
        } finally { to.unbindFramebuffer(); }
        painted++;
    }
    private List<String> lines() {
        EntityClientPlayerMP p = mc.thePlayer;
        List<String> all = new ArrayList<>();
        all.add("Auto Player "+p.getCommandSenderName());
        all.add("Dimension "+p.dimension+"   "+(int) Math.floor(p.posX)+" "+(int) Math.floor(p.boundingBox.minY)+" "+(int) Math.floor(p.posZ));
        all.add("Health "+Math.round(p.getHealth())+"/"+Math.round(p.getMaxHealth())+"   food "+p.getFoodStats().getFoodLevel());
        all.add("Heap "+memory.get("heap")+" of "+memory.get("heapMax")+" MB   process "+memory.get("process")+" MB");
        if (!task.isEmpty()) all.add(task);
        all.add("The world is not drawn. The game runs.");
        return all;
    }
    /** An open screen, as the game would draw it, so a person can still use it. */
    private void screen() {
        GuiScreen open = mc.currentScreen;
        if (open==null || open.getClass()==bad) return;
        ScaledResolution size = new ScaledResolution(mc,mc.displayWidth,mc.displayHeight);
        int w = size.getScaledWidth(), h = size.getScaledHeight(), x = Mouse.getX()*w/mc.displayWidth, y = h-Mouse.getY()*h/mc.displayHeight-1;
        try {
            if (!MinecraftForge.EVENT_BUS.post(new GuiScreenEvent.DrawScreenEvent.Pre(open,x,y,1))) open.drawScreen(x,y,1);
            MinecraftForge.EVENT_BUS.post(new GuiScreenEvent.DrawScreenEvent.Post(open,x,y,1));
        } catch (RuntimeException | LinkageError e) { bad = open.getClass(); AutoPlayer.LOG.error("This screen cannot be drawn here",e); }
    }

    /** In MB. process is what Windows has promised to the game, heap and all other parts together. */
    private void measure() {
        Map<String,Object> row = new LinkedHashMap<>();
        MemoryUsage heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
        row.put("heap",heap.getUsed()>>20);
        row.put("heapHeld",heap.getCommitted()>>20);
        row.put("heapMax",heap.getMax()>>20);
        row.put("classes",ManagementFactory.getMemoryMXBean().getNonHeapMemoryUsage().getCommitted()>>20);
        for (BufferPoolMXBean pool : ManagementFactory.getPlatformMXBeans(BufferPoolMXBean.class)) if (pool.getName().equals("direct")) row.put("direct",pool.getMemoryUsed()>>20);
        try { row.put("process",((Number) ManagementFactory.getPlatformMBeanServer().getAttribute(new ObjectName("java.lang:type=OperatingSystem"),"CommittedVirtualMemorySize")).longValue()>>20); }
        catch (JMException | RuntimeException e) { row.put("process",-1); }
        memory = row;
    }

    // NEI keeps a list of every item and the search text of each. Nobody searches here.
    private static Object task(String name,String what) throws ReflectiveOperationException {
        Object task = Class.forName("codechicken.nei.ItemListLoader").getField(name).get(null);
        return Class.forName("codechicken.nei.RestartableTask").getMethod(what).invoke(task);
    }
    /** True when there is nothing more to do. */
    private static boolean thin() {
        try {
            Class<?> list = Class.forName("codechicken.nei.ItemList");
            if (!list.getField("loadFinished").getBoolean(null)) return false;
            for (String name : new String[]{"warmTooltips","updateFilter","refreshItems"}) task(name,"stop");
            list.getField("items").set(null,new ArrayList<Object>());
            list.getField("itemMap").set(null,ArrayListMultimap.create());
            Method order = Class.forName("codechicken.nei.ItemListLoader").getDeclaredMethod("updateOrdering",List.class);
            order.setAccessible(true);
            order.invoke(null,new ArrayList<Object>());
            Class<?> sorter = Class.forName("codechicken.nei.ItemSorter");
            ((Map<?,?>) sorter.getField("ordering").get(sorter.getField("instance").get(null))).clear();  // It holds every item too.
            Class.forName("codechicken.nei.search.TooltipFilter").getMethod("clearCache").invoke(null);
            task("updateFilter","restart");
            AutoPlayer.LOG.info("The item list of NEI is empty now");
        } catch (ClassNotFoundException e) { return true; }
        catch (ReflectiveOperationException | RuntimeException | LinkageError e) { AutoPlayer.LOG.warn("The item list of NEI stays",e); }
        return true;
    }
    private static void fill() {
        try { task("loadItems","restart"); }
        catch (ReflectiveOperationException | RuntimeException | LinkageError e) { AutoPlayer.LOG.warn("NEI did not load its items again",e); }
    }

    /** Takes particles and forgets them. */
    private static final class Still extends EffectRenderer {
        Still(World world,TextureManager pictures) { super(world,pictures); }
        @Override public void addEffect(EntityFX effect) {}
        @Override public void updateEffects() {}
        @Override public void renderParticles(Entity viewer,float part) {}
        @Override public void renderLitParticles(Entity viewer,float part) {}
        @Override public void addBlockDestroyEffects(int x,int y,int z,Block block,int damage) {}
        @Override public void addBlockHitEffects(int x,int y,int z,int side) {}
        @Override public void addBlockHitEffects(int x,int y,int z,MovingObjectPosition hit) {}
    }
    /** One grey picture for every block and item that has one. No animations, since it has no such notes. Screens and fonts stay. */
    private static final class Plain implements IResourcePack {
        private final List<IResourcePack> all;
        private final byte[] grey;
        /** By the first part of a name, or every look would go through all mods. */
        private volatile Map<String,List<IResourcePack>> owners = Collections.emptyMap();

        Plain(List<IResourcePack> all) throws IOException {
            this.all = all;
            BufferedImage image = new BufferedImage(16,16,BufferedImage.TYPE_INT_ARGB);  // 16 is what the code of all mods can live with.
            for (int i=0;i<256;i++) image.setRGB(i%16,i/16,0xff808080);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            ImageIO.write(image,"png",out);
            grey = out.toByteArray();
        }
        @Override public boolean resourceExists(ResourceLocation at) {
            String path = at.getResourcePath();
            if (!path.endsWith(".png") || !path.startsWith("textures/blocks/") && !path.startsWith("textures/items/")) return false;
            // Some mods ask whether a picture exists, so what is missing stays missing.
            for (IResourcePack pack : owners.getOrDefault(at.getResourceDomain(),Collections.<IResourcePack>emptyList())) if (pack.resourceExists(at)) return true;
            return false;
        }
        @Override public InputStream getInputStream(ResourceLocation at) throws IOException {
            if (!resourceExists(at)) throw new FileNotFoundException(at.toString());
            return new ByteArrayInputStream(grey);
        }
        /** Asked at every load of the resources, so it is up to date. */
        @Override public Set<?> getResourceDomains() {
            Map<String,List<IResourcePack>> map = new HashMap<>();
            for (IResourcePack pack : new ArrayList<>(all)) if (pack!=this) for (Object name : pack.getResourceDomains()) map.computeIfAbsent((String) name,k -> new ArrayList<>()).add(pack);
            owners = map;
            return map.keySet();
        }
        @Override public IMetadataSection getPackMetadata(IMetadataSerializer reader,String part) { return null; }
        @Override public BufferedImage getPackImage() { return null; }
        @Override public String getPackName() { return "Auto Player without pictures"; }
    }
}
